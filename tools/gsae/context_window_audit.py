"""V0.19: original-ELF context argument witnesses and scheduler table recovery.

A bounded may-alias witness search; absence of a witness is not a no-write proof.
"""
import argparse,json,re,subprocess
from collections import deque,defaultdict
from pathlib import Path
from gsae import sha,ELF_SHA
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges,bl_target,resolved

def hx(x):return f"{x:08x}"
def reg(s):
    s=s.strip()
    if re.fullmatch(r"[xw](?:[0-9]|[12][0-9]|30)",s):return "x"+s[1:]
    return s
def imm(s):return int(s.removeprefix("#"),0)
def store_width(m,operands):
    # Fixed-width plain/pair/unscaled/exclusive stores, no arbitrary register offset.
    if m.startswith(("strb","sturb","stlrb","stxrb","stlxrb")):return 1
    if m.startswith(("strh","sturh","stlrh","stxrh","stlxrh")):return 2
    if not m.startswith(("str","stur","stp","stnp","stlr","stxr","stlxr")):return None
    rs=operands.split("[",1)[0].strip(" ,").split(",")
    if m.startswith(("stxr","stlxr")):rs=rs[1:]
    count=2 if m.startswith(("stp","stnp")) else 1
    if len(rs)<count:return None
    widths={"x":8,"w":4,"q":16,"d":8,"s":4,"h":2,"b":1}
    try:return sum(widths[r.strip()[0]] for r in rs[:count])
    except (KeyError,IndexError):return None
def overlap(off,width):return off<=0x562<off+width

