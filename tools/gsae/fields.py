#!/usr/bin/env python3
"""V0.5: field-sensitive reaching definitions and heap/constructor candidates."""
from collections import defaultdict, deque
import re
from objects import Origins, UNKNOWN, ENTRY, OVERFLOW, CAP, cap, op_id, size_of, alias

# Explicit allocator names, not arbitrary substring matches such as "new_game".
ALLOC_NAMES={"malloc","calloc","aligned_alloc","operator new","operator new[]",
             "_Znwm","_Znam","_Znwj","_Znaj"}
def allocator_kind(name):
    name=name.strip()
    if name in ALLOC_NAMES: return name
    if re.fullmatch(r"operator new(?:\[\])?\((?:unsigned long|unsigned int|size_t)\)",name):
        return name
    return None

def direct_target(call):
    if (call.get("kind")=="CALL" and call.get("evidence")=="NATIVE_DIRECT_REFERENCE"
        and len(call.get("targets",[]))==1 and not call.get("ambiguous_pcode_pc")):
        return call["targets"][0]
    return None

class FieldOrigins(Origins):
    def __init__(self,ops,meta,calls=None,returns=None,allocators=None,loads=None):
        super().__init__(ops,meta,calls,returns)
        self.allocators=allocators or {}
        self.loads=loads or {}
    def get(self,var,active=frozenset(),budget=48):
        if not var or var in active or budget<=0: return {UNKNOWN}
        op=self.defs.get(var)
        if op and op["mnemonic"]=="LOAD":
            return self.loads.get(var,{UNKNOWN})
        if op and op["mnemonic"]=="CALL":
            target=direct_target(self.calls.get((op["entry"],op["pc"]),{}))
            if target in self.allocators:
                # Site abstraction can represent multiple instances (loops).
                # Keep unknown for null/failure and unverified named allocators.
                return {("heap_site",op_id(op),0),UNKNOWN}
        return super().get(var,active,budget)

def covers(store,ssize,load,lsize):
    # Must-equal under the symbolic model, not a concrete runtime proof.
    # Heap sites can represent many objects. Stack varnodes from the current
    # exporter do not establish address semantics; do not strongly update them.
    return (store[0] in ("formal","constant") and store[:2]==load[:2]
            and ssize>0 and lsize>0 and store[2]<=load[2]
            and store[2]+ssize>=load[2]+lsize)

def field_memory(ops,edges,origin,meta,max_cells=256,max_steps=20000):
    """Field-partitioned memory versions. Entry/call/overflow never disappear
    except on a singleton covering store within the symbolic model.
    """
    blocks=defaultdict(list); pred=defaultdict(set); succ=defaultdict(set)
    for r in ops: blocks[r["block_index"]].append(r)
    for e in edges:
        a,b=e["from_block"],e["to_block"]
        blocks.setdefault(a,[]); blocks.setdefault(b,[])
        pred[b].add(a); succ[a].add(b)
    for rows in blocks.values(): rows.sort(key=lambda r:int(r["op_index"]))
    defs={}; reads={}; cells=set()
    for r in ops:
        a=r["inputs"].split(","); k=op_id(r)
        if r["mnemonic"]=="STORE" and len(a)==3:
            defs[k]={"kind":"STORE","pc":r["pc"],"locations":sorted(origin.get(a[1])),
                     "size":size_of(meta,a[2]),"value":a[2]}
        elif r["mnemonic"] in ("CALL","CALLIND","CALLOTHER"):
            defs[k]={"kind":"CLOBBER","pc":r["pc"],"locations":[UNKNOWN],"size":0,"value":None}
        elif r["mnemonic"]=="LOAD" and len(a)==2:
            loc=origin.get(a[1]); n=size_of(meta,r["output_var"])
            reads[k]=(loc,n,r["output_var"],r["pc"])
            cells.update((x,n) for x in loc)
    if len(cells)>max_cells:
        return {"definitions":defs,"uses":[],"phis":[],"strong_updates":0,
                "truncated":True,"reason":"field_cell_budget"},{}
    cells=sorted(cells)
    def bounded(s):
        return frozenset({OVERFLOW}) if OVERFLOW in s or len(s)>CAP else frozenset(s)
    init={c:frozenset({ENTRY}) for c in cells}
    def update(state,k):
        d=defs[k]; locations=d["locations"]; n=d["size"]
        strong=0
        for c in cells:
            loc,size=c
            if not any(alias(x,n,loc,size) for x in locations): continue
            if d["kind"]=="STORE" and len(locations)==1 and covers(locations[0],n,loc,size):
                state[c]=frozenset({k}); strong+=1
            else:
                state[c]=bounded(set(state[c])|{k})
        return strong
    # Initialize to bottom; entry memory on CFG roots only. If CFG has no
    # identifiable entry, use unknown at all blocks to avoid false proof.
    roots={b for b in blocks if not pred[b]}
    if not roots: roots=set(blocks)
    # Also seed disconnected cyclic components.
    reachable=set(roots); queue=deque(roots)
    while queue:
        for child in succ[queue.popleft()]:
            if child not in reachable: reachable.add(child); queue.append(child)
    roots|=set(blocks)-reachable
    incoming={b:{c:frozenset() for c in cells} for b in blocks}
    outgoing={b:{c:frozenset() for c in cells} for b in blocks}
    todo=deque(blocks); queued=set(blocks); steps=0
    while todo and steps<max_steps:
        b=todo.popleft(); queued.remove(b); steps+=1
        state={}
        for c in cells:
            s={ENTRY} if b in roots else set()
            for p in pred[b]: s.update(outgoing[p][c])
            state[c]=bounded(s)
        incoming[b]=dict(state)
        for r in blocks[b]:
            k=op_id(r)
            if k in defs: update(state,k)
        if state!=outgoing[b]:
            outgoing[b]=state
            for child in succ[b]:
                if child not in queued: todo.append(child); queued.add(child)
    incomplete=bool(todo)
    uses=[]; phis=[]; load_values={}; strong=0
    for b,rows in blocks.items():
        state=dict(incoming[b])
        if len(pred[b])>1:
            for c in cells:
                incoming_versions={p:sorted(outgoing[p][c]) for p in sorted(pred[b])}
                if len({tuple(x) for x in incoming_versions.values()})>1:
                    phis.append({"id":f"{b}:{c}","block":b,"cell":c,"inputs":incoming_versions})
        for r in rows:
            k=op_id(r)
            if k in reads:
                loc,n,var,pc=reads[k]; sources=set()
                for x in loc: sources.update(state[(x,n)])
                if incomplete or not sources: sources.add(OVERFLOW)
                vals=set()
                for d in sources:
                    rec=defs.get(d)
                    # Only exact width/address can propagate an entire pointer.
                    if (rec and rec["kind"]=="STORE" and len(loc)==1 and
                        rec["locations"]==list(loc) and rec["size"]==n and n==8):
                        vals.update(origin.get(rec["value"]))
                    else: vals.add(UNKNOWN)
                load_values[var]=cap(vals)
                uses.append({"id":k,"pc":pc,"locations":sorted(loc),"size":n,
                             "result":var,"definitions":sorted(sources),
                             "pointer_candidates":sorted(load_values[var])})
            if k in defs: strong+=update(state,k)
    truncated=incomplete or any(OVERFLOW in x for s in outgoing.values() for x in s.values())
    return {"definitions":defs,"uses":uses,"phis":phis,"strong_updates":strong,
            "truncated":truncated,"cells":len(cells),"steps":steps},load_values

