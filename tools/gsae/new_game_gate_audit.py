"""V0.24: conditional new-game gate proof and first-object field audit.
Local branch assumptions are explicit; unknown callee effects are not waived.
"""
import argparse,json,re,struct,subprocess
from collections import defaultdict,deque
from pathlib import Path
from gsae import sha,ELF_SHA
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges,resolved
from context_window_audit import store_width,reg,imm
from scene_orchestrator_audit import branch,gfhash
from shared_context_audit import imm_access

FLAG=0x7b290bcb4a8185b7
def hx(n):return f"{n:08x}"
def overlaps(off,width,target,size):return off<target+size and target<off+width
def load_result(main,trade,older=False):
    return max(0,3 if main==2 and older else main,2 if trade==4 else trade)
def request(load,flag):return int(bool(flag) or (load|1)==3)
def next_state(flag):return 3 if flag else 1
def generation(load,flag,ctx,ready):
    return request(load,flag)==0 and ctx==0 and bool(ready)

def local_slice(rows,start,aliases,choices,target=0x94,size=4,budget=10000):
    """May-alias witnesses along local CFG, no callee or stack/heap reload proof.
    Choices fix selected branch decisions to model the proposed path.
    """
    bypc={i.address:i for i in rows};q=deque([(start,tuple(sorted(aliases.items())))])
    seen=set();writes={};calls={};unknown={};exits=set()
    while q and len(seen)<budget:
        pc,t=q.popleft()
        if (pc,t) in seen:continue
        seen.add((pc,t));i=bypc.get(pc)
        if not i:exits.add(pc);continue
        s=dict(t);n=dict(s);m=i.mnemonic;op=i.op_str;parts=[p.strip() for p in op.split(",")]
        try:
            for r in i.regs_access()[1]:n.pop(reg(i.reg_name(r)),None)
        except Exception:unknown[pc]={"pc":hx(pc),"reason":"register effects unknown"}
        if m=="mov" and len(parts)==2 and parts[0].startswith("x") and parts[1] in s:n[parts[0]]=s[parts[1]]
        elif m in ("add","sub") and len(parts) in (3,4) and parts[0].startswith("x") and parts[1] in s and parts[2].startswith("#"):
            try:
                off=imm(parts[2])*(4096 if len(parts)==4 and parts[3]=="lsl #12" else 1)
                n[parts[0]]=s[parts[1]]+(off if m=="add" else -off)
            except ValueError:pass
        mm=re.search(r"\[(x\d+)(?:, (#-?(?:0x[0-9a-f]+|\d+)))?\](!)?",op)
        width=store_width(m,op)
        if mm and mm[1] in s:
            off=s[mm[1]]+(imm(mm[2]) if mm[2] else 0)
            if width and overlaps(off,width,target,size):writes[pc]={"pc":hx(pc),"offset":off,"width":width,"instruction":m+" "+op}
            elif m.startswith(("st","cas","swp")) and width is None:unknown[pc]={"pc":hx(pc),"reason":"unsupported store to tracked alias","instruction":m+" "+op}
            if mm[3]:n[mm[1]]=off
            else:
                post=re.search(r"\], (#-?(?:0x[0-9a-f]+|\d+))$",op)
                if post:n[mm[1]]=s[mm[1]]+imm(post[1])
        elif m.startswith(("st","cas","swp")) and any(re.search(r"\["+r+r"(?:,|\])",op) for r in s):
            unknown[pc]={"pc":hx(pc),"reason":"computed alias store","instruction":m+" "+op}
        if m in ("bl","blr","br","b"):
            dst=branch(pc,int.from_bytes(i.bytes,"little")) if m in ("bl","b") else None
            if m in ("bl","blr","br") or dst not in bypc:
                args={r:s[r] for r in ["x"+str(k) for k in range(9)] if r in s}
                if args:calls[pc]={"pc":hx(pc),"target":hx(dst) if dst is not None else None,"args":args,"instruction":m+" "+op}
            if m in ("bl","blr"):n={r:v for r,v in n.items() if r in {"x"+str(k) for k in range(19,29)}}
            if m=="br":exits.add(pc);continue
        if m in ("ret","eret","brk","hlt"):exits.add(pc);continue
        if m=="b" or m.startswith("b.") or m in ("cbz","cbnz","tbz","tbnz"):
            dst=imm(parts[-1]);dests=[dst] if m=="b" else ([dst] if choices.get(pc) is True else [pc+4] if choices.get(pc) is False else [dst,pc+4])
        else:dests=[pc+4]
        for dst in dests:
            if dst in bypc:q.append((dst,tuple(sorted(n.items()))))
            else:exits.add(dst)
    return {"start":hx(start),"assumed_branches":{hx(k):v for k,v in choices.items()},"visited_states":len(seen),"truncated":bool(q),"writes":list(writes.values()),"alias_argument_calls":list(calls.values()),"unresolved_alias_stores":list(unknown.values()),"exits":[hx(x) for x in sorted(exits)]}