def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser()
    p.add_argument("--game",choices=["sword","shield"],required=True)
    for n in ("elf","out"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game]:raise ValueError("wrong ELF")
    elf=RelocatedElf(a.elf,[])
    rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
    ranges=defaultdict(set)
    for lo,hi in rr:
        if 0<hi-lo<=0x10000:ranges[lo].add(hi)
    entries={lo:next(iter(hi)) for lo,hi in ranges.items() if len(hi)==1}
    md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.detail=True
    cache={}
    def read(pc,n):
        pos=elf.offset(pc-elf.base,n)
        return elf.data[pos:pos+n] if pos is not None else b""
    def ins(e):
        if e not in cache:
            hi=entries.get(e,e)
            cache[e]=list(md.disasm(read(e,hi-e),e))
        return cache[e]
    delta=0 if a.game=="sword" else 0x30
    # Raw constructor instructions load GOT slots 02723490 and 027235e0.
    tables={}
    for name,got,span in (("context",0x2723490,0x90),("scheduler",0x27235e0,0xd0)):
        table=resolved(elf,got)
        if table is None:raise ValueError("unresolved "+name)
        slots=[]
        for off in range(0,span,8):
            t=resolved(elf,table+off)
            if t is not None:
                slots.append({"offset":off,"slot":hx(table+off),"target":hx(t),"fde_entry":t in entries})
        tables[name]={"got":hx(got),"header":hx(table),"slots":slots}
    # The scheduler's task object constructors and nearby FDEs are retained
    # independently of old Ghidra's missing bodies.
    sched_roots={0x1018fe0+delta,0x10194a0+delta,0x10195a0+delta,0x1019670+delta,0x1019f90+delta,0x101a5c0+delta}
    sched_roots.update(int(s["target"],16) for s in tables["scheduler"]["slots"] if s["fde_entry"])
    sched_roots.update(e for e in entries if 0x1019700+delta<=e<0x101a8a0+delta)
    scheduler=[]
    for e in sorted(sched_roots):
        if e not in entries:continue
        rows=ins(e)
        if not rows:continue
        scheduler.append({"entry":hx(e),"instructions":[[hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str] for i in rows]})
    # May-alias propagation along intraprocedural CFG. Exact Context-derived
    # offsets only; never treat arbitrary loaded pointers as Context aliases.
    def analyze(e,initial,budget=18000):
        rows={i.address:i for i in ins(e)}
        q=deque([(e,tuple(initial))]);seen=set();writes=[];calls=[];unknown=[];bulk=[]
        def window(pc):
            return [[hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str] for n in range(pc-16,pc+12,4) if (i:=rows.get(n)) is not None]
        while q and len(seen)<budget:
            pc,st=q.popleft()
            if (pc,st) in seen:continue
            seen.add((pc,st));i=rows.get(pc)
            if not i:continue
            m=i.mnemonic;d=i.op_str;state=dict(st);after=dict(state)
            try:kills={reg(i.reg_name(r)) for r in i.regs_access()[1]}
            except Exception:kills=set();unknown.append({"pc":hx(pc),"reason":"register access unavailable"})
            for r in kills:after.pop(r,None)
            parts=[x.strip() for x in d.split(",")]
            # MOV Xd,Xn or ADD/SUB Xd,Xn,#imm, with optional shifted immediate.
            if m=="mov" and len(parts)==2 and parts[0].startswith("x") and parts[1].startswith("x") and reg(parts[1]) in state:
                after[parts[0]]=state[reg(parts[1])]
            elif m in ("add","sub") and len(parts) in (3,4) and parts[0].startswith("x") and reg(parts[1]) in state and parts[2].startswith("#"):
                try:
                    n=imm(parts[2])*(4096 if len(parts)==4 and parts[3]=="lsl #12" else 1)
                    after[parts[0]]=state[reg(parts[1])]+(n if m=="add" else -n)
                except ValueError:pass
            # Effective offset from a Context alias; pre/post-index supported.
            mem=re.search(r"\[(x\d+)(?:, (#-?(?:0x[0-9a-f]+|\d+)))?\](!)?",d)
            width=store_width(m,d)
            if mem and mem[1] in state:
                off=state[mem[1]]+(imm(mem[2]) if mem[2] else 0)
                if width and overlap(off,width):
                    writes.append({"pc":hx(pc),"offset":off,"width":width,"instruction":m+" "+d,"window":window(pc)})
                elif m.startswith(("st","cas","swp")) and width is None:
                    unknown.append({"pc":hx(pc),"reason":"unsupported store with Context alias","instruction":m+" "+d})
                if mem[3]:after[mem[1]]=off
                else:
                    post=re.search(r"\], (#-?(?:0x[0-9a-f]+|\d+))$",d)
                    if post:after[mem[1]]=state[mem[1]]+imm(post[1])
            elif m.startswith(("st","cas","swp")) and any(re.search(r"\["+r+r"(?:,|\])",d) for r in state):
                unknown.append({"pc":hx(pc),"reason":"computed store address","instruction":m+" "+d})
            if m in ("bl","blr","br","b"):
                target=bl_target(pc,int.from_bytes(i.bytes,"little")) if m=="bl" else None
                if m=="b" and d.startswith("#"):
                    try:target=imm(d)
                    except ValueError:pass
                args=tuple((r,state[r]) for r in ("x0","x1","x2","x3","x4","x5","x6","x7") if r in state)
                if args and (m in ("bl","blr","br") or target not in rows):
                    calls.append({"pc":hx(pc),"target":hx(target) if target is not None else None,"kind":m,"args":dict(args),"window":window(pc)})
                if m in ("bl","blr"):
                    # AAPCS64 caller saved regs are killed, callee-saved retained.
                    after={r:v for r,v in after.items() if r in {"x"+str(k) for k in range(19,29)}}
                if m=="br":continue
            if m in ("ret","eret","brk","hlt"):continue
            dest=[]
            if m=="b" or m.startswith("b.") or m in ("cbz","cbnz","tbz","tbnz"):
                try:dest.append(imm(parts[-1]))
                except ValueError:pass
                if m!="b":dest.append(pc+4)
            else:dest=[pc+4]
            s=tuple(sorted(after.items()))
            for n in dest:
                if n in rows:q.append((n,s))
        def uniq(xs):return list({json.dumps(x,sort_keys=True):x for x in xs}.values())
        return {"entry":hx(e),"initial":dict(initial),"visited":len(seen),"truncated":bool(q),
                "writes":uniq(writes),"calls":uniq(calls),"unknown":uniq(unknown)}
    # Positive controls independently show the real flag resets. Separate
    # generator-root argument exploration from initializer-root observations.
    positive=[]
    for e in (0x10040a0+delta,0x1006730+delta):
        positive.append(analyze(e,(("x0",0),)))
    q=deque([(0x1006f50+delta,(("x0",0),),0)])
    visited=set();reports=[];unresolved=[];depth_limit=8;cap=500
    while q and len(visited)<cap:
        e,initial,d=q.popleft()
        if (e,initial) in visited:continue
        visited.add((e,initial))
        if e not in entries:
            unresolved.append({"entry":hx(e),"args":dict(initial),"reason":"missing FDE"});continue
        r=analyze(e,initial);reports.append(r)
        for c in r["calls"]:
            if c["target"] is None or d>=depth_limit:
                unresolved.append({"caller":r["entry"],"call":c,"reason":"indirect or depth limit"})
            else:q.append((int(c["target"],16),tuple(sorted(c["args"].items())),d+1))
    a.out.mkdir(parents=True,exist_ok=False)
    def save(n,v):(a.out/(n+".json")).write_text(json.dumps(v,indent=2)+"\n")
    save("tables",tables);save("scheduler_bodies",scheduler);save("positive_controls",positive);save("generator_context_paths",reports);save("unresolved",unresolved)
    summary={"game":a.game,"elf_sha256":sha(a.elf),"scheduler_bodies":len(scheduler),"generator_context_summaries":len(reports),
      "generator_overlap_witnesses":sum(len(r["writes"]) for r in reports),"positive_control_writes":sum(len(r["writes"]) for r in positive),
      "unresolved_context_calls":len(unresolved),"unknown_address_candidates":sum(len(r["unknown"]) for r in reports),
      "truncated_functions":sum(r["truncated"] for r in reports),"queue_truncated":bool(q),
      "verdict":"UNKNOWN","limits":"Argument-derived witness search; not full interprocedural may-write analysis. No stack spills/loads, global reload provenance, indirect dispatch, context alias through heap/return, caller-side scene lifetimes, or arbitrary bulk-copy range analysis."}
    # Preserve the known third call via stack reload, even if the witness
    # analysis does not model stack memory. No claim of automatic alias proof.
    helper=0x100a950+delta;leaf=0x1009f80+delta
    stack_calls=[]
    for i in ins(helper):
        if i.mnemonic=="bl" and bl_target(i.address,int.from_bytes(i.bytes,"little"))==leaf:
            stack_calls.append({"pc":hx(i.address),"window":[[hx(x.address),x.bytes.hex(),x.mnemonic,x.op_str] for x in ins(helper) if i.address-24<=x.address<=i.address+8]})
    save("helper_call_windows",stack_calls)
    summary["helper_raw_call_sites"]=len(stack_calls)
    save("summary",summary);print(json.dumps(summary))
if __name__=="__main__":main()
