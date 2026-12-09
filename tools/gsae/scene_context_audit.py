"""V0.20: scene component virtual methods and bounded global context provenance.

Outputs are witnesses/candidates, never an exhaustive no-write certificate.
"""
import argparse,json,re,struct,subprocess
from collections import defaultdict,deque
from pathlib import Path
from gsae import sha,ELF_SHA
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges,resolved,bl_target
from startup_ui_audit import owners
from verify_semantics import address_load
from context_window_audit import store_width,reg,imm

SLOT=0x2710848
COMPONENTS={
 "LangSelect":(0x1081a40,0x1081b60,0x2723f10,0x600),
 "PlayerSelect":(0x1081db0,0x1081ed0,0x2723f18,0x5e0),
 "Confirm":(0x1082100,0x1082220,0x2723f20,0x5f0),
 "Entry":(0x1082460,0x1082580,0x2723f28,0x5d0),
}
def hx(v):return f"{v:08x}"
def covers(off,width,target,n=1):return off<target+n and target<off+width
def load_provenance(root,off):
    if root=="slot" and off==0:return ("holder",0)
    if root=="holder" and off==0:return ("manager",0)
    if root=="manager" and off==0x90:return ("context",0)
    return None
def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser();p.add_argument("--game",choices=["sword","shield"],required=True)
    for n in ("elf","out"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game]:raise ValueError("ELF hash mismatch")
    elf=RelocatedElf(a.elf,[]);delta=0 if a.game=="sword" else 0x30
    rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
    own=owners(rr);bounds=defaultdict(set)
    for lo,hi in rr:
        if 0<hi-lo<=0x10000:bounds[lo].add(hi)
    entries={lo:next(iter(hi)) for lo,hi in bounds.items() if len(hi)==1}
    md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.detail=True
    def read(pc,n):
        off=elf.offset(pc-elf.base,n)
        return elf.data[off:off+n] if off is not None else b""
    def decode(e):return list(md.disasm(read(e,entries[e]-e),e)) if e in entries else []
    def row(i):return [hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str]
    components={};roots=set()
    for name,(wrapper,factory,got,size) in COMPONENTS.items():
        wrapper+=delta;factory+=delta
        table=resolved(elf,got)
        if table is None:raise ValueError("unresolved component "+name)
        # Verified installed primary address point = header+0x10.
        # Stop before secondary address point header at +0x98.
        methods=[]
        for off in range(0x10,0x98,8):
            target=resolved(elf,table+off)
            if target is not None:
                methods.append({"slot":hx(table+off),"vptr_offset":off-0x10,"target":hx(target),"fde":target in entries})
                roots.add(target)
        components[name]={"wrapper":hx(wrapper),"factory":hx(factory),"size":size,"got":hx(got),"table":hx(table),"primary":hx(table+0x10),"methods":methods,
          "factory_body":[row(i) for i in decode(factory)]}
        roots.update((wrapper,factory))
    # Scene parent virtual methods and callback neighborhood.
    for off in range(0x10,0xe0,8):
        target=resolved(elf,0x266ddd0+off)
        if target is not None:roots.add(target)
    # Bounded direct call graph, no implicit virtual closure.
    seen={};q=deque((r,0) for r in sorted(roots));indirect=[];edges=[]
    while q and len(seen)<1000:
        e,d=q.popleft()
        if e in seen or e not in entries:continue
        seen[e]=d
        for i in decode(e):
            if i.mnemonic in ("blr","br"):
                indirect.append({"entry":hx(e),"pc":hx(i.address),"instruction":i.mnemonic+" "+i.op_str})
            elif i.mnemonic=="bl":
                t=bl_target(i.address,int.from_bytes(i.bytes,"little"))
                if t is not None:
                    edges.append({"entry":hx(e),"pc":hx(i.address),"target":hx(t)})
                    if d<2:q.append((t,d+1))
    # Find raw global slot materializations, independently of Ghidra refs.
    global_roots=set();global_pcs=[];words=0
    for va,off,fs,ms,flags in elf.loads:
        if not flags&1:continue
        base=va+elf.base;buf=memoryview(elf.data)[off:off+fs-fs%4]
        for j,(w,) in enumerate(struct.iter_unpack("<I",buf)):
            words+=1
            if w&0x9f000000 not in (0x90000000,0x10000000):continue
            pc=base+4*j;ar=address_load(w,pc)
            if ar and ar[1]&~0xfff==SLOT&~0xfff:
                # broad page candidates, not confirmed slot accesses
                global_pcs.append(hx(pc))
                global_roots.update(lo for lo,hi in own(pc) if lo in entries)
    # Propagate same-instance provenance along CFG, merge with intersection.
    # Values are either known relevant absolute addresses or object+offset.
    # No heap/stack reloads or return alias summaries.
    def scan(e,initial):
        rows={i.address:i for i in decode(e)}
        if e not in rows:return None
        states={e:initial};queue=deque([e]);steps=0;stores={};unknown={};loads={}
        while queue and steps<40000:
            pc=queue.popleft();steps+=1;i=rows[pc];s=states[pc];n=dict(s);m=i.mnemonic;d=i.op_str
            try:kills={reg(i.reg_name(r)) for r in i.regs_access()[1]}
            except Exception:kills=set()
            for r in kills:n.pop(r,None)
            parts=[x.strip() for x in d.split(",")]
            if m in ("adr","adrp") and len(parts)==2:
                try:
                    v=imm(parts[1])
                    if v&~0xfff==SLOT&~0xfff:n[parts[0]]=("abs",v)
                except ValueError:pass
            elif m=="mov" and len(parts)==2 and parts[0].startswith("x") and parts[1].startswith("x") and parts[1] in s:n[parts[0]]=s[parts[1]]
            elif m in ("add","sub") and len(parts) in (3,4) and parts[0].startswith("x") and parts[1] in s and parts[2].startswith("#"):
                try:
                    off=imm(parts[2])*(4096 if len(parts)==4 and parts[3]=="lsl #12" else 1)
                    root,v=s[parts[1]];n[parts[0]]=(root,v+(off if m=="add" else -off))
                except ValueError:pass
            mm=re.search(r"\[(x\d+)(?:, (#-?(?:0x[0-9a-f]+|\d+)))?\](!)?",d)
            if mm and mm[1] in s:
                root,off=s[mm[1]];off+=imm(mm[2]) if mm[2] else 0
                if m=="ldr" and parts[0].startswith("x"):
                    v=("holder",0) if root=="abs" and off==SLOT else load_provenance(root,off)
                    if v:
                        n[parts[0]]=v
                        loads[pc]={"pc":hx(pc),"root":v[0],"instruction":m+" "+d}
                width=store_width(m,d)
                if width and ((root=="manager" and covers(off,width,0x90,8)) or (root=="context" and covers(off,width,0x562)) or (root=="holder" and covers(off,width,0,8))):
                    stores[pc]={"pc":hx(pc),"root":root,"offset":off,"width":width,"instruction":m+" "+d}
                if mm[3]:n[mm[1]]=(root,off)
                else:
                    post=re.search(r"\], (#-?(?:0x[0-9a-f]+|\d+))$",d)
                    if post:n[mm[1]]=(root,s[mm[1]][1]+imm(post[1]))
            elif m.startswith(("st","cas","swp")) and any(v[0] in ("manager","context","holder") and re.search(r"\["+r+r"(?:,|\])",d) for r,v in s.items()):
                unknown[pc]={"pc":hx(pc),"reason":"computed/unsupported store","instruction":m+" "+d}
            if m in ("bl","blr"):
                args={r:v for r,v in s.items() if r in {"x"+str(k) for k in range(8)} and v[0] in ("manager","context","holder")}
                if args:unknown[pc]={"pc":hx(pc),"reason":"argument effects unresolved","args":args,"instruction":m+" "+d}
                n={r:v for r,v in n.items() if r in {"x"+str(k) for k in range(19,29)}}
            if m in ("ret","br","eret","brk","hlt"):continue
            dest=[]
            if m=="b" or m.startswith("b.") or m in ("cbz","cbnz","tbz","tbnz"):
                try:dest.append(imm(parts[-1]))
                except ValueError:pass
                if m!="b":dest.append(pc+4)
            else:dest=[pc+4]
            for t in dest:
                if t not in rows:continue
                merged={r:v for r,v in states[t].items() if n.get(r)==v} if t in states else n.copy()
                if t not in states or merged!=states[t]:states[t]=merged;queue.append(t)
        return {"entry":hx(e),"steps":steps,"truncated":bool(queue),"loads":list(loads.values()),"stores":list(stores.values()),"unresolved":list(unknown.values())}
    reports=[]
    for e in sorted(global_roots|set(seen)|{0x101a8a0+delta}):
        # manager initializer explicitly verified param0, no guesses elsewhere.
        s={"x0":("manager",0)} if e==0x101a8a0+delta else {}
        r=scan(e,s)
        if r and (r["loads"] or r["stores"] or r["unresolved"] or e in seen or r["truncated"]):reports.append(r)
    # Retain exact primary method bodies to distinguish factories from callbacks.
    methods={int(m["target"],16) for c in components.values() for m in c["methods"]}
    bodies=[{"entry":hx(e),"instructions":[row(i) for i in decode(e)]} for e in sorted(methods|roots) if e in entries]
    a.out.mkdir(parents=True,exist_ok=False)
    def save(n,v):(a.out/(n+".json")).write_text(json.dumps(v,indent=2)+"\n")
    save("components",components);save("component_bodies",bodies);save("scene_edges",edges);save("scene_indirect",indirect);save("global_reports",reports)
    summary={"game":a.game,"elf_sha256":sha(a.elf),"words":words,"components":len(components),"primary_slots":sum(len(c["methods"]) for c in components.values()),"primary_methods_unique":len(methods),"scene_functions":len(seen),"scene_queue_truncated":bool(q),"scene_indirect":len(indirect),"global_page_candidates":len(global_pcs),"global_root_functions":len(global_roots),"reports":len(reports),"manager_store_witnesses":[{"entry":r["entry"],**s} for r in reports for s in r["stores"] if s["root"]=="manager"],"context_flag_store_witnesses":[{"entry":r["entry"],**s} for r in reports for s in r["stores"] if s["root"]=="context"],"holder_store_witnesses":[{"entry":r["entry"],**s} for r in reports for s in r["stores"] if s["root"]=="holder"],"unresolved_effects":sum(len(r["unresolved"]) for r in reports),"truncated_reports":sum(r["truncated"] for r in reports),"verdict":"UNKNOWN","limits":"global provenance witnesses only; direct graph depth2; no stack/heap aliases, arbitrary copies, virtual call resolution or temporal proof; per-PC intersection may lose aliases"}
    save("summary",summary);print(json.dumps(summary))
if __name__=="__main__":main()
