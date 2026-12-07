#!/usr/bin/env python3
"""GSAE 0.4 bounded symbolic origins, memory def/use and vtable candidates."""
from collections import defaultdict, deque
from dataclasses import dataclass
import struct
from pathlib import Path

CAP=64
UNKNOWN=("unknown","",0)
ENTRY="ENTRY_MEMORY_UNKNOWN"
OVERFLOW="TRUNCATED_MEMORY_DEFS"

def cap(values):
    values=set(values)
    return values if len(values)<=CAP else {UNKNOWN}

def op_id(r):
    return f'{r["entry"]}:{r["block_index"]}:{r["op_index"]}:{r["pc"]}:{r.get("seq_time","")}'

def size_of(meta,var):
    try: return int(meta.get(var,{}).get("size",0))
    except (ValueError,TypeError): return 0

def signed_offset(n,width):
    if not width: return n
    bits=width*8
    n=n%(1<<bits)
    return n-(1<<bits) if n&(1<<(bits-1)) else n

class Origins:
    """Symbolic values, not proof of concrete pointers. Context is one function."""
    def __init__(self,ops,meta,calls=None,returns=None):
        self.defs={r["output_var"]:r for r in ops if r["output_var"]}
        self.meta=meta
        self.calls=calls or {}
        self.returns=returns or {}
        self.memo={}
    def get(self,var,active=frozenset(),budget=48):
        if not active: self.visits=0
        self.visits+=1
        if self.visits>256 or not var or budget<=0 or var in active: return {UNKNOWN}
        if var in self.memo: return self.memo[var]
        m=self.meta.get(var,{})
        op=self.defs.get(var)
        if m.get("is_constant")=="true":
            try: return {("constant","",int(m["offset_hex"],16))}
            except (ValueError,KeyError): return {UNKNOWN}
        if m.get("is_input")=="true" and m.get("formal_slot","")!="":
            return {("formal",m["formal_slot"],0)}
        if not op:
            if m.get("space","").lower()=="stack":
                try: return {("stack","",signed_offset(int(m["offset_hex"],16),8))}
                except (ValueError,KeyError): pass
            return {UNKNOWN}
        args=op["inputs"].split(","); kind=op["mnemonic"]
        def get(a): return self.get(a,active|{var},budget-1)
        result={UNKNOWN}
        if kind in ("COPY","CAST") and len(args)==1 and size_of(self.meta,args[0])==size_of(self.meta,var):
            result=get(args[0])
        elif kind=="MULTIEQUAL":
            result=cap(v for a in args for v in get(a))
        elif kind in ("INT_ADD","INT_SUB","PTRSUB","PTRADD") and len(args)==(3 if kind=="PTRADD" else 2):
            left,right=get(args[0]),get(args[1]); result=set()
            scales=get(args[2]) if kind=="PTRADD" else {("constant","",1)}
            for a,b,c in ((a,b,c) for a in left for b in right for c in scales):
                if b[0]!="constant" or c[0]!="constant" or a[0]=="unknown":
                    result.add(UNKNOWN); continue
                delta=signed_offset(b[2],size_of(self.meta,args[1]))*c[2]
                if kind=="INT_SUB": delta=-delta
                result.add((a[0],a[1],a[2]+delta))
                if len(result)>CAP: result={UNKNOWN}; break
            result=cap(result)
        elif kind in ("CALL","CALLIND"):
            # Substitute callee return expressions only for available summaries.
            # Unknown targets remain unknown; a return site is not an allocation.
            call=self.calls.get((op["entry"],op["pc"]),{})
            targets=call.get("targets",[])
            result={("call_return",op_id(op),0)}
            if targets:
                for target in targets:
                    for k,base,off in self.returns.get(target,[UNKNOWN]):
                        if k=="formal":
                            slot=int(base)+1
                            if slot>=len(args): result.add(UNKNOWN); continue
                            for a in get(args[slot]):
                                result.add((a[0],a[1],a[2]+off) if a[0]!="unknown" else UNKNOWN)
                        elif k=="constant": result.add((k,base,off))
                        else: result.add(UNKNOWN)
            result=cap(result)
        # LOAD returns an unresolved value until memory definitions are inspected.
        # Avoid caching cyclic/path-budget dependent unknown results.
        if UNKNOWN not in result: self.memo[var]=result
        return result

