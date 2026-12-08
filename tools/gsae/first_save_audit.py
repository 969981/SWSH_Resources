"""V0.15: second generator object witnesses and save-commit static edges."""
import argparse,struct,json,subprocess,re
from collections import defaultdict,deque
from pathlib import Path
from gsae import sha,ELF_SHA,connect,dump
from startup_constructor import DB_HASH
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges
from startup_ui_audit import owners
from verify_semantics import address_load,add_imm
from id_persistence_audit import branch

def table_use(first,second,pc):
    ar=address_load(first,pc)
    if not ar:return None
    reg,base=ar
    ad=add_imm(second)
    if ad and ad[1]==reg:return ("ADD",ad[0],base+ad[2])
    if second&0xffc00000==0xf9400000 and (second>>5)&31==reg:
        return ("LDR",second&31,base+((second>>10)&0xfff)*8)
    return None

def walk(edges,roots,depth=6,cap=10000):
    paths={r:[] for r in roots}; q=deque((r,0) for r in roots);cut=False
    while q:
        e,d=q.popleft()
        for t,pc,kind in edges.get(e,()):
            if t in paths:continue
            if d>=depth or len(paths)>=cap:cut=True;continue
            paths[t]=paths[e]+[(e,pc,t,kind)];q.append((t,d+1))
    return paths,cut

