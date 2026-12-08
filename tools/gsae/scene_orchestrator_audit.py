"""V0.22: exact task factory selectors, type-linked continuation and scene owner lifecycle.
Static evidence only. Table windows and field coincidences are not dynamic call proofs.
"""
import argparse,json,re,struct,subprocess
from collections import defaultdict
from pathlib import Path
from gsae import sha,ELF_SHA
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges,resolved
from startup_ui_audit import owners
from shared_context_audit import imm_access
from verify_semantics import address_load

def hx(n):return f"{n:08x}"
def gfhash(s):
    h=0xcbf29ce484222645
    for b in s:h=((h^b)*0x100000001b3)&0xffffffffffffffff
    return h
def branch(pc,w):
    if w&0x7c000000!=0x14000000:return None
    n=w&0x3ffffff
    return pc+((n-(1<<26) if n&(1<<25) else n)<<2)
def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser();p.add_argument("--game",choices=["sword","shield"],required=True)
    for n in ("elf","out"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game]:raise ValueError("wrong ELF")
    elf=RelocatedElf(a.elf,[]);d=0 if a.game=="sword" else 0x30
    rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
    own=owners(rr);bb=defaultdict(set)
    for lo,hi in rr:
        if 0<hi-lo<=0x10000:bb[lo].add(hi)
    bounds={lo:next(iter(v)) for lo,v in bb.items() if len(v)==1}
    md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
    def read(pc,n):
        off=elf.offset(pc-elf.base,n);return elf.data[off:off+n] if off is not None else b""
    cache={}
    def body(e):
        if e not in cache:cache[e]=[[hx(i.address),i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(e,bounds[e]-e),e)] if e in bounds else []
        return cache[e]
    def string(pc):
        data=read(pc,160)
        s=data.split(b"\0",1)[0]
        return s.decode("ascii") if s and all(32<=b<127 for b in s) else None
    # Factory GOT slots in native constructor bodies. This retains all local
    # task primary slots + init/consumer/finish, not guessed business names.
    factory_targets=[0x10827b0,0x10828f0,0x1082a30,0x1082b70,0x1082f30,0x1083070,0x10831b0,0x10832f0,0x1083430,0x1083570,0x10836b0,0x10837f0,0x1083930,0x1083a70,0x1083bb0]
    tables={};focus={0xd86c60,0x1080210+d,0x1080b00+d,0x1080cc0+d,0x1080e80+d,0x1086010+d,0x101a8a0+d,0x101b5e0+d,0x101c740+d}
    def table(got,span):
        h=resolved(elf,got)
        if h is None:return None
        methods=[{"offset":o,"target":hx(t)} for o in range(0x10,span,8) if (t:=resolved(elf,h+o)) is not None and t in bounds]
        focus.update(int(m["target"],16) for m in methods)
        return {"got":hx(got),"header":hx(h),"methods":methods}
    for e in factory_targets:
        e+=d;focus.add(e)
        rows=body(e)
        for i,r in enumerate(rows[:-1]):
            if r[2]=="adrp" and r[3]=="x8, #0x2723000":
                m=re.fullmatch(r"x8, \[x8, #(0x[0-9a-f]+)\]",rows[i+1][3])
                if m and rows[i+1][2]=="ldr":
                    got=0x2723000+int(m[1],16)
                    t=table(got,0x68)
                    if t:tables[hx(e)]=t
    mgr=table(0x2723658,0x68)
    if not mgr:raise ValueError("scene owner GOT unavailable")
    # Exact branch selectors from CMP X8,X9 and equality branch in parent.
    values={};selectors=[]
    for r in body(0x1080210+d):
        pc,h,m,op=r
        mm=re.fullmatch(r"x9, #(0x[0-9a-f]+|\d+)(?:, lsl #(\d+))?",op)
        if mm and m in ("mov","movk"):
            v=int(mm[1],0);shift=int(mm[2] or 0)
            values["x9"]=v<<shift if m=="mov" else (values.get("x9",0)&~(0xffff<<shift))|(v<<shift)
        if m=="cmp" and op=="x8, x9":values["cmp"]=values.get("x9")
        if m in ("b.eq","b.ne") and "cmp" in values:
            selectors.append({"pc":pc,"hash":f'{values["cmp"]:016x}',"kind":m,"target":op})
            values.pop("cmp")
    keys={int(s["hash"],16) for s in selectors};names=[]
    for va,fo,fs,ms,flags in elf.loads:
        if flags&1:continue
        for m in re.finditer(rb"[A-Za-z_][A-Za-z0-9_./-]{1,127}\x00",elf.data[fo:fo+fs]):
            n=m.group()[:-1];h=gfhash(n)
            if h in keys:names.append({"hash":f"{h:016x}","name":n.decode(),"address":hx(va+elf.base+m.start())})
    # Literal name parameters from ADRP+ADD (task initialization names).
    literals=[]
    for e in sorted(focus):
        rows=body(e)
        for j,r in enumerate(rows[:-1]):
            if r[2]!="adrp":continue
            m=re.fullmatch(r"(x\d+), #(0x[0-9a-f]+)",r[3])
            if not m:continue
            for nxt in rows[j+1:j+5]:
                n=re.fullmatch(r"(x\d+), "+m[1]+r", #(0x[0-9a-f]+|\d+)",nxt[3])
                if nxt[2]=="add" and n:
                    address=int(m[2],16)+int(n[2],0);s=string(address)
                    if s:literals.append({"entry":hx(e),"pc":r[0],"use":nxt[0],"name":s,"address":hx(address)})
                    break
    # Identify base owner from ctor's first direct BL. Include the base table
    # methods derived from its constructor GOT loads and actual owner methods.
    ctor=body(0x101c740+d)
    first=next((branch(int(x[0],16),int.from_bytes(bytes.fromhex(x[1]),"little")) for x in ctor if x[2]=="bl"),None)
    if first:focus.add(first)
    base_tables=[]
    for e in (first,0x101c740+d):
        if e is None:continue
        rows=body(e)
        for i,r in enumerate(rows[:-1]):
            if r[2]!="adrp":continue
            mm=re.fullmatch(r"(x\d+), #(0x[0-9a-f]+)",r[3])
            if not mm:continue
            n=re.fullmatch(r"x\d+, \["+mm[1]+r", #(0x[0-9a-f]+|\d+)\]",rows[i+1][3])
            if n and rows[i+1][2]=="ldr":
                got=int(mm[2],16)+int(n[1],0)
                t=table(got,0x68)
                if t:base_tables.append({"ctor":hx(e),**t})
    # Native +108 store candidates across executable. Keep owner-specific
    # witnesses and raw B/BL incoming into identified scene owner functions.
    stores=[];incoming=[];words=0
    for va,fo,fs,ms,flags in elf.loads:
        if not flags&1:continue
        base=va+elf.base;buf=memoryview(elf.data)[fo:fo+fs-fs%4]
        for j,(w,) in enumerate(struct.iter_unpack("<I",buf)):
            pc=base+4*j;words+=1
            ac=imm_access(w)
            if ac and ac[0]=="write" and ac[3]<=0x108<ac[3]+ac[4]:
                stores.append({"pc":hx(pc),"disp":ac[3],"width":ac[4],"base_reg":ac[1],"value_reg":ac[2],"owners":[hx(lo) for lo,hi in own(pc)]})
            t=branch(pc,w)
            if t in focus:incoming.append({"pc":hx(pc),"target":hx(t),"owners":[hx(lo) for lo,hi in own(pc)]})
    # Exact FDE bodies of same-owner candidates plus bounded direct children.
    extra=set()
    for e in list(focus):
        for pc,h,m,op in body(e):
            if m=="bl" or m=="b":
                t=branch(int(pc,16),int.from_bytes(bytes.fromhex(h),"little"))
                if t in bounds:extra.add(t)
    focus|=extra
    # Add exact scene base and stack helpers. Addresses below 0x1000000
    # are verified separately in each edition, not blindly shifted.
    stack_roots={0x774040,0x774110,0x774630,0x774430,0x774770,0x773ce0,0x773d80,0x774070}
    scene_roots={0xff54f0+d,0xff5b20+d,0xff59f0+d,0x1087e20+d,0x1087f70+d,0x108a0c0+d,0x10899e0+d}
    focus|=stack_roots|scene_roots
    # Assert both editions independently match structural anchor bytes/
    # disassembly, not just the presence of a same-offset store.
    anchors={
      "stack_init":(0x773d14,"stp","xzr, xzr, [x19, #0x108]"),
      "stack_pop_a":(0x774220,"str","x8, [x19, #0x108]"),
      "stack_pop_b":(0x774258,"str","x9, [x19, #0x108]"),
      "stack_clear":(0x773de4,"str","xzr, [x19, #0x108]"),
      "append_size":(0x7746ac,"str","x8, [x19, #0x48]"),
      "reserve_size":(0x774600,"stp","x9, x8, [x19, #0x40]"),
      "confirm_type":(0x1080d04+d,"ldr","x8, [x8, #0xed8]"),
      "confirm_result":(0x1080d1c+d,"ldr","w22, [x21, #0x40]"),
      "confirm_compare":(0x1080d2c+d,"cmp","w22, #1"),
      "intro_end_factory":(0x1080d74+d,"bl",f"#0x{0x1083430+d:x}"),
      "back_factory":(0x1080dc4+d,"bl",f"#0x{0x1083570+d:x}"),
      "scene_dispatch":(0xff57b4+d,"blr","x9"),
      "scene_finish":(0xff5c64+d,"mov","w0, #1"),
      "state16":(0xd87aec,"str","w8, [x25]"),
    }
    checked=[]
    for name,(pc,m,op) in anchors.items():
        rows=list(md.disasm(read(pc,4),pc))
        if len(rows)!=1 or rows[0].mnemonic!=m or rows[0].op_str!=op:
            raise ValueError(f"anchor mismatch {name} {pc:x}: "+str([(i.mnemonic,i.op_str) for i in rows]))
        checked.append({"name":name,"pc":hx(pc),"bytes":rows[0].bytes.hex(),"instruction":m+" "+op})
    # Preserve local task owner bodies and candidates in related functions only.
    related=[r for r in stores if any(int(e,16) in focus for e in r["owners"])]
    a.out.mkdir(parents=True,exist_ok=False)
    def save(n,v):(a.out/(n+".json")).write_text(json.dumps(v,indent=2)+"\n")
    save("factory_tables",tables);save("owner_table",mgr);save("base_tables",base_tables);save("selectors",selectors);save("selector_names",names);save("task_literals",literals);save("offset108_stores",stores);save("related_stores",related);save("direct_incoming",incoming)
    save("focused_bodies",[{"entry":hx(e),"instructions":body(e)} for e in sorted(focus) if e in bounds])
    summary={"game":a.game,"elf_sha256":sha(a.elf),"words":words,"factory_tables":len(tables),"selector_compares":len(selectors),"selector_names":names,"owner_base":hx(first) if first else None,"base_table_candidates":len(base_tables),"offset108_stores":len(stores),"related_stores":len(related),"focused_bodies":len([e for e in focus if e in bounds]),"incoming":len(incoming),"verdict":"UNKNOWN","limits":"unsigned immediate store candidates only; receiver identity and task graph must be reviewed; no exhaustive alias, bulk or computed-store proof, no runtime"}
    save("verified_anchors",checked);summary["verified_anchors"]=len(checked)
    save("summary",summary);print(json.dumps(summary))
if __name__=="__main__":main()