def alias(a,asz,b,bsz):
    """Conservative may-alias: distinct formal and call roots may overlap."""
    if a[0]=="unknown" or b[0]=="unknown" or not asz or not bsz: return True
    if a[:2]==b[:2]:
        return a[2]<b[2]+bsz and b[2]<a[2]+asz
    if a[0]==b[0]=="constant":
        return a[2]<b[2]+bsz and b[2]<a[2]+asz
    return True

def memory_defs(ops,edges,origins,meta,max_steps=200000):
    """Bounded may-reaching memory definitions, with explicit unknown clobbers.
    No strong kills: deliberately overapproximates stores and calls, including
    loop backedges. Not a precise MemorySSA construction or alias proof.
    """
    blocks=defaultdict(list)
    for op in ops: blocks[op["block_index"]].append(op)
    pred=defaultdict(set); succ=defaultdict(set)
    for edge in edges:
        a,b=edge["from_block"],edge["to_block"]
        blocks.setdefault(a,[]); blocks.setdefault(b,[])
        pred[b].add(a); succ[a].add(b)
    for rows in blocks.values(): rows.sort(key=lambda r:int(r["op_index"]))
    defs={}
    for op in ops:
        args=op["inputs"].split(",")
        if op["mnemonic"]=="STORE" and len(args)==3:
            defs[op_id(op)]={"kind":"STORE","pc":op["pc"],"location":origins.get(args[1]),
                             "size":size_of(meta,args[2]),"value":args[2]}
        elif op["mnemonic"] in ("CALL","CALLIND","CALLOTHER"):
            defs[op_id(op)]={"kind":"CALL_CLOBBER","pc":op["pc"],"location":{UNKNOWN},"size":0,"value":None}
    outgoing={b:set() for b in blocks}; incoming={b:set() for b in blocks}
    # Include unknown entry memory in every block, conservative even for
    # disconnected or exceptional control flow.
    todo=deque(blocks); queued=set(blocks); steps=0
    def bound(s):
        if OVERFLOW in s or len(s)>CAP: return {ENTRY,OVERFLOW}
        return s
    while todo and steps<max_steps:
        b=todo.popleft(); queued.remove(b); steps+=1
        x={ENTRY}
        for p in pred[b]: x.update(outgoing[p])
        x=bound(x); incoming[b]=x
        y=bound(x|{op_id(r) for r in blocks[b] if op_id(r) in defs})
        if y!=outgoing[b]:
            outgoing[b]=y
            for c in succ[b]:
                if c not in queued: todo.append(c); queued.add(c)
    truncated=bool(todo)
    uses=[]
    for b,rows in blocks.items():
        state=set(incoming[b])
        if len(pred[b])>1:
            uses.append({"kind":"MEMORY_PHI_CANDIDATE","block":b,
                         "predecessors":sorted(pred[b]),"incoming":sorted(state)})
        for op in rows:
            args=op["inputs"].split(","); key=op_id(op)
            if op["mnemonic"]=="LOAD" and len(args)==2:
                loc=origins.get(args[1]); size=size_of(meta,op["output_var"])
                matches=[]
                for d in sorted(state):
                    if d not in defs or any(alias(a,size,c,defs[d]["size"])
                                            for a in loc for c in defs[d]["location"]):
                        matches.append(d)
                if truncated and OVERFLOW not in matches: matches.append(OVERFLOW)
                uses.append({"kind":"LOAD_USE","id":key,"pc":op["pc"],"location":sorted(loc),
                             "size":size,"result":op["output_var"],"may_defs":matches,
                             "evidence":"CANDIDATE_MAY_REACHING_DEFS"})
            if key in defs: state=bound(state|{key})
    return {"definitions":{k:dict(v,location=sorted(v["location"])) for k,v in defs.items()},
            "uses":uses,"truncated":truncated or any(OVERFLOW in x for x in outgoing.values())}