def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser();p.add_argument("--game",choices=["sword","shield"],required=True)
    for n in ("elf","flags","out"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game]:raise ValueError("wrong ELF")
    if sha(a.flags)!="78e3cf740993a6f937546ea2e2ae7e2ad1c20c532e509fc4b87cceb2451b164f":raise ValueError("flag resource hash mismatch")
    elf=RelocatedElf(a.elf,[]);d=0 if a.game=="sword" else 0x30
    rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
    bb=defaultdict(set)
    for lo,hi in rr:
        if 0<hi-lo<=0x10000:bb[lo].add(hi)
    bounds={lo:next(iter(v)) for lo,v in bb.items() if len(v)==1}
    md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.detail=True
    def read(pc,n):
        off=elf.offset(pc-elf.base,n)
        if off is None:raise ValueError("unmapped "+hx(pc))
        return elf.data[off:off+n]
    cache={}
    def body(e):
        if e not in cache:cache[e]=list(md.disasm(read(e,bounds[e]-e),e)) if e in bounds else []
        return cache[e]
    checked=[]
    def check(name,pc,m,op):
        i=list(md.disasm(read(pc,4),pc))
        if len(i)!=1 or (i[0].mnemonic,i[0].op_str)!=(m,op):raise ValueError(f"{name} {pc:x}: "+str([(r.mnemonic,r.op_str) for r in i]))
        checked.append({"name":name,"pc":hx(pc),"bytes":i[0].bytes.hex(),"instruction":m+" "+op})
    # First object and State0/1/2/16 local control.
    anchors=[
      ("load_constructor",0xd869c0,"stp","x20, xzr, [x19, #0x88]"),
      ("load_result_write",0xd87dc4,"str","w0, [x19, #0x94]"),
      ("load_result_check4",0xd87dc0,"cmp","w0, #4"),
      ("state0_load",0xd86cd0,"ldr","w8, [x19, #0x94]"),
      ("state0_check5",0xd86cd4,"cmp","w8, #5"),
      ("state0_not5",0xd86cd8,"b.ne","#0xd87274"),
      ("state0_or",0xd87274,"orr","w8, w8, #1"),
      ("state0_check23",0xd87278,"cmp","w8, #3"),
      ("state0_new",0xd8727c,"b.ne","#0xd87930"),
      ("state1_value",0xd87930,"mov","w8, #1"),
      ("state1_write",0xd87938,"str","w8, [x25]"),
      ("state2_value",0xd86f2c,"mov","w8, #2"),
      ("state2_write",0xd86f30,"str","w8, [x25]"),
      ("state2_stack_wait",0xd86dd4,"tbnz","w0, #0, #0xd87c78"),
      ("state16_value",0xd87ae4,"mov","w8, #0x10"),
      ("state16_write",0xd87aec,"str","w8, [x25]"),
      ("other_route_clear",0xd87268,"str","wzr, [x19, #0x94]"),
      ("request_default",0xd86fbc,"str","wzr, [sp, #0x40]"),
      ("request_flag_branch",0xd87068,"tbz","w23, #0, #0xd8728c"),
      ("request_flag_one",0xd87070,"str","w9, [sp, #0x40]"),
      ("request_load_read",0xd8728c,"ldr","w8, [x19, #0x94]"),
      ("request_or",0xd87290,"orr","w8, w8, #1"),
      ("request_cmp",0xd87294,"cmp","w8, #3"),
      ("request_branch",0xd87298,"b.ne","#0xd87940"),
      ("request_load_one",0xd872e0,"str","w8, [sp, #0x40]"),
      ("request_zero",0xd87970,"str","wzr, [sp, #0x40]"),
      ("request_join",0xd87978,"b","#0xd87bd0"),
      ("request_address",0xd87bd4,"add","x1, sp, #0x40"),
      ("request_submit",0xd87bd8,"bl","#0xd8aaa0"),
      ("request_copy_read",0xd8ab90,"ldr","w8, [x19]"),
      ("request_copy_write",0xd8ab94,"str","w8, [x20, #0x90]"),
      ("context_base",0xd8ae28,"ldr","x21, [x20, #0x90]"),
      ("context_interface",0xd8ae30,"ldr","x8, [x21, #0x48]!"),
      ("context_read",0xd8ae48,"ldrb","w22, [x21, #0x51a]"),
      ("context_branch",0xd8ae54,"cbz","w22, #0xd8b27c"),
      ("resource_ready",0xd8af80,"tbnz","w0, #0, #0xd8b290"),
      ("request_read",0xd8b574,"ldr","w8, [x0, #0x90]"),
      ("request_cmp1",0xd8b578,"cmp","w8, #1"),
      ("request_nonzero",0xd8b580,"cbnz","w8, #0xd8b5e4"),
      ("second_call",0xd8b5a4,"bl",f"#0x{0x1006f50+d:x}"),
      ("context_set",0xd8afb8,"strb","w8, [x20, #0x51a]"),
      ("context_ctor_clear",0x10043fc+d,"strb","wzr, [x19, #0x562]"),
      ("context_setup_clear",0x1006e58+d,"strh","wzr, [x8]"),
      ("inner_missing",0x1561770+d,"mov","w8, #4"),
      ("inner_result",0x1561780+d,"str","w8, [x19, #0x338]"),
      ("outer_second_remap",0x1560a7c+d,"csel","w8, w8, w21, eq"),
      ("outer_max",0x1560a8c+d,"csel","w8, w9, w8, lt"),
      ("outer_result",0x1560aa0+d,"str","w8, [x19, #0x350]"),
    ]
    for x in anchors:check(*x)
    # Confirm actual jump-table slot identity and task method vtables.
    def jump_table(addr,count):return [addr+x[0] for x in struct.iter_unpack("<i",read(addr,count*4))]
    upper=jump_table(0x215ff04,18);secondary=jump_table(0x2160270,8)
    if [upper[i] for i in (0,1,2,6,16)]!=[0xd86cb0,0xd86edc,0xd86dcc,0xd87228,0xd86fa4] or secondary[:3]!=[0xd8ae28,0xd8af6c,0xd8af88]:raise ValueError("jump table mismatch")
    if resolved(elf,0x264d6a8)!=0xd86c60 or resolved(elf,0x264d9a0)!=0xd8ade0:raise ValueError("state methods mismatch")
    # Conditional local normal path. Distinguish state6 recovery and constructor.
    u=body(0xd86c60);alias={"x19":0,"x25":0x68}
    paths={
      "constructor":local_slice(body(0xd86960),0xd86960,{"x0":0},{}),
      "dispatch":local_slice(body(0xd87d80),0xd87d80,{"x0":0},{}),
      "state0_load4":local_slice(u,upper[0],alias,{0xd86cd8:True,0xd8727c:True}),
      "state1":local_slice(u,upper[1],alias,{}),
      "state2_empty":local_slice(u,upper[2],alias,{0xd86dd4:False}),
      "state6_recovery":local_slice(u,upper[6],alias,{}),
      "state16_flag0_load4":local_slice(u,upper[16],alias,{0xd87068:True,0xd87298:True}),
    }
    # The request-zero branch has no call between its final write and passing
    # &request. Preserve its raw path rather than claiming arbitrary memory safety.
    zero_tail=[[hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(0xd87970,12),0xd87970)]
    # Re-open dynamic flag argument table (three pairs). Do not mistake play
    # history flags for GAME_CLEAR_RIGHT_AFTER.
    names={int(x["hash"],16):x["name"] for x in json.loads(a.flags.read_text())}
    expected=[0x4562c6961c74460e,0x97eed939c804e4af,0xadf4ef67bf24ddae]
    keys=[]
    for j in range(3):
        pc=0x215ff50+16*j;app,key=struct.unpack("<QQ",read(pc,16))
        if key!=expected[j] or gfhash(names[key].encode())!=key:raise ValueError("play history flag table mismatch")
        keys.append({"address":hx(pc),"application_id":f"{app:016x}","key":f"{key:016x}","name":names[key]})
    startup_table=[]
    for j in range(47):
        pc=0x215ff80+16*j;key,value=struct.unpack("<QI4x",read(pc,16))
        startup_table.append({"address":hx(pc),"key":f"{key:016x}","name":names.get(key),"value":value})
    # Exact raw flag table type not inferred; generic reset path remains open.
    focus={0xd86960,0xd86c60,0xd87d80,0xd87fc0,0xd88170,0xd8aaa0,0xd8ade0,0xd8b560,0x1561710+d,0x1560870+d,0x153d540+d,0x153d5a0+d,0x15607c0+d,0x10040a0+d,0x1006730+d,0x1510f00+d,0x1511030+d,0x1511120+d}
    # Inspect nearby flagwork candidate map accesses for later receiver proof.
    map_candidates=[]
    for e in sorted(bounds):
        if not 0x150f000+d<=e<0x151c000+d:continue
        for i in body(e):
            ac=imm_access(int.from_bytes(i.bytes,"little"))
            if ac and overlaps(ac[3],ac[4],0x9f0,8):
                map_candidates.append({"entry":hx(e),"pc":hx(i.address),"instruction":i.mnemonic+" "+i.op_str,"kind":ac[0]});focus.add(e)
    # Resolve the flagwork virtual reset/read/write class and raw inbound edges.
    flag_methods={0x1510350+d:"reset",0x1510620+d:"load",0x1510bb0+d:"serialize",0x1512760+d:"map_init",0x1512e20+d:"map_cleanup",0x1510420+d:"reset_flag_table",0x1513560+d:"node_lookup_or_insert",0x1512be0+d:"map_factory"}
    focus.update(flag_methods)
    reset_slots=[]
    for va,(typ,val) in elf.reloc.items():
        if val is not None and val+elf.base in flag_methods:
            pc=va+elf.base
            reset_slots.append({"slot":hx(pc),"target":hx(val+elf.base),"role":flag_methods[val+elf.base],"neighbors":[{"offset":o,"slot":hx(pc+o),"target":hx(t)} for o in range(-0x48,0x41,8) if (t:=resolved(elf,pc+o)) is not None]})
    from startup_ui_audit import owners
    own=owners(rr);incoming=[]
    for va,fo,fs,ms,flags in elf.loads:
        if not flags&1:continue
        for j,(w,) in enumerate(struct.iter_unpack("<I",memoryview(elf.data)[fo:fo+fs-fs%4])):
            pc=va+elf.base+j*4;t=branch(pc,w)
            if t in flag_methods:
                oo=[lo for lo,hi in own(pc)]
                incoming.append({"pc":hx(pc),"target":hx(t),"role":flag_methods[t],"owners":[hx(e) for e in oo]});focus.update(oo)
    save_manager_candidates=[]
    # Exact class table neighbors + allocator/registration functions, not all
    # same-offset stores. Preserve callers for manual object-source audit.
    for r in reset_slots:
        if r["role"]=="reset":
            focus.update(int(x["target"],16) for x in r["neighbors"] if int(x["target"],16) in bounds)
    truth=[{"load":l,"flag":f,"context":c,"ready":r,"request":request(l,f),"second_state0_next":next_state(c),"generation":generation(l,f,c,r)} for l in range(6) for f in (0,1) for c in (0,1) for r in (0,1)]
    a.out.mkdir(parents=True,exist_ok=False)
    def save(n,v):(a.out/(n+".json")).write_text(json.dumps(v,indent=2)+"\n")
    save("flagwork_slots",reset_slots);save("flagwork_incoming",incoming)
    save("anchors",checked);save("paths",paths);save("request_zero_tail",zero_tail);save("play_history_keys",keys);save("startup_flag_queries",startup_table);save("map_candidates",map_candidates);save("truth_table",truth)
    save("focused_bodies",[{"entry":hx(e),"instructions":[[hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str] for i in body(e)]} for e in sorted(focus) if e in bounds])
    summary={"game":a.game,"elf_sha256":sha(a.elf),"elf_bytes":a.elf.stat().st_size,"flags_sha256":sha(a.flags),"anchors":len(checked),"paths":{k:{"states":v["visited_states"],"writes":v["writes"],"alias_argument_calls":len(v["alias_argument_calls"]),"truncated":v["truncated"]} for k,v in paths.items()},"startup_play_flags":keys,"startup_query_rows":len(startup_table),"startup_query_has_clear_flag":any(int(x["key"],16)==FLAG for x in startup_table),"map_candidates":len(map_candidates),"flagwork_slots":len(reset_slots),"flagwork_incoming":len(incoming),"truth_rows":len(truth),"verdict":"CONDITIONAL_ONLY","limits":"Local CFG branch assumptions, no arbitrary callee side effects, stack/heap reloads, flag-map default provenance, concurrent activity or runtime values. LoadResult=4 is sufficient but not necessary; Context=0 at second read is the actual gate."}
    save("summary",summary);print(json.dumps(summary))
if __name__=="__main__":main()