def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser()
    for n in ("elf","db","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True);a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game] or sha(a.db)!=DB_HASH[a.game]:raise ValueError("baseline mismatch")
    with connect(a.db) as db:
        elf=RelocatedElf(a.elf,[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")])
        ranges=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
        own=owners(ranges);entries={lo:hi for lo,hi in ranges if 0<hi-lo<=0x20000}
        delta=0 if a.game=="sword" else 0x30
        md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.skipdata=True
        def read(pc,n):
            off=elf.offset(pc-elf.base,n)
            return elf.data[off:off+n] if off is not None else b""
        def dis(lo,hi):return [[f"{i.address:08x}",i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(lo,hi-lo),lo)]
        def resolved(pc):
            r=elf.reloc.get(pc-elf.base)
            return r[1]+elf.base if r and r[1] is not None else None
        def hex8(x):return f"{x:08x}"
        def isexec(t):return any(v<=t-elf.base<v+fs and fl&1 for v,fo,fs,ms,fl in elf.loads)
        reverse_reloc=defaultdict(list)
        for va,(typ,val) in elf.reloc.items():
            if val is not None:reverse_reloc[val+elf.base].append(va+elf.base)
        table=0x264d948
        if resolved(table+0x88)!=0xd8b560:raise ValueError("secondary slot mismatch")
        methods=[{"slot":hex8(slot),"target":hex8(t),"primary_offset":slot-table-0x10} for slot in range(table,table+0xf0,8) if (t:=resolved(slot)) is not None and isexec(t)]
        # Find the read/write wrapper's relocated vtable entries independently.
        anchors={"secondary":0xd8b560,"read_block":0x1524a60+delta,"write_block":0x1524af0+delta,
                 "upper_factory":0xd867c0,"upper_dispatch":0xd86c60,
                 "stream_write":0x14fdc90+delta,"key_write":0x1524920+delta,"secondary_factory":0xd8bc00,"secondary_state":0xd8ade0,"status_ctor":0x1524570+delta}
        fs={}
        for e,n,ns in db.execute("SELECT entry,name,namespace FROM functions WHERE lower(name) LIKE '%writefile%' OR lower(name) LIKE '%commit%' OR lower(name) LIKE '%flushfile%' OR lower(name) LIKE '%createfile%' OR lower(name) LIKE '%closefile%'"):
            try:t=int(e,16)
            except (ValueError,TypeError):continue
            fs[t]={"name":n,"namespace":ns}
        # Resolve pointer cells to anchored functions, then nearby pointers
        # to possible table address points; retain provenance, not class names.
        anchor_slots={k:sorted(reverse_reloc[t]) for k,t in anchors.items()}
        target_addresses={table,table+0x10,table+0xa0,table+0xe0,*reverse_reloc[table]}
        for k in ("read_block","write_block"):
            for slot in anchor_slots[k]:
                target_addresses.add(slot)
                for near in range(slot-0xa0,slot+0x30,8):
                    target_addresses.update(reverse_reloc[near])
        pages={x&~0xfff for x in target_addresses}
        refs=[];incoming=[];edges=defaultdict(list);rev=defaultdict(list)
        wanted=set(anchors.values())|set(fs);nwords=0
        for va,off,sz,ms,fl in elf.loads:
            if not fl&1:continue
            base=va+elf.base;words=memoryview(elf.data)[off:off+sz-sz%4]
            for i,(w,) in enumerate(struct.iter_unpack("<I",words)):
                pc=base+i*4;nwords+=1
                b=branch(pc,w)
                if b:
                    kind,t=b
                    if t in entries or t in wanted:
                        oo=own(pc)
                        if t in wanted:
                            incoming.append({"pc":hex8(pc),"target":hex8(t),"kind":kind,"owners":[hex8(lo) for lo,hi in oo]})
                        if len(oo)==1 and (kind=="BL" or not oo[0][0]<=t<oo[0][1]):
                            lo=oo[0][0];edges[lo].append((t,pc,kind));rev[t].append((lo,pc,kind))
                ar=address_load(w,pc)
                if not ar or ar[1]&~0xfff not in pages:continue
                for j in range(1,5):
                    if i+j>=len(words)//4:break
                    w2=struct.unpack_from("<I",words,(i+j)*4)[0];u=table_use(w,w2,pc)
                    if u and u[2] in target_addresses:
                        refs.append({"pc":hex8(pc),"use":hex8(pc+j*4),"gap":j,"kind":u[0],"address":hex8(u[2]),
                                     "resolved":hex8(resolved(u[2])) if resolved(u[2]) is not None else None,
                                     "owners":[hex8(lo) for lo,hi in own(pc)]})
        roots={int(m["target"],16) for m in methods}
        roots|={int(e,16) for r in refs for e in r["owners"]}
        roots|=set(anchors.values())
        roots|={int(e,16) for r in incoming if int(r["target"],16) in fs for e in r["owners"]}
        roots.update(t for t in [0xd8bd10,0xd8b330,0x6e5da0,0x6e8050,0x6e8190,0x6e8220] if t in entries)
        roots|={int(e,16) for r in incoming if int(r["target"],16) in anchors.values() for e in r["owners"]}
        # Save and secondary direct-call reverse paths. These do not resolve
        # vtable dispatch or establish temporal order.
        paths={}
        for k in ("read_block","write_block","secondary"):
            pp,cut=walk(rev,[anchors[k]],8)
            paths[k]={"count":len(pp),"truncated":cut,"paths":{hex8(e):[[hex8(t),hex8(pc),hex8(s),kind] for s,pc,t,kind in p] for e,p in pp.items()}}
            roots.update(pp)
        fs_paths,fs_cut=walk(rev,list(fs),8)
        bridges=[]
        for e in sorted(roots&fs_paths.keys()):
            bridges.append({"entry":hex8(e),"fs_reverse_path":[[hex8(t),hex8(pc),hex8(s),k] for s,pc,t,k in fs_paths[e]]})
        # Retain raw full bodies for all initial roots, limited expansion.
        fw,cut=walk(edges,sorted(roots),2,1200)
        focus=sorted(roots|set(fw))
        records=[]
        for e in focus:
            if e not in entries:continue
            ins=dis(e,entries[e])
            c=db.execute("SELECT c FROM decompilation WHERE entry=?",(hex8(e),)).fetchone()
            direct=[{"pc":hex8(pc),"target":hex8(t),"kind":k} for t,pc,k in edges[e]]
            literals=[]
            prev=None
            for pc,raw,m,d in ins:
                if len(raw)!=8:prev=None;continue
                n=int(pc,16);w=int.from_bytes(bytes.fromhex(raw),"little")
                if prev and prev[0]==n-4:
                    u=table_use(prev[1],w,prev[0])
                    if u and u[0]=="ADD":
                        b=read(u[2],160).split(b"\0",1)[0]
                        if len(b)>=4 and all(32<=x<127 for x in b):
                            literals.append({"pc":pc,"address":hex8(u[2]),"text":b.decode("ascii")})
                prev=(n,w)
            records.append({"entry":hex8(e),"end":hex8(entries[e]),"instructions":ins,"direct":direct,"literals":literals,"decompilation":c[0] if c else None})
        # Verify jump prelude and resolve relative table offsets.
        cases=[]
        pre=dis(0xd8adfc,0xd8ae28)
        if not any(x[2]=="ldrsw" and "x9, x8, lsl #2" in x[3] for x in pre):raise ValueError("secondary jump prelude mismatch")
        for state in range(8):
            slot=0x2160270+4*state; raw=read(slot,4)
            if len(raw)!=4:raise ValueError("unmapped secondary jump table")
            t=0x2160270+int.from_bytes(raw,"little",signed=True)
            cases.append({"state":state,"target":hex8(t),"inside_fde":0xd8ade0<=t<entries[0xd8ade0]})
        a.out.mkdir(parents=True,exist_ok=False)
        dump(a.out/"secondary_jump_table.json",cases)
        dump(a.out/"secondary_registration.json",{"factory_slots":list(map(hex8,reverse_reloc[0xd8bc00])),"state_slots":list(map(hex8,reverse_reloc[0xd8ade0])),"status_table":[{"slot":hex8(t),"target":hex8(v)} for t in range(0x26a8f90,0x26a9048,8) if (v:=resolved(t)) is not None]})
        for n,data in [("secondary_table",methods),("table_uses",refs),("anchor_slots",{k:list(map(hex8,v)) for k,v in anchor_slots.items()}),("incoming",incoming),("reverse_paths",paths),("fs_symbols",{hex8(k):v for k,v in fs.items()}),("fs_bridge_candidates",bridges),("focused_bodies",records)]:
            dump(a.out/(n+".json"),data)
        summary={"game":a.game,"words":nwords,"secondary_table_slots":len(methods),"table_use_candidates":len(refs),
                 "anchor_slots":{k:list(map(hex8,v)) for k,v in anchor_slots.items()},"direct_incoming":{k:sum(r["target"]==hex8(v) for r in incoming) for k,v in anchors.items()},
                 "fs_symbol_candidates":len(fs),"fs_direct_incoming":sum(int(r["target"],16) in fs for r in incoming),"fs_bridge_candidates":len(bridges),
                 "reverse_path_counts":{k:v["count"] for k,v in paths.items()},"reverse_path_truncated":{k:v["truncated"] for k,v in paths.items()},
                 "focused_functions":len(records),"expansion_truncated":cut,"fs_reverse_truncated":fs_cut,"secondary_business":"UNKNOWN","first_commit":"UNKNOWN"}
        dump(a.out/"summary.json",summary);print(json.dumps(summary))
if __name__=="__main__":main()