class ElfPointers:
    """File-backed read-only PT_LOAD pointer runs; no relocation application."""
    def __init__(self,path,known,base=0x100000):
        self.data=Path(path).read_bytes(); self.known={int(x,16) for x in known}; self.base=base
        d=self.data
        if d[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",d,18)[0]!=183:
            raise ValueError("expected little-endian ELF64 AArch64")
        phoff=struct.unpack_from("<Q",d,32)[0]
        entsize,num=struct.unpack_from("<HH",d,54)
        if entsize<56 or phoff+entsize*num>len(d): raise ValueError("bad ELF program header")
        self.segs=[]
        for i in range(num):
            t,flags,off,va,pa,fs,ms,al=struct.unpack_from("<IIQQQQQQ",d,phoff+i*entsize)
            if t==1 and fs and off+fs<=len(d) and flags&4 and not flags&2 and not flags&1:
                self.segs.append((va,off,fs))
        self.cache={}
    def read(self,gva):
        v=gva-self.base
        offsets={off+v-va for va,off,fs in self.segs if va<=v and v+8<=va+fs}
        if len(offsets)!=1: return None
        return struct.unpack_from("<Q",self.data,next(iter(offsets)))[0]
    def target(self,v):
        if v is None: return None
        matches={x for x in (v,v+self.base) if x in self.known}
        return next(iter(matches)) if len(matches)==1 else None
    def table(self,gva):
        if gva in self.cache: return self.cache[gva]
        slots=[]
        for i in range(32):
            target=self.target(self.read(gva+8*i))
            if target is None: break
            slots.append({"offset":8*i,"target":f"{target:08x}"})
        result=slots if len(slots)>=2 else []
        self.cache[gva]=result
        return result

def vtable_stores(ops,origins,elf):
    for op in ops:
        if op["mnemonic"]!="STORE": continue
        args=op["inputs"].split(",")
        if len(args)!=3: continue
        loc=origins.get(args[1])
        for k,b,v in origins.get(args[2]):
            if k!="constant": continue
            slots=elf.table(v)
            if slots:
                yield {"entry":op["entry"],"pc":op["pc"],"object_locations":sorted(loc),
                       "table_address":f"{v:08x}","slots":slots,"store_id":op_id(op),
                       "evidence":"CANDIDATE_RAW_READONLY_POINTER_RUN_STORE",
                       "limits":"no relocations, object type or constructor proof"}

def virtual_loads(ops,origins,memory,tables):
    """Recognize LOAD(LOAD(obj)+constant) indirect calls using candidate stores.
    Only exact symbolic field equality is linked; no claim of actual reaching
    vptr across functions or of unique runtime target.
    """
    by_result={u["result"]:u for u in memory["uses"] if u["kind"]=="LOAD_USE"}
    defs=origins.defs
    for op in ops:
        if op["mnemonic"]!="CALLIND": continue
        args=op["inputs"].split(",")
        second=defs.get(args[0])
        if not second or second["mnemonic"]!="LOAD": continue
        addr=second["inputs"].split(",")[-1]
        add=defs.get(addr)
        if not add or add["mnemonic"] not in ("INT_ADD","PTRSUB"): continue
        a=add["inputs"].split(",")
        if len(a)!=2: continue
        first=by_result.get(a[0])
        if not first: continue
        for _,_,slot in (x for x in origins.get(a[1]) if x[0]=="constant"):
            for table in tables:
                if table["store_id"] not in first["may_defs"]: continue
                if not set(map(tuple,first["location"]))&set(map(tuple,table["object_locations"])): continue
                for s in table["slots"]:
                    if s["offset"]==slot:
                        yield {"entry":op["entry"],"pc":op["pc"],"slot":slot,"target":s["target"],
                               "table_address":table["table_address"],"store_pc":table["pc"],
                               "evidence":"CANDIDATE_LOCAL_VPTR_LOAD_CHAIN"}
