"""Bounded interprocedural effects, allocator wrappers, lifetime evidence."""
from collections import defaultdict
from objects import Origins, UNKNOWN, cap, op_id, size_of
from fields import direct_target, FieldOrigins, allocator_kind

FREE_NAMES={"free","operator delete","operator delete[]","_ZdlPv","_ZdaPv","_ZdlPvm","_ZdaPvm"}
LIMIT=128

def local_summary(entry,ops,meta,calls,allocators):
    origin=FieldOrigins(ops,meta,calls,allocators=allocators)
    return_origin=Origins(ops,meta)
    effects=set(); sites=[]; returns=[]; unknown=False
    for r in ops:
        args=r["inputs"].split(","); kind=r["mnemonic"]
        if kind in ("LOAD","STORE") and len(args)==(2 if kind=="LOAD" else 3):
            n=size_of(meta,r["output_var"] if kind=="LOAD" else args[2])
            for k,b,o in origin.get(args[1]):
                if k in ("formal","constant") and n:
                    effects.add((kind,k,b,o,n))
                else: unknown=True
        elif kind in ("CALL","CALLIND","CALLOTHER"):
            c=calls.get((entry,r["pc"]),{})
            target=direct_target(c) if kind=="CALL" else None
            if not target: unknown=True
            sites.append({"id":op_id(r),"pc":r["pc"],"target":target,
                          "args":[sorted(origin.get(a)) for a in args[1:]],
                          "out":r["output_var"]})
        elif kind=="RETURN":
            returns.append(sorted(return_origin.get(args[1])) if len(args)==2 else [UNKNOWN])
    return {"entry":entry,"effects":sorted(effects)[:LIMIT],"unknown":unknown or len(effects)>LIMIT,
            "calls":sites,"returns":returns}

def wrappers(summaries,seeds,max_rounds=12):
    # Every recovered return must be a unique direct call result to an already
    # identified allocator. Unknown or mixed exits are not promoted.
    result=dict(seeds); evidence={}
    for _ in range(max_rounds):
        pending={}
        for entry,s in summaries.items():
            if entry in result or not s["returns"]: continue
            site_map={c["id"]:c for c in s["calls"]}
            targets=set(); ok=True
            for ret in s["returns"]:
                # Independent return provenance retains the exact call result site.
                if len(ret)!=1 or ret[0][0]!="call_return" or ret[0][2]!=0:
                    ok=False; break
                c=site_map.get(ret[0][1],{})
                if c.get("target") not in result: ok=False; break
                targets.add(c["target"])
            if ok and targets:
                pending[entry]="wrapper:"+entry
                evidence[entry]=sorted(targets)
        if not pending: break
        result.update(pending)
    return result,evidence

def bind_effect(effect,args):
    kind,root,base,offset,width=effect
    if root=="constant": return {tuple(effect)},False
    if root!="formal": return set(),True
    slot=int(base)
    if slot>=len(args): return set(),True
    out=set(); unknown=False
    for k,b,o in args[slot]:
        if k in ("formal","constant"): out.add((kind,k,b,o+offset,width))
        else: unknown=True
    return out,unknown or not out

def solve(summaries,max_rounds=12):
    state={e:(set(map(tuple,s["effects"])),s["unknown"]) for e,s in summaries.items()}
    for iteration in range(max_rounds):
        changed=False; new={}
        for e,s in summaries.items():
            effects=set(map(tuple,s["effects"])); unknown=s["unknown"]
            for c in s["calls"]:
                if c["target"] not in state: unknown=True; continue
                values,u=state[c["target"]]; unknown|=u
                for v in values:
                    bound,bad=bind_effect(v,c["args"]); effects.update(bound); unknown|=bad
            if len(effects)>LIMIT:
                effects=set(sorted(effects)[:LIMIT]); unknown=True
            new[e]=(effects,unknown)
            changed|=new[e]!=state[e]
        state=new
        if not changed: return state,iteration+1,True
    return {e:(v,True) for e,(v,u) in state.items()},max_rounds,False

def memory_edges(summary,state):
    # Call-site MemoryUse/MemoryDef candidates, not a full context-sensitive SSA.
    for c in summary["calls"]:
        target=c["target"]; effect_set,unknown=state.get(target,(set(),True))
        for v in sorted(effect_set):
            bound,bad=bind_effect(v,c["args"]); unknown|=bad
            for kind,root,base,off,width in sorted(bound):
                yield {"caller":summary["entry"],"call_pc":c["pc"],"callee":target,
                       "kind":"CALL_MEMORY_USE" if kind=="LOAD" else "CALL_MEMORY_DEF",
                       "location":[root,base,off],"width":width,
                       "evidence":"CANDIDATE_SUMMARY_BINDING"}
        if unknown:
            yield {"caller":summary["entry"],"call_pc":c["pc"],"callee":target,
                   "kind":"UNKNOWN_CLOBBER"}

def lifecycle(ops,meta,calls,allocators,constructors,frees):
    origin=FieldOrigins(ops,meta,calls,allocators=allocators)
    for r in ops:
        if r["mnemonic"] not in ("CALL","RETURN","STORE"): continue
        args=r["inputs"].split(",")
        target=direct_target(calls.get((r["entry"],r["pc"]),{})) if r["mnemonic"]=="CALL" else None
        if target in allocators:
            yield {"entry":r["entry"],"pc":r["pc"],"event":"ALLOCATE_CANDIDATE","site":op_id(r),"target":target}
        event=("FREE_CANDIDATE" if target in frees else "INITIALIZE_CANDIDATE" if target in constructors else
               "CALL_ESCAPE_CANDIDATE" if r["mnemonic"]=="CALL" else
               "RETURN_ESCAPE_CANDIDATE" if r["mnemonic"]=="RETURN" else "STORE_ESCAPE_CANDIDATE")
        inputs=args[1:] if r["mnemonic"]!="STORE" else args[2:3]
        if event in ("FREE_CANDIDATE","INITIALIZE_CANDIDATE"): inputs=inputs[:1]
        for a in inputs:
            for k,b,o in origin.get(a):
                if k=="heap_site":
                    yield {"entry":r["entry"],"pc":r["pc"],"event":event,"site":b,
                           "offset":o,"target":target,"evidence":"CANDIDATE_SYMBOLIC_FLOW"}