def analyze_fields(ops,edges,meta,calls,returns,allocators):
    # Two passes only: first establish loaded pointer candidates, second use
    # them for member addressing. Preserve unknown in refined addresses since
    # this is not a converged interdependent pointer/memory fixed point.
    first=FieldOrigins(ops,meta,calls,returns,allocators)
    _,loaded=field_memory(ops,edges,first,meta)
    refined={v:cap(set(x)|{UNKNOWN}) for v,x in loaded.items()}
    second=FieldOrigins(ops,meta,calls,returns,allocators,refined)
    memory,_=field_memory(ops,edges,second,meta)
    return second,memory

def allocations(ops,meta,calls,allocators,origin):
    for r in ops:
        if r["mnemonic"]!="CALL": continue
        target=direct_target(calls.get((r["entry"],r["pc"]),{}))
        if target not in allocators: continue
        args=r["inputs"].split(",")[1:]
        yield {"entry":r["entry"],"pc":r["pc"],"site":op_id(r),"allocator":target,
               "allocator_name":allocators[target],"result":r["output_var"],
               "argument_origins":[sorted(origin.get(a)) for a in args],
               "evidence":"CANDIDATE_NAMED_ALLOCATOR_DIRECT_CALL"}

def constructor_candidates(tables,memory):
    for table in tables:
        for kind,base,off in table["object_locations"]:
            if kind!="formal" or base!="0": continue
            fields=sorted({x[2] for d in memory["definitions"].values() if d["kind"]=="STORE"
                           for x in d["locations"] if x[:2]==("formal","0")})
            yield {"entry":table["entry"],"pc":table["pc"],"this_slot":0,
                   "vptr_offset":off,"vtable":table["table_address"],"field_offsets":fields,
                   "evidence":"CANDIDATE_VPTR_INITIALIZER_OR_DESTRUCTOR",
                   "limitations":"constructor versus destructor unresolved"}

def construction_calls(ops,calls,origin,constructors):
    for r in ops:
        if r["mnemonic"]!="CALL": continue
        target=direct_target(calls.get((r["entry"],r["pc"]),{}))
        args=r["inputs"].split(",")[1:]
        if target not in constructors or not args: continue
        for kind,base,offset in origin.get(args[0]):
            if kind=="heap_site":
                yield {"entry":r["entry"],"pc":r["pc"],"callee":target,"allocation_site":base,
                       "object_offset":offset,"evidence":"CANDIDATE_ALLOCATION_TO_VPTR_INITIALIZER"}
