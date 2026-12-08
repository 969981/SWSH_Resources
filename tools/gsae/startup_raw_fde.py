"""Raw FDE disassembly to recover instructions absent from baseline Ghidra."""
import argparse,json,struct,subprocess
from collections import defaultdict,deque
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
from gsae import sha,ELF_SHA,connect,dump
from startup_constructor import DB_HASH,resolved
from load_worker_audit import fde_ranges,bl_target
from startup_ui_audit import owners
from verify_semantics import address_load,add_imm

def main():
    p=argparse.ArgumentParser()
    for n in ("elf","db","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True);a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game] or sha(a.db)!=DB_HASH[a.game]:raise ValueError("source mismatch")
    from relocated_elf import RelocatedElf
    with connect(a.db) as db:
        elf=RelocatedElf(a.elf,[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")])
        ranges=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
        own=owners(ranges)
        md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.skipdata=True
        def read(gva,n):
            off=elf.offset(gva-elf.base,n)
            return elf.data[off:off+n] if off is not None else b""
        def dis(lo,hi):
            return [[f"{i.address:08x}",i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(lo,hi-lo),lo)]
        def cstring(addr):
            b=read(addr,160).split(b"\0",1)[0]
            return b.decode("ascii") if len(b)>=4 and all(32<=c<127 for c in b) else None
        # Discover GOT and direct references to the upper table, using its
        # verified slot and header; include both complete and missing functions.
        table=0x264d650
        if resolved(elf,table+0x58)!=0xd86c60:raise ValueError("upper table mismatch")
        got={va+elf.base for va,(typ,val) in elf.reloc.items() if val is not None and val+elf.base==table}
        targets=got|{table,table+0x10,table+0x78,table+0xb8}
        pages={x&~0xfff for x in targets};hits=[]
        for va,off,fs,ms,flags in elf.loads:
            if not flags&1:continue
            words=memoryview(elf.data)[off:off+fs-fs%4]
            for i,(w,) in enumerate(struct.iter_unpack("<I",words)):
                if w&0x9f000000 not in (0x90000000,0x10000000):continue
                pc=va+elf.base+i*4; ar=address_load(w,pc)
                if not ar or ar[1]&~0xfff not in pages:continue
                reg,base=ar
                for j in range(1,5):
                    if i+j>=len(words)//4:break
                    w2=struct.unpack_from("<I",words,(i+j)*4)[0]
                    # Candidate only, no register clobber proof for gaps.
                    ad=add_imm(w2)
                    val=base+ad[2] if ad and ad[1]==reg else None
                    if w2&0xffc00000==0xf9400000 and (w2>>5)&31==reg:val=base+((w2>>10)&0xfff)*8
                    if val in targets:
                        hits.append({"pc":f"{pc:08x}","use":f"{pc+j*4:08x}","target":f"{val:08x}","gap":j,"owners":[f"{lo:08x}" for lo,hi in own(pc)]})
        # State 1 factory installs these three relocated tables; enumerate
        # all executable slots within bounded table windows. Exact class
        # boundaries beyond the installed address points remain candidates.
        scene_tables=[]
        scene_roots=set()
        for slot,points in [(0x271e508,[0x10,0xf0,0x130]),(0x271e510,[0x10]),(0x271e520,[0x10])]:
            base=resolved(elf,slot)
            row={"got":f"{slot:08x}","base":f"{base:08x}" if base else None,"installed_address_points":points,"slots":[]}
            if base:
                for off in range(0,max(points)+0x80,8):
                    t=resolved(elf,base+off)
                    if t is None:continue
                    if not any(v<=t-elf.base<v+fs and flags&1 for v,fo,fs,ms,flags in elf.loads):continue
                    row["slots"].append({"offset":off,"target":f"{t:08x}"})
                    if any(lo==t for lo,hi in own(t)):scene_roots.add(t)
            scene_tables.append(row)
        print("SCENE_TABLES",json.dumps(scene_tables))
        roots={0xd88af0,0xd88880,0x107fb00,0x1081a40,0x1081db0}
        roots.update(scene_roots)
        # Resolve direct BL references to derived constructor and explicit UI
        # initialization anchors, independent of baseline Ghidra coverage.
        direct_incoming=[]
        wanted={0xd86960,0xd88af0,0x107fb00}
        if a.game=="shield":wanted.add(0x107fb30)
        for va,off,fs,ms,flags in elf.loads:
            if not flags&1:continue
            for i,(w,) in enumerate(struct.iter_unpack("<I",memoryview(elf.data)[off:off+fs-fs%4])):
                if w&0xfc000000!=0x94000000:continue
                pc=va+elf.base+i*4;t=bl_target(pc,w)
                if t in wanted:
                    o=[f"{lo:08x}" for lo,hi in own(pc)]
                    direct_incoming.append({"pc":f"{pc:08x}","target":f"{t:08x}","owners":o})
                    roots.update(int(x,16) for x in o)
        print("DIRECT_INCOMING",json.dumps(direct_incoming))
        roots.update(int(x,16) for h in hits for x in h["owners"])
        q=deque((x,0) for x in sorted(roots));seen=set();records=[]
        while q and len(seen)<240:
            entry,depth=q.popleft()
            if entry in seen:continue
            seen.add(entry)
            rr=[(lo,hi) for lo,hi in own(entry) if lo==entry and hi-lo<=0x10000]
            if not rr:continue
            lo,hi=rr[0];rows=dis(lo,hi);lits=[];direct=[];stores=[]
            previous=None
            for addr,h,m,d in rows:
                pc=int(addr,16)
                if len(h)!=8:continue
                w=int.from_bytes(bytes.fromhex(h),"little");t=bl_target(pc,w)
                if t is not None:
                    direct.append([addr,f"{t:08x}"])
                    if depth<2:q.append((t,depth+1))
                ar=address_load(w,pc);ad=add_imm(w)
                if previous and previous[2]==pc-4 and ad and ad[1]==previous[0]:
                    value=previous[1]+ad[2];s=cstring(value)
                    if s:lits.append({"pc":addr,"address":f"{value:08x}","string":s})
                previous=(*ar,pc) if ar else None
                if m.startswith("st") and ("#0x68]" in d or "#0x60]" in d or d.endswith(", [x21]") or d.endswith(", [x19]")):stores.append([addr,m,d])
            record={"entry":f"{entry:08x}","end":f"{hi:08x}","depth":depth,"instructions":rows,"direct":direct,"literals":lits,"stores":stores}
            records.append(record)
            if entry in roots:print("RAW_ROOT",json.dumps(record))
        a.out.mkdir(parents=True,exist_ok=False);dump(a.out/"raw_table_refs.json",hits);dump(a.out/"raw_fde_bodies.json",records);dump(a.out/"scene_tables.json",scene_tables);dump(a.out/"direct_incoming.json",direct_incoming)
        summary={"game":a.game,"table":f"{table:08x}","got":[f"{x:08x}" for x in sorted(got)],"reference_candidates":len(hits),"functions":len(records),"roots":[f"{x:08x}" for x in sorted(roots)],"scene_table_slots":sum(len(x["slots"]) for x in scene_tables),"direct_incoming":len(direct_incoming)}
        dump(a.out/"summary.json",summary);print(json.dumps(summary))
if __name__=="__main__":main()
