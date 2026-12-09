"""V0.25 GDB staged hardware-only observation. No guest writes or injected calls.

Source from repository checkout in GDB with Python. See docs/research/gsae-v0.25.md.
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
import gdb
import hashlib
import json
import time
from joint_lifecycle_trace import ELF_SHA, STAGES, MODES, manifest, manifest_json, watches, watch_json

SESSION=None

def reg(name):
    return int(gdb.parse_and_eval("$"+name))&((1<<64)-1)

def raw(addr,n):
    if not addr:raise ValueError("null address")
    return bytes(gdb.selected_inferior().read_memory(addr,n))

def u(addr,n):return int.from_bytes(raw(addr,n),"little")

def snapshot(base):
    mh=u(base+0x2610848,8);manager=u(mh,8);ctx=u(manager+0x90,8)
    sh=u(base+0x2610798,8);sm=u(sh,8);status=u(sm+0x1e8,8)
    return {"manager_holder":mh,"manager":manager,"context":ctx,"save_holder":sh,"save_manager":sm,
            "status":status,"flag":u(ctx+0x562,1),"id32":u(status+0x100,4)}

class Capture:
    def __init__(self,game,base,elf,log,mode,label):
        if game not in ELF_SHA or mode not in MODES or base<=0 or base%4096:raise ValueError("invalid edition/base/mode")
        if gdb.parameter("non-stop"):raise ValueError("all-stop GDB required")
        if gdb.selected_thread() is None or not gdb.selected_thread().is_stopped():raise ValueError("attach to stopped target first")
        if mode!="sampled" and not gdb.parameter("can-use-hw-watchpoints"):raise ValueError("hardware watchpoints disabled")
        self.game=game;self.base=base;self.mode=mode;self.points=manifest(game)
        self.inferior=gdb.selected_inferior().num
        digest=hashlib.sha256(Path(elf).read_bytes()).hexdigest()
        if digest!=ELF_SHA[game]:raise ValueError("ELF hash mismatch")
        for name,(rva,code) in self.points.items():
            if raw(base+rva,4).hex()!=code:raise ValueError("target instruction mismatch "+name)
        self.log=Path(log).open("x",encoding="utf-8")
        self.seq=0;self.index=0;self.pending=None;self.watch={};self.baseline=None
        self.last_stop=None;self.running=False;self.failed=False;self.blocked=False
        self.emit_raw({"event":"session","schema":"gsae-joint-v25","source":"gdb_observation",
             "game":game,"base":base,"mode":mode,"label":label,"elf_sha256":digest,
             "breakpoint_type":"hardware","all_stop":True,"probes":manifest_json(game),
             "fresh_profile":"operator_assertion_only"})
        gdb.events.stop.connect(self.on_stop)
    def emit_raw(self,row):
        row["host_time_ns"]=time.time_ns()
        self.log.write(json.dumps(row,separators=(",",":"))+"\n");self.log.flush()
    def emit(self,event,**kw):
        self.seq+=1;self.emit_raw({"event":event,"seq":self.seq,**kw})
    def fail(self,msg):
        self.failed=True;self.emit("error",message=str(msg))
        gdb.write("[GSAE25] "+str(msg)+"\n")
    def on_stop(self,event):
        if self.running:self.last_stop=event
        else:self.fail("unmanaged debugger stop: use gsae25-next/run only")
    def health(self):
        if gdb.selected_inferior().num!=self.inferior or gdb.parameter("non-stop"):raise ValueError("target or all-stop setting changed")
        for bp,addr,width,old in self.watch.values():
            if not bp.is_valid() or not bp.enabled or bp.type!=gdb.BP_HARDWARE_WATCHPOINT:
                raise ValueError("watchpoint removed, disabled or not hardware")
    def arm(self):
        if self.mode=="sampled":return
        for name,(addr,width) in watches(self.mode,self.baseline).items():
            expr="*(unsigned "+("char" if width==1 else "long long")+"*)0x%x"%addr
            old=u(addr,width)
            bp=gdb.Breakpoint(expr,type=gdb.BP_WATCHPOINT,wp_class=gdb.WP_WRITE,internal=False)
            # Fail closed. GDB may choose a software watchpoint on some stubs.
            if bp.type!=gdb.BP_HARDWARE_WATCHPOINT:
                bp.delete();raise ValueError("target did not provide hardware watchpoint for "+name)
            bp.silent=True
            self.watch[name]=(bp,addr,width,old)
        self.health()
        self.emit("watch_armed",watches=watch_json(self.mode,self.baseline),hardware=True)
    def disarm(self):
        if self.mode=="sampled":return
        self.health()
        self.emit("watch_disarmed",watches=watch_json(self.mode,self.baseline),hardware=True)
        for bp,addr,width,old in self.watch.values():bp.delete()
        self.watch={}
    def collect(self,name):
        rva,code=self.points[name];pc=reg("pc")
        if pc!=self.base+rva or raw(pc,4).hex()!=code:raise ValueError("PC or code mismatch "+name)
        t=gdb.selected_thread()
        if t is None:raise ValueError("no thread")
        s=snapshot(self.base);row={"pc":pc,"bytes":code,"thread":str(t.ptid),"snapshot":s,"lr":reg("x30")}
        if name=="load_store":
            row.update(upper=reg("x19"),state=u(reg("x19")+0x68,4),load_result=reg("x0")&0xffffffff)
        elif name.endswith("_generator"):row["context"]=reg("x0")
        elif name.endswith("_rng_before"):row.update(buffer=reg("x0"),length=reg("x1"))
        elif name.endswith("_rng_after"):
            addr=reg("sp")+8;row.update(buffer=addr,rng=u(addr,4))
        elif name.endswith("_setter_before"):
            row.update(status=reg("x0"),old=u(reg("x0")+0x100,4),value=reg("x1")&0xffffffff)
        elif name.endswith("_setter_after"):row["status"]=reg("x0")
        elif name=="flag_decision":
            upper=reg("x19");row.update(upper=upper,state=u(upper+0x68,4),load_result=u(upper+0x94,4),flag_result=reg("x23")&1)
        elif name=="request":
            upper=reg("x19");addr=reg("x1")
            row.update(upper=upper,state=u(upper+0x68,4),load_result=u(upper+0x94,4),request_address=addr,request=u(addr,4))
        elif name=="selector_before":row.update(second=reg("x20"),request_address=reg("x19"),request=reg("x8")&0xffffffff)
        elif name=="selector_after":row.update(second=reg("x20"),request=u(reg("x20")+0x90,4))
        elif name=="context_gate":
            second=reg("x19")
            row.update(second=second,state=u(second+0x68,4),manager=reg("x20"),context=reg("x21")-0x48,flag_read=reg("x22")&255,request=u(second+0x90,4))
        elif name=="handler":
            second=reg("x0")
            row.update(second=second,state=u(second+0x68,4),manager=reg("x1"),request=u(second+0x90,4))
        elif name=="context_set_after":row.update(second=reg("x19"),context=reg("x20")-0x48)
        self.emit(name,**row)
        self.index+=1
        if name=="first_setter_after":
            self.baseline=s;self.arm()
        if name=="context_gate":self.disarm()
        if (name=="load_store" and (row["load_result"]!=4 or row["state"]!=0)) or (name=="context_gate" and row["flag_read"]!=0) or (name=="handler" and row["request"]!=0):
            self.blocked=True
            gdb.write("[GSAE25] predicted normal path differs; close trace for mismatch report.\n")
        gdb.write("[GSAE25] %d/%d %s; ID32=%08x, flag=%d\n"%(self.index,len(STAGES),name,s["id32"],s["flag"]))
        return name
    def advance(self):
        if self.failed or self.blocked or self.index==len(STAGES):
            gdb.write("[GSAE25] trace ended or blocked; use gsae25-end.\n");return None
        try:
            self.health()
            name=STAGES[self.index];rva,code=self.points[name]
            if self.pending is None:
                self.pending=gdb.Breakpoint("*0x%x"%(self.base+rva),type=gdb.BP_HARDWARE_BREAKPOINT,internal=False)
                self.pending.silent=True
            if not self.pending.is_valid() or not self.pending.enabled or self.pending.type!=gdb.BP_HARDWARE_BREAKPOINT:
                raise ValueError("checkpoint breakpoint not hardware/active")
            self.last_stop=None;self.running=True
            try:gdb.execute("continue",from_tty=False)
            finally:self.running=False
            e=self.last_stop
            if e is None:raise ValueError("no target stop event; target exited or insertion failed")
            self.health()
            hits={bp.number for bp in getattr(e,"breakpoints",[])}
            changed=False
            for key,(bp,addr,width,old) in list(self.watch.items()):
                new=u(addr,width)
                if bp.number in hits:
                    if new==old:raise ValueError("watch stop with no observable value change")
                    self.emit("watch_change",name=key,address=addr,width=width,old=old,new=new,pc=reg("pc"))
                    self.watch[key]=(bp,addr,width,new);changed=True
                elif new!=old:
                    raise ValueError("watched value changed without reported hardware watch stop")
            if self.pending.number in hits:
                self.pending.delete();self.pending=None
                stage=self.collect(name)
                return None if changed else stage
            if changed:return None
            # A user interrupt may be used to record a manual UI mark.
            sig=getattr(e,"stop_signal",None)
            self.emit("interruption",signal=sig,pc=reg("pc"))
            if sig not in (None,"SIGINT","SIGTRAP"):
                self.fail("unexpected target signal "+str(sig))
            return None
        except KeyboardInterrupt:
            self.emit("interruption",signal="SIGINT",pc=reg("pc"));return None
        except Exception as e:self.fail(e);return None
    def close(self):
        gdb.events.stop.disconnect(self.on_stop)
        if self.pending is not None and self.pending.is_valid():self.pending.delete()
        for bp,addr,width,old in self.watch.values():
            if bp.is_valid():bp.delete()
        self.emit("end",failed=self.failed,completed=self.index==len(STAGES),blocked=self.blocked)
        self.log.close()

class Start(gdb.Command):
    def __init__(self):super().__init__("gsae25-start",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        global SESSION
        a=gdb.string_to_argv(arg)
        if SESSION is not None or len(a)!=6:raise gdb.GdbError("gsae25-start sword|shield BASE ELF LOG sampled|flag|identity LABEL (no active session)")
        try:SESSION=Capture(a[0],int(a[1],0),a[2],a[3],a[4],a[5])
        except Exception as e:raise gdb.GdbError(str(e))
        gdb.write("[GSAE25] validated code; use gsae25-next or gsae25-run. Do not use raw continue.\n")

class Next(gdb.Command):
    def __init__(self):super().__init__("gsae25-next",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        if SESSION is None:raise gdb.GdbError("no active session")
        SESSION.advance()

class Run(gdb.Command):
    def __init__(self):super().__init__("gsae25-run",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        if SESSION is None:raise gdb.GdbError("no active session")
        while not SESSION.failed and not SESSION.blocked and SESSION.index<len(STAGES):
            stage=SESSION.advance()
            if stage is None or stage in ("first_setter_after","context_gate","second_setter_after","context_set_after"):break

class Mark(gdb.Command):
    def __init__(self):super().__init__("gsae25-mark",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        if SESSION is None or arg.strip() not in ("language_visible","role_confirmed","first_save_visible"):raise gdb.GdbError("no session or unknown marker")
        SESSION.emit("mark",label=arg.strip(),manual=True,snapshot=snapshot(SESSION.base))

class End(gdb.Command):
    def __init__(self):super().__init__("gsae25-end",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        global SESSION
        if SESSION is None:raise gdb.GdbError("no active session")
        SESSION.close();SESSION=None
Start();Next();Run();Mark();End()
