"""GDB Python capture: observe only, use hardware breakpoints, never patch guest."""
import gdb
import hashlib
import json
import time
from pathlib import Path
from runtime_id_trace import ELF_SHA, MARKS, probes, phase

SESSION=None

def reg(name):
    return int(gdb.parse_and_eval("$"+name))&((1<<64)-1)
def mem(addr,n):
    if not addr:raise ValueError("null memory address")
    return bytes(gdb.selected_inferior().read_memory(addr,n))
def u(addr,n):
    return int.from_bytes(mem(addr,n),"little")
def snapshot(base):
    # Actual generator: GOT slot -> holder -> save manager -> Status.
    holder=u(base+0x2610798,8)
    manager=u(holder,8)
    status=u(manager+0x1e8,8)
    return {"status":status,"id32":u(status+0x100,4)}

class Session:
    def __init__(self,game,base,elf,log,profile,label):
        self.game=game;self.base=base;self.profile=profile;self.seq=0;self.bps=[];self.failed=False
        if base<=0 or base%4096:raise ValueError("main base must be nonzero page aligned")
        self.points=probes(game,profile)
        digest=hashlib.sha256(Path(elf).read_bytes()).hexdigest()
        if digest!=ELF_SHA[game]:raise ValueError("ELF SHA mismatch")
        for name,(rva,h) in self.points.items():
            if mem(base+rva,4).hex()!=h:raise ValueError("guest instruction mismatch at "+name)
        self.log=Path(log).open("x",encoding="utf-8")
        self.emit_raw({"event":"session","schema":"gsae-id-v18","source":"gdb_observation","game":game,"base":base,
             "profile":profile,"elf_sha256":digest,"label":label,"breakpoint_type":"hardware",
             "probes":{k:{"rva":v[0],"bytes":v[1]} for k,v in self.points.items()}})
        try:
            for name,(rva,h) in self.points.items():
                self.bps.append(Probe(self,name,base+rva,h))
        except Exception as e:
            self.fail(str(e));self.close();raise
    def emit_raw(self,row):
        row["host_time_ns"]=time.time_ns()
        self.log.write(json.dumps(row,separators=(",",":"))+"\n");self.log.flush()
    def emit(self,row):
        self.seq+=1;row["seq"]=self.seq;self.emit_raw(row)
    def fail(self,msg):
        self.failed=True;self.emit({"event":"error","message":str(msg)})
    def close(self):
        for bp in self.bps:
            if bp.is_valid():bp.delete()
        self.emit({"event":"end","failed":self.failed});self.log.close()
    def mark(self,label):
        row={"event":"mark","label":label,"manual":True}
        try:row.update(snapshot(self.base))
        except Exception as e:row["snapshot_error"]=str(e)
        self.emit(row)

class Probe(gdb.Breakpoint):
    def __init__(self,session,name,pc,raw):
        self.session=session;self.label=name;self.addr=pc;self.raw=raw
        super().__init__("*0x%x"%pc,type=gdb.BP_HARDWARE_BREAKPOINT,internal=False)
        self.silent=True
    def stop(self):
        s=self.session;n=self.label
        try:
            pc=reg("pc")
            if pc!=self.addr or mem(pc,4).hex()!=self.raw:raise ValueError("probe PC/code mismatch")
            thread=gdb.selected_thread()
            if thread is None:raise ValueError("missing selected thread")
            row={"event":n,"pc":pc,"bytes":self.raw,"thread":str(thread.ptid),"lr":reg("x30")}
            if n=="generator":
                row.update(context=reg("x0"),phase=phase(row["lr"],s.base))
            elif n=="rng_before":
                row.update(buffer=reg("x0"),length=reg("x1"))
            elif n=="rng_after":
                row["rng"]=u(reg("sp")+8,4)
            elif n in ("setter_before","setter_after","reset","load","serialize"):
                status=reg("x0");value=u(status+0x100,4)
                row.update(status=status,id32=value)
                if n=="setter_before":row.update(old=value,value=reg("x1")&0xffffffff)
            elif n=="request":
                row.update(request=u(reg("x1"),4),load_result=u(reg("x19")+0x94,4),upper_object=reg("x19"))
            elif n=="selector":
                row.update(object=reg("x20"),request=reg("x8")&0xffffffff)
            elif n=="context_read":
                row.update(context=reg("x21")-0x48,flag=u(reg("x21")+0x51a,1))
            elif n=="context_set":
                row.update(context=reg("x20")-0x48,old=u(reg("x20")+0x51a,1),value=reg("x8")&255)
            elif n=="secondary_dispatch":
                row.update(object=reg("x0"),manager=reg("x1"),target=reg("x8"))
            elif n=="secondary_handler":
                row.update(object=reg("x0"),manager=reg("x1"),selector=u(reg("x0")+0x90,4))
            elif n=="flag_query_return":
                row["flag_result"]=reg("x0")&1
            elif n=="upper_state":
                row.update(object=reg("x0"),state=u(reg("x0")+0x68,4))
                if row["state"] not in (0,16,17):return False
            elif n=="commit_after":row["result"]=reg("x0")&0xffffffff
            elif n in ("file_write","commit_before"):
                row["arguments"]=[reg("x"+str(i)) for i in range(5)]
            elif n in ("scene_init","language_register","confirm_register"):
                try:row.update(snapshot(s.base))
                except Exception as e:row["snapshot_error"]=str(e)
            s.emit(row)
            # Stop at the second generator entry so the human can inspect
            # timing and record the last visible scene before proceeding.
            # Do not auto-stop on ordinary probes.
            return n=="generator" and row["phase"]=="second"
        except Exception as e:
            s.fail(n+": "+str(e));gdb.write("[GSAE] capture failed; stopped.\n");return True

class Start(gdb.Command):
    def __init__(self):super().__init__("gsae-id-start",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        global SESSION
        a=gdb.string_to_argv(arg)
        if len(a)!=6:raise gdb.GdbError("gsae-id-start sword|shield BASE ELF LOG core|full LABEL")
        if SESSION is not None:raise gdb.GdbError("close existing capture first")
        try:SESSION=Session(a[0],int(a[1],0),a[2],a[3],a[4],a[5])
        except Exception as e:raise gdb.GdbError(str(e))
        gdb.write("[GSAE] verified and requested hardware probes. Continue only if GDB accepts insertion.\n")

class Mark(gdb.Command):
    def __init__(self):super().__init__("gsae-id-mark",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        if SESSION is None or arg.strip() not in MARKS:raise gdb.GdbError("no session or unknown marker")
        SESSION.mark(arg.strip())

class End(gdb.Command):
    def __init__(self):super().__init__("gsae-id-end",gdb.COMMAND_USER)
    def invoke(self,arg,from_tty):
        global SESSION
        if SESSION is None:raise gdb.GdbError("no session")
        SESSION.close();SESSION=None
Start();Mark();End()
