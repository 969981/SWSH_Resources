#!/usr/bin/env python3
"""GSAE 0.3: conservative finite-value indirect calls and formal binding."""
import argparse
import csv
import json
from collections import defaultdict, Counter
from pathlib import Path
from gsae import tsv, dump, sha

CAP=32
def value_set(var, defs, meta, active=frozenset(), budget=64):
    """Return finite candidate set and completeness; no mutable loads assumed."""
    if budget<=0 or var in active:
        return set(),False
    m=meta.get(var,{})
    if m.get("is_constant")=="true":
        try: return {int(m["offset_hex"],16)},True
        except (KeyError,ValueError): return set(),False
    op=defs.get(var)
    if not op:
        return set(),False
    args=op["inputs"].split(",")
    kind=op["mnemonic"]
    def get(x):
        return value_set(x,defs,meta,active|{var},budget-1)
    if kind in ("COPY","CAST","INT_ZEXT") and len(args)==1:
        return get(args[0])
    if kind=="MULTIEQUAL":
        out=set(); complete=True
        for a in args:
            vals,ok=get(a); out|=vals; complete &= ok
            if len(out)>CAP: return set(),False
        return out,complete
    if kind in ("INT_ADD","INT_SUB","PTRSUB","PTRADD") and len(args)==(3 if kind=="PTRADD" else 2):
        sets=[get(a) for a in args]
        if any(not s for s,_ in sets): return set(),False
        if kind=="PTRADD":
            out={a+b*c for a in sets[0][0] for b in sets[1][0] for c in sets[2][0]}
        elif kind=="INT_SUB":
            out={a-b for a in sets[0][0] for b in sets[1][0]}
        else:
            out={a+b for a in sets[0][0] for b in sets[1][0]}
        if len(out)>CAP: return set(),False
        return out,all(ok for _,ok in sets)
    return set(),False

def resolve_call(op,defs,meta,known):
    args=op["inputs"].split(",")
    values,complete=value_set(args[0],defs,meta) if args and args[0] else (set(),False)
    targets=sorted(f"{x:08x}" for x in values if f"{x:08x}" in known)
    return {"entry":op["entry"],"pc":op["pc"],"kind":op["mnemonic"],
            "targets":targets,"complete_value_set":complete and len(targets)==len(values) and bool(targets),
            "args":args[1:],"evidence":"CANDIDATE_SSA_TARGET" if targets else "UNKNOWN"}

def bindings(call, formals):
    for target in call["targets"]:
        for slot,arg in enumerate(call["args"]):
            for formal in formals.get((target,slot),[]):
                yield {"caller":call["entry"],"pc":call["pc"],"callee":target,
                       "slot":slot,"actual":arg,"formal":formal,
                       "evidence":"CANDIDATE_DECOMPILER_FORMAL_BINDING"}

def analyze(root, game, known, out):
    out.mkdir(parents=True,exist_ok=True)
    formals=defaultdict(list)
    shards=sorted(root.glob("entries-*"))
    for shard in shards:
        for r in tsv(shard/f"{game}_ssa_varnodes.tsv"):
            if r.get("formal_slot","")!="" and r["is_input"]=="true":
                formals[(r["entry"],int(r["formal_slot"]))].append(r["var_id"])
    counts=Counter()
    with (out/"semantic_calls.jsonl").open("w",encoding="utf-8") as f, (out/"formal_bindings.jsonl").open("w",encoding="utf-8") as b:
        for shard in shards:
            vars_by=defaultdict(dict)
            ops_by=defaultdict(list)
            refs=defaultdict(list)
            for r in tsv(shard/f"{game}_native_calls.tsv"):
                refs[(r["entry"],r["pc"])].append(r)
                counts["native_reference_rows"]+=1
            for r in tsv(shard/f"{game}_ssa_varnodes.tsv"):
                vars_by[r["entry"]][r["var_id"]]=r
            for r in tsv(shard/f"{game}_pcode_ops.tsv"):
                ops_by[r["entry"]].append(r)
            observed=set()
            for entry,ops in ops_by.items():
                defs={r["output_var"]:r for r in ops if r["output_var"]}
                for op in ops:
                    if op["mnemonic"] not in ("CALL","CALLIND"): continue
                    key=(entry,op["pc"]); observed.add(key)
                    call=resolve_call(op,defs,vars_by[entry],known)
                    native=refs.get(key,[])
                    targets={r["target"] for r in native if r["target"] in known}
                    if op["mnemonic"]=="CALL" and len(targets)==1 and any(r["mnemonic"]=="bl" for r in native):
                        call.update(targets=sorted(targets),evidence="NATIVE_DIRECT_REFERENCE")
                    elif targets:
                        call["reference_candidates"]=sorted(targets)
                        call["targets"]=sorted(set(call["targets"])|targets)
                        call["evidence"]="CANDIDATE_INDIRECT_OR_REFERENCE"
                    counts[op["mnemonic"]]+=1
                    if call["targets"]: counts["calls_with_candidates"]+=1
                    else: counts["unresolved_ssa_calls"]+=1
                    f.write(json.dumps(call)+"\n")
                    for x in bindings(call,formals):
                        b.write(json.dumps(x)+"\n"); counts["formal_bindings"]+=1
            for key,rows in refs.items():
                if key not in observed and any(r["mnemonic"] in ("blr","br","blraa","blrab") for r in rows):
                    counts["native_indirect_without_ssa"]+=1
                    f.write(json.dumps({"entry":key[0],"pc":key[1],"kind":"NATIVE_INDIRECT_WITHOUT_SSA",
                        "targets":sorted({r["target"] for r in rows if r["target"] in known}),"evidence":"UNKNOWN_OR_REFERENCE_CANDIDATE"})+"\n")
    dump(out/"semantic_summary.json",{"counts":dict(counts),"shards":len(shards),
          "scope":"provided shards only; formal bindings only where callee input nodes exported",
          "limits":["no mutable memory / vtable object provenance","no runtime reachability","no cross-shard formal binding unless analyzed together"]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--game",required=True)
    p.add_argument("--entries",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    known=set(a.entries.read_text(encoding="ascii").splitlines())
    analyze(a.root,a.game,known,a.out)
if __name__=="__main__":
    main()
