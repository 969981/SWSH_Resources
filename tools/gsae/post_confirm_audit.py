"""V0.23: post-confirm task lifecycle, card identity flow and bounded effect audit.

Original ELF evidence only. Direct edges do not prove feasible execution.
"""
import argparse,json,subprocess
from pathlib import Path
from collections import defaultdict,deque,Counter
from gsae import sha,ELF_SHA
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges,resolved
from scene_orchestrator_audit import branch
from shared_context_audit import imm_access

TASKS={
 "State_Intro_End":(0x1083430,0x2723f80,0x1087e20,0x1087f70),
 "State_Loading_First":(0x10836b0,0x2723f90,0x1089e70,0x108a0c0),
 "State_Loading_Top":(0x10837f0,0x2723f98,0x108a130,0x108a180),
 "State_CardCreate":(0x1083930,0x2723fa0,0x1083d00,0x1083e50),
 "State_ForcedWait":(0x1083a70,0x2723fa8,0x1084020,0x1084070),
 "State_Loading_End":(0x1083bb0,0x2723fb0,0x1089640,0x10899e0),
}
def hx(x):return f"{x:08x}"
def display_id(value):return value%1000000
def payload_slot(index):return 8+index*8
def overlaps(off,width,target,n=1):return off<target+n and target<off+width

