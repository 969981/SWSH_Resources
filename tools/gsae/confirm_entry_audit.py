"""V0.21: inventory event result consumers and scene-completion witnesses.
Raw offset coincidences remain candidates until receiver identity is established.
"""
import argparse,json,struct,subprocess,re
from collections import defaultdict,deque
from pathlib import Path
from gsae import sha,ELF_SHA
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges,resolved,bl_target
from startup_ui_audit import owners
from scene_context_audit import COMPONENTS
from shared_context_audit import imm_access

FIELDS={0x5f4:"LangSelect",0x5cc:"PlayerSelect",0x5e8:"Confirm",0x108:"scene_task"}
def hx(x):return f"{x:08x}"
def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser();p.add_argument("--game",choices=["sword","shield"],required=True)
    for n in ("elf","out"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game]:raise ValueError("wrong ELF")
    elf=RelocatedElf(a.elf,[]);delta=0 if a.game=="sword" else 0x30
    rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
    own=owners(rr);bounds=defaultdict(set)
    for lo,hi in rr:
        if 0<hi-lo<=0x10000:bounds[lo].add(hi)
    entries={lo:next(iter(hi)) for lo,hi in bounds.items() if len(hi)==1}
    md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
    def read(pc,n):
        off=elf.offset(pc-elf.base,n)
        return elf.data[off:off+n] if off is not None else b""
    def dis(lo,hi):return [[hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(lo,hi-lo),lo)]
    roots=set();tables={}
    for name,header,end in [("scene",0x266ddd0,0x170)]+[(k,resolved(elf,v[2]),0x100) for k,v in COMPONENTS.items()]:
        rows=[]
        for off in range(0x10,end,8):
            t=resolved(elf,header+off)
            if t is not None and t in entries:
                rows.append({"offset":off,"target":hx(t)});roots.add(t)
        tables[name]=rows
    # Include local scene family and first state machine, plus exact predicate and entry tail.
    local={e for e in entries if 0x107fb00+delta<=e<0x108c800+delta}
    local|={0xd86c60,0x101b5e0+delta,0xffa290+delta}
    targets=roots|local
    accesses=[];incoming=[];words=0
    for va,fo,fs,ms,flags in elf.loads:
        if not flags&1:continue
        base=va+elf.base
        for i,(w,) in enumerate(struct.iter_unpack("<I",memoryview(elf.data)[fo:fo+fs-fs%4])):
            pc=base+4*i;words+=1
            ac=imm_access(w)
            if ac and ac[3] in FIELDS and ac[4] in (4,8):
                kind,rn,rt,off,width=ac
                oo=[lo for lo,hi in own(pc)]
                # all three result-field reads, but task offset is very common:
                # only retain scene-related owning functions for task access.
                if off!=0x108 or any(e in targets for e in oo):
                    accesses.append({"pc":hx(pc),"kind":kind,"field":hex(off),"base_reg":rn,"width":width,"owners":[hx(e) for e in oo],"local":any(e in targets for e in oo),"window":dis(pc-32,pc+32)})
            if w&0x7c000000==0x14000000:
                n=w&0x3ffffff;t=pc+((n-(1<<26) if n&(1<<25) else n)<<2)
                if t in targets:
                    incoming.append({"pc":hx(pc),"target":hx(t),"kind":"BL" if w&0xfc000000==0x94000000 else "B","owners":[hx(lo) for lo,hi in own(pc)]})
    # Focus full bodies for scene and local consumers; all field candidates with
    # owners nearby, and exact callers of component consumer methods.
    focus=targets|{int(e,16) for r in accesses if r["local"] for e in r["owners"]}
    focus|={int(e,16) for r in incoming if int(r["target"],16) in roots for e in r["owners"]}
    bodies=[{"entry":hx(e),"instructions":dis(e,entries[e])} for e in sorted(focus) if e in entries]
    # Resolve known game-modified FNV-1a against exact ASCII strings in ELF.
    keys={0x4e037850425419da,0x4e03795042541b8d}
    names=[]
    for va,fo,fs,ms,flags in elf.loads:
        if flags&1:continue
        for m in re.finditer(rb"[A-Za-z_][A-Za-z0-9_./-]{1,127}\x00",elf.data[fo:fo+fs]):
            name=m.group()[:-1];h=0xcbf29ce484222645
            for b in name:h=((h^b)*0x100000001b3)&0xffffffffffffffff
            if h in keys:names.append({"name":name.decode(),"hash":f"{h:016x}","address":hx(va+elf.base+m.start())})
    # Independently resolve actual task method relocation slots and constructor
    # GOT references, and preserve the scene-task manager's nearby raw FDEs.
    consumers={0x1085970+delta,0x1088130+delta,0x1089180+delta}
    relocation_slots=[]
    for va,(typ,val) in elf.reloc.items():
        if val is not None and val+elf.base in consumers:
            slot=va+elf.base
            relocation_slots.append({"slot":hx(slot),"target":hx(val+elf.base),"neighbors":[{"offset":i,"target":hx(t)} for i in range(-0x50,0x51,8) if (t:=resolved(elf,slot+i)) is not None]})
    manager_bodies=[{"entry":hx(e),"instructions":dis(e,entries[e])} for e in sorted(entries) if 0x101a8a0+delta<=e<0x101c5a0+delta or 0x1018c60+delta<=e<0x10197c0+delta]
    a.out.mkdir(parents=True,exist_ok=False)
    def save(n,v):(a.out/(n+".json")).write_text(json.dumps(v,indent=2)+"\n")
    save("tables",tables);save("field_accesses",accesses);save("direct_incoming",incoming);save("focused_bodies",bodies);save("event_names",names)
    summary={"game":a.game,"elf_sha256":sha(a.elf),"words":words,"local_functions":len(local),"table_targets":len(roots),"focused_bodies":len(bodies),"accesses":len(accesses),"local_accesses":sum(r["local"] for r in accesses),"direct_incoming":len(incoming),"event_name_matches":names,"verdict":"UNKNOWN","limits":"exact unsigned immediate field accesses only; local FDE range is candidate ownership, not receiver proof; no full dynamic dispatch, indirect aliases, computed offsets or event timing proof"}
    save("consumer_relocations",relocation_slots);save("scene_task_manager",manager_bodies)
    summary["consumer_relocations"]=len(relocation_slots);summary["scene_task_manager_bodies"]=len(manager_bodies)
    save("summary",summary);print(json.dumps(summary))
if __name__=="__main__":main()
