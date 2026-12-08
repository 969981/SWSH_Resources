"""V0.14: full executable direct-branch inventory and bounded identity persistence audit."""
import argparse,struct,json,subprocess,re
from collections import defaultdict,deque
from pathlib import Path
from gsae import ELF_SHA,sha,connect,dump
from startup_constructor import DB_HASH
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges
from startup_ui_audit import owners

BLOCK_KEY=0xf25c070e
def branch(pc,w):
    if w&0x7c000000!=0x14000000:return None
    v=w&0x3ffffff
    if v&0x2000000:v-=0x4000000
    return ("BL" if w&0x80000000 else "B",pc+4*v)

def key_materialization(w1,w2):
    # MOVZ Wd,#lo; MOVK Wd,#hi,LSL #16; also reversed halfword order.
    if w1&0x7f800000!=0x52800000 or w2&0x7f800000!=0x72800000:return None
    if w1&0x80000000 or w2&0x80000000 or (w1&31)!=(w2&31):return None
    h1=(w1>>21)&3;h2=(w2>>21)&3
    if {h1,h2}!={0,1}:return None
    return (((w1>>5)&0xffff)<<(h1*16))|(((w2>>5)&0xffff)<<(h2*16))

def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser()
    for n in ("elf","db","scene","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True);a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game] or sha(a.db)!=DB_HASH[a.game]:raise ValueError("baseline mismatch")
    with connect(a.db) as db:
        elf=RelocatedElf(a.elf,[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")])
        ranges=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
        own=owners(ranges); delta=0 if a.game=="sword" else 0x30
        anchors={"dispatch":0xd87d80,"generator":0x1006f50+delta,"setter":0x1524cf0+delta,"getter":0x1524d00+delta,"display_getter":0x1524d10+delta,"mystatus_data":0x1524df0+delta}
        anchors["secondary_generator_caller"]=0xd8b560
        targets=set(anchors.values()); names={v:k for k,v in anchors.items()}
        entries={lo:hi for lo,hi in ranges if 0<hi-lo<=0x20000}
        md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.skipdata=True
        def read(pc,n):
            pos=elf.offset(pc-elf.base,n)
            return elf.data[pos:pos+n] if pos is not None else b""
        def dis(lo,hi):return [[f"{i.address:08x}",i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(lo,hi-lo),lo)]
        def context(pc):return dis(pc-24,pc+24)
        incoming=[];keyhits=[];raw_literals=[];edges=defaultdict(list); reverse=defaultdict(set); codewords=0
        # Executable raw words, independent of Ghidra no-return error.
        for va,off,fs,ms,flags in elf.loads:
            if not flags&1:continue
            base=va+elf.base; words=memoryview(elf.data)[off:off+fs-fs%4]
            prev=None
            for i,(w,) in enumerate(struct.iter_unpack("<I",words)):
                pc=base+4*i;codewords+=1
                b=branch(pc,w)
                if b:
                    k,t=b
                    if t in targets:
                        incoming.append({"pc":f"{pc:08x}","kind":k,"target":names[t],"word":f"{w:08x}","owners":[f"{lo:08x}" for lo,hi in own(pc)],"context":context(pc)})
                    if t in entries:
                        o=own(pc)
                        if len(o)==1 and (k=="BL" or o[0][0]!=t and not o[0][0]<=t<o[0][1]):
                            e=o[0][0];edges[e].append((t,pc,k));reverse[t].add(e)
                if prev is not None and key_materialization(prev,w)==BLOCK_KEY:
                    keyhits.append({"pc":f"{pc-4:08x}","owners":[f"{lo:08x}" for lo,hi in own(pc)],"context":context(pc)})
                prev=w
        for va,off,fs,ms,flags in elf.loads:
            if flags&1:continue
            pos=off
            while True:
                pos=elf.data.find(BLOCK_KEY.to_bytes(4,"little"),pos,off+fs)
                if pos<0:break
                addr=va+pos-off+elf.base
                refs=[list(r) for r in db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=?",(f"{addr:08x}",))]
                raw_literals.append({"gva":f"{addr:08x}","aligned":addr%4==0,"references":refs});pos+=4
        rel=[{"slot":f"{va+elf.base:08x}","target":names[val+elf.base]} for va,(typ,val) in elf.reloc.items() if val is not None and val+elf.base in targets]
        # Scene method roots independently taken from V0.13 verified outputs.
        tables=json.loads((a.scene/"scene_tables.json").read_text())
        scene={int(r["target"],16) for t in tables for r in t["slots"] if int(r["target"],16) in entries}
        component={0x1081a40+delta,0x1081db0+delta,0x1082100+delta,0x1082460+delta}
        scene|=component
        # Reverse reachability across direct inter-function branches, no indirect proof.
        def reverse_paths(target,limit=60000):
            paths={target:[]};q=deque([target])
            while q and len(paths)<limit:
                n=q.popleft()
                for e in sorted(reverse[n]):
                    if e not in paths:
                        paths[e]=[n]+paths[n];q.append(e)
            return paths,bool(q)
        paths={k:reverse_paths(anchors[k]) for k in ("setter","generator","dispatch")}
        reach=[]
        for s in sorted(scene):
            reach.append({"entry":f"{s:08x}","direct_paths":{k:[f"{x:08x}" for x in v[0][s]] for k,v in paths.items() if s in v[0]}})
        # Candidate field stores in bounded scene neighborhood, NOT proof of
        # Status object identity; pair/vector writes may overlap field.
        q=deque((s,0) for s in sorted(scene));seen=set();stores=[];indirect=0;unmapped=0
        while q and len(seen)<3000:
            e,depth=q.popleft()
            if e in seen:continue
            seen.add(e)
            if e not in entries:unmapped+=1;continue
            for addr,raw,m,d in dis(e,entries[e]):
                if m in ("blr","br"):indirect+=1
                if m.startswith(("st","swp","cas")) and re.search(r"#0x(?:a0|a2|a4|f8|fc|100|102|104)\]",d):
                    stores.append({"entry":f"{e:08x}","pc":addr,"instruction":m+" "+d})
            if depth<3:q.extend((t,depth+1) for t,pc,k in edges[e])
        # Retain actual bodies for key materializations and direct anchor owners.
        focus={int(e,16) for row in incoming+keyhits for e in row["owners"]}
        focus|=targets
        for row in raw_literals:
            for pc,kind in row["references"]:
                if re.fullmatch("[0-9a-fA-F]+",pc or ""):
                    focus.update(lo for lo,hi in own(int(pc,16)))
        # Include scene appearance helpers and exact field setters, and inspect
        # secondary generator table slots and pointer-to-table references.
        focus.update([0x1524bd0+delta,0xcc1c90,0xcc13a0,0xcc1760,0x1086620+delta,0xd8b600])
        focus.update(int(e,16) for row in rel if row["target"]=="secondary_generator_caller" for e in [f"{lo:08x}" for lo,hi in own(int(row["slot"],16))])
        neighbors=[]
        for row in rel:
            if row["target"]!="secondary_generator_caller":continue
            slot=int(row["slot"],16)
            for va,(typ,val) in elf.reloc.items():
                if val is not None and abs(val+elf.base-slot)<=0x100:
                    addr=va+elf.base; refs=[list(r) for r in db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=?",(f"{addr:08x}",))]
                    neighbors.append({"slot":f"{addr:08x}","target":f"{val+elf.base:08x}","refs":refs})
                    for pc,k in refs:
                        if re.fullmatch("[0-9a-fA-F]+",pc or ""):focus.update(lo for lo,hi in own(int(pc,16)))
        bodies=[]
        for e in sorted(focus):
            if e in entries:
                c=db.execute("SELECT c FROM decompilation WHERE entry=?",(f"{e:08x}",)).fetchone()
                bodies.append({"entry":f"{e:08x}","end":f"{entries[e]:08x}","instructions":dis(e,entries[e]),"decompilation":c[0] if c else None})
        a.out.mkdir(parents=True,exist_ok=False)
        for n,data in [("direct_id_references",incoming),("id_relocation_slots",rel),("mystatus_key_materializations",keyhits),("mystatus_key_literals",raw_literals),("scene_direct_reachability",reach),("scene_offset_store_candidates",stores),("focused_bodies",bodies),("secondary_caller_table_neighbors",neighbors)]:
            dump(a.out/(n+".json"),data)
        summary={"game":a.game,"elf_sha256":sha(a.elf),"sqlite_sha256":sha(a.db),"executable_words":codewords,"direct_reference_counts":{k:sum(x["target"]==k for x in incoming) for k in anchors},"relocation_slots":len(rel),"key_materializations":len(keyhits),"key_data_literals":len(raw_literals),"scene_roots":len(scene),"scene_roots_reaching_setter":sum("setter" in x["direct_paths"] for x in reach),"scene_roots_reaching_generator":sum("generator" in x["direct_paths"] for x in reach),"scene_neighborhood":len(seen),"scene_neighborhood_truncated":bool(q),"scene_indirect_sites":indirect,"scene_offset_stores":len(stores),"reverse_truncated":{k:v[1] for k,v in paths.items()},"id_unchanged_until_first_save":"UNKNOWN","limitations":["direct branch reachability is not feasible path proof","raw scan may include inline data; require decoded function provenance","offset store inventory is not exhaustive alias or bulk-copy analysis","key literal is not proof of serialization"]}
        dump(a.out/"summary.json",summary);print(json.dumps(summary))
        for row in incoming:
            if row["target"] in ("setter","generator","dispatch","mystatus_data"):print("ID_REF",json.dumps(row))
        for row in keyhits:print("MY_STATUS_KEY",json.dumps(row))
if __name__=="__main__":main()