def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser();p.add_argument("--game",choices=["sword","shield"],required=True)
    for n in ("elf","out"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game]:raise ValueError("wrong ELF")
    elf=RelocatedElf(a.elf,[]);d=0 if a.game=="sword" else 0x30;h=0 if a.game=="sword" else 0x90
    rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
    bb=defaultdict(set)
    for lo,hi in rr:
        if 0<hi-lo<=0x10000:bb[lo].add(hi)
    bounds={lo:next(iter(v)) for lo,v in bb.items() if len(v)==1}
    md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
    def read(pc,n):
        off=elf.offset(pc-elf.base,n)
        return elf.data[off:off+n] if off is not None else b""
    cache={}
    def body(e):
        if e not in cache:
            cache[e]=[[hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(e,bounds[e]-e),e)] if e in bounds else []
        return cache[e]
    checked=[]
    def check(name,pc,m,op):
        rows=list(md.disasm(read(pc,4),pc))
        if len(rows)!=1 or rows[0].mnemonic!=m or rows[0].op_str!=op:
            raise ValueError(f"{name} {pc:x}: "+str([(i.mnemonic,i.op_str) for i in rows]))
        checked.append({"name":name,"pc":hx(pc),"bytes":rows[0].bytes.hex(),"instruction":m+" "+op})
    def call(name,pc,target):check(name,pc,"bl",f"#0x{target:x}")
    # Exact native data-flow witnesses, independent per edition.
    check("card_save_component",0x1083d58+d,"ldr","x20, [x8, #0x288]")
    call("card_build",0x1083e08+d,0x168e720+h)
    call("card_copy",0x1083e18+d,0x14fba10+d)
    check("builder_status",0x168e770+h,"ldr","x20, [x21, #0x1e8]")
    check("builder_buffer",0x168e754+h,"mov","x22, x1")
    call("builder_display_getter",0x168e8f8+h,0x1524d10+d)
    check("builder_display_store",0x168e8fc+h,"str","w0, [x22, #0x1c]")
    check("getter_raw_id",0x1524d10+d,"ldr","w8, [x0, #0x100]")
    check("getter_remainder",0x1524d2c+d,"msub","w0, w9, w10, w8")
    check("card_copy_dest",0x14fba28+d,"add","x0, x0, #0x60")
    check("card_copy_size",0x14fba2c+d,"mov","w2, #0x1c4")
    check("generator_setter",0x1524cf0+d,"str","w1, [x0, #0x100]")
    call("generator_refresh_getter",0x10071f4+d,0x1524d10+d)
    check("generator_refresh_value",0x10071f8+d,"str","w0, [sp, #0x24]")
    call("generator_refresh_copy",0x1007208+d,0x14fba10+d)
    check("timer_start",0x107fa44+d,"str","x0, [x19, #0xa8]")
    check("timer_poll_count",0x107fa6c+d,"cmp","w9, #0xa")
    check("timer_elapsed_threshold",0x107fae0+d,"cmp","x8, #4")
    call("loading_end_status_helper",0x1089974+d,0x107f990+d)
    call("loading_end_payload_getter",0x107f9c8+d,0x1524df0+d)
    check("payload_base",0x1524df0+d,"add","x0, x0, #0x60")
    call("loading_end_slot7",0x107f9d4+d,0xcc1760)
    call("loading_end_slot10",0x107f9e0+d,0xcc1760)
    check("payload_index_address",0xcc17ac,"add","x8, x20, w19, sxtw #3")
    check("payload_index_store",0xcc17b0,"str","x21, [x8, #8]")
    check("end_return",0x1089a6c+d,"mov","w0, #1")
    check("context_final_set",0xd8afb8,"strb","w8, [x20, #0x51a]")
    # Resolve installed task primary slots +38/+40/+48 and destructor slots.
    tasks={};roots={}
    for name,(factory,got,init,update) in TASKS.items():
        header=resolved(elf,got)
        if header is None:raise ValueError("missing task GOT")
        methods={f"{o:x}":resolved(elf,header+0x10+o) for o in (0,8,0x38,0x40,0x48)}
        if methods["38"]!=init+d or methods["40"]!=update+d or any(v not in bounds for v in methods.values()):
            raise ValueError("unexpected task table "+name)
        roots[name]={factory+d,*methods.values()}
        tasks[name]={"factory":hx(factory+d),"header":hx(header),"methods":{k:hx(v) for k,v in methods.items()}}
    roots["scene_cleanup"]={0xff5b20+d,0x1080e80+d}
    roots["generator_refresh"]={0x1006f50+d}
    watched={0x1006f50+d:"generator",0x1524cf0+d:"setter",0x1524d00+d:"raw_getter",0x1524d10+d:"display_getter",0x1524830+d:"status_reset",0x1524a60+d:"status_load",0x1524af0+d:"status_serialize",0x14fba10+d:"card_copy",0x168e720+h:"card_builder",0x101a8a0+d:"manager_init",0x1006730+d:"context_setup",0xd8ade0:"second_state"}
    graphs={};focus=set(watched)|{0xcc1760,0xcc1430,0xd6aa30,0xd6ac90,0xd6b680,0xd6b6b0,0xd6b6e0,0x107fa60+d,0x107fa30+d,0x107f990+d,0x1524df0+d,0x108b410+d,0x108b3f0+d}
    # Bounded direct call / external tail-branch exploration; maintain stage
    # separation, paths and unresolved exits. Internal branches are not calls.
    for name,seed in roots.items():
        q=deque((e,0,[]) for e in sorted(seed));seen=set();edges=[];hits=[];indirect=[];missing=[];boundary=set();candidates=[]
        while q and len(seen)<700:
            e,depth,path=q.popleft()
            if e in seen:continue
            seen.add(e)
            if e not in bounds:
                missing.append(hx(e));continue
            rows=body(e);focus.add(e)
            for pc,raw,m,op in rows:
                addr=int(pc,16);w=int.from_bytes(bytes.fromhex(raw),"little")
                ac=imm_access(w)
                if ac and any(overlaps(ac[3],ac[4],t,n) for t,n in ((0x100,4),(0x562,1),(0x51a,1),(0x90,8))):
                    candidates.append({"entry":hx(e),"pc":pc,"kind":ac[0],"disp":ac[3],"width":ac[4],"instruction":m+" "+op})
                if m in ("blr","br"):
                    indirect.append({"entry":hx(e),"pc":pc,"instruction":m+" "+op})
                if m not in ("bl","b"):continue
                t=branch(addr,w)
                if t is None or (m=="b" and e<=t<bounds[e]):continue
                edge={"from":hx(e),"pc":pc,"to":hx(t),"kind":m}
                edges.append(edge)
                if t in watched:hits.append({"kind":watched[t],"path":path+[edge]})
                if depth<3:q.append((t,depth+1,path+[edge]))
                else:boundary.add(t)
        graphs[name]={"roots":[hx(x) for x in sorted(seed)],"functions":len(seen),"edges":edges,"watched_calls":hits,"indirect":indirect,"missing_fde":missing,"depth_boundary":[hx(x) for x in sorted(boundary)],"queue_truncated":bool(q),"offset_candidates":candidates}
    # All candidate accesses above are not receiver-identity witnesses.
    a.out.mkdir(parents=True,exist_ok=False)
    def save(n,v):(a.out/(n+".json")).write_text(json.dumps(v,indent=2)+"\n")
    save("tasks",tasks);save("anchors",checked);save("stage_graphs",graphs)
    save("focused_bodies",[{"entry":hx(e),"instructions":body(e)} for e in sorted(focus) if e in bounds])
    summary={"game":a.game,"elf_sha256":sha(a.elf),"verified_anchors":len(checked),"tasks":len(tasks),"focused_bodies":sum(e in bounds for e in focus),
      "stages":{k:{"functions":v["functions"],"edges":len(v["edges"]),"indirect":len(v["indirect"]),"missing_fde":len(v["missing_fde"]),"depth_boundary":len(v["depth_boundary"]),"queue_truncated":v["queue_truncated"],"offset_candidates":len(v["offset_candidates"]),"watched":dict(Counter(x["kind"] for x in v["watched_calls"]))} for k,v in graphs.items()},
      "verdict":"UNKNOWN","limits":"direct reachability depth3/cap700 per stage; offset matches not alias proof; indirect dispatch, bulk writes, async side effects, data races and actual new-game order not resolved"}
    save("summary",summary);print(json.dumps(summary))
if __name__=="__main__":main()
