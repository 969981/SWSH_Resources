#!/usr/bin/env python3
"""Analyze V0.3 partition artifacts without loading all P-code into memory."""
import argparse
import gzip
import hashlib
import itertools
import json
from collections import defaultdict, Counter
from pathlib import Path
from gsae import tsv, dump, ELF_SHA, ANCHORS, sha
from objects import Origins, ElfPointers, memory_defs, vtable_stores, virtual_loads, UNKNOWN

def grouped(path):
    return ((k,list(v)) for k,v in itertools.groupby(tsv(path),key=lambda r:r["entry"]))

def functions(part,game):
    base=part/"entries-00000"
    # Metadata and CFG are grouped by function in the exporter. Look up groups
    # lazily by advancing monotonic stream order (entry list sorted ascending).
    streams=[iter(grouped(base/f"{game}_{x}.tsv.gz")) for x in ("ssa_varnodes","cfg_edges")]
    current=[next(s,None) for s in streams]
    for entry,ops in grouped(base/f"{game}_pcode_ops.tsv.gz"):
        groups=[]
        for i,s in enumerate(streams):
            while current[i] is not None and current[i][0]<entry:
                current[i]=next(s,None)
            groups.append(current[i][1] if current[i] is not None and current[i][0]==entry else [])
        yield entry,ops,{r["var_id"]:r for r in groups[0]},groups[1]

def returns_for(ops,origin):
    result=[]
    for r in ops:
        if r["mnemonic"]=="RETURN":
            args=r["inputs"].split(",")
            for slot,var in enumerate(args[1:]):
                result.append({"slot":slot,"var":var,"pc":r["pc"],"origins":sorted(origin.get(var))})
    return result

def verify_part(p,game,i):
    m=json.loads((p/"partition.json").read_text())
    if (m["game"],m["partition"],m["partitions"])!=(game,i,8):
        raise ValueError("wrong partition")
    entries=(p/"all_entries.txt").read_text().splitlines()
    chosen=(p/"selected_entries.txt").read_text().splitlines()
    if entries[i::8]!=chosen: raise ValueError("partition mismatch")
    cov=json.loads((p/"coverage.json").read_text())
    if cov["requested"]!=len(chosen) or cov["status_rows"]!=len(chosen):
        raise ValueError("coverage mismatch")
    # Verify every listed output, refusing paths outside the artifact directory.
    for line in (p/"SHA256SUMS").read_text().splitlines():
        digest,name=line.split("  ",1)
        f=p/name
        if p.resolve() not in f.resolve().parents or sha(f)!=digest:
            raise ValueError(f"artifact hash mismatch {name}")
    return entries,cov,m

def call_index(part):
    calls={}
    with gzip.open(part/"semantic"/"semantic_calls.jsonl.gz","rt",encoding="utf-8") as f:
        for line in f:
            r=json.loads(line)
            if r.get("kind") in ("CALL","CALLIND"):
                key=(r["entry"],r["pc"])
                if key in calls:
                    old=calls[key]
                    old["targets"]=sorted(set(old["targets"])|set(r["targets"]))
                    old["ambiguous_pcode_pc"]=True
                else: calls[key]=r
    return calls

def analyze(root,game,elf_path,out,allow_partial=False):
    if sha(elf_path)!=ELF_SHA[game]: raise ValueError("wrong ELF")
    parts=[]; known=None; counts=Counter(); identity=None
    for i in range(8):
        p=root/f"GSAE-{game}-{i}"
        if not p.exists(): continue
        entries,cov,m=verify_part(p,game,i)
        ids=(m["sqlite_sha256"],m["project_sha256"])
        if known is None: known=entries; identity=ids
        if known!=entries or identity!=ids: raise ValueError("inconsistent source")
        parts.append(p); counts["requested"]+=cov["requested"]; counts["decompiled"]+=cov["ok"]
    if not parts or (len(parts)!=8 and not allow_partial): raise ValueError("partition coverage incomplete")
    out.mkdir(parents=True,exist_ok=False)
    elf=ElfPointers(elf_path,known)
    summaries={}; return_records={}
    for p in parts:
        for entry,ops,meta,edges in functions(p,game):
            ret=returns_for(ops,Origins(ops,meta))
            if ret:
                return_records[entry]=ret
                summaries[entry]=set(tuple(x) for r in ret if r["slot"]==0 for x in r["origins"])
    dump(out/"return_summaries.json",{k:v for k,v in return_records.items()})
    counts["functions_with_return_summary"]=len(summaries)
    anchors=set(ANCHORS[game].values())
    focus=[]
    with gzip.open(out/"object_memory.jsonl.gz","wt",encoding="utf-8") as output, gzip.open(out/"return_bindings.jsonl.gz","wt",encoding="utf-8") as bind:
        for p in parts:
            calls=call_index(p)
            for entry,ops,meta,edges in functions(p,game):
                origin=Origins(ops,meta,calls,summaries)
                memory=memory_defs(ops,edges,origin,meta)
                tables=list(vtable_stores(ops,origin,elf))
                virtual=list(virtual_loads(ops,origin,memory,tables))
                counts["functions_analyzed"]+=1
                counts["memory_defs"]+=len(memory["definitions"])
                counts["memory_loads"]+=sum(u["kind"]=="LOAD_USE" for u in memory["uses"])
                counts["memory_phi_candidates"]+=sum(u["kind"]=="MEMORY_PHI_CANDIDATE" for u in memory["uses"])
                counts["memory_truncated_functions"]+=bool(memory["truncated"])
                counts["vtable_store_candidates"]+=len(tables)
                counts["virtual_call_candidates"]+=len(virtual)
                row={"entry":entry,"memory":memory,"vtable_stores":tables,"virtual_calls":virtual}
                if memory["definitions"] or memory["uses"] or tables:
                    output.write(json.dumps(row)+"\n")
                if entry in anchors: focus.append(row)
                for op in ops:
                    if op["mnemonic"] not in ("CALL","CALLIND") or not op["output_var"]: continue
                    call=calls.get((entry,op["pc"]),{})
                    for target in call.get("targets",[]):
                        for ret in return_records.get(target,[]):
                            if ret["slot"]!=0: continue
                            record={"caller":entry,"call_pc":op["pc"],"callee":target,
                                    "caller_output":op["output_var"],"callee_return":ret,
                                    "caller_origins":sorted(origin.get(op["output_var"])),
                                    "evidence":"CANDIDATE_DECOMPILER_RETURN_BINDING"}
                            bind.write(json.dumps(record)+"\n"); counts["return_bindings"]+=1
    dump(out/"trainer_object_evidence.json",{"anchors":sorted(anchors),"functions":focus})
    dump(out/"summary.json",{"game":game,"partitions":len(parts),"complete_input":len(parts)==8,
        "counts":dict(counts),"source_identity":identity,"elf_sha256":sha(elf_path),
        "limits":["bounded may-reaching definitions, no strong kills or precise MemorySSA",
                  "raw read-only pointer runs, no relocation-aware vtables",
                  "one-level return expression substitution; no interprocedural fixed point",
                  "candidate symbolic origins, not concrete points-to proof",
                  "only successfully exported P-code functions analyzed"]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path); p.add_argument("--game",choices=["sword","shield"],required=True)
    p.add_argument("--elf",required=True,type=Path); p.add_argument("--out",required=True,type=Path)
    p.add_argument("--allow-partial",action="store_true")
    a=p.parse_args(); analyze(a.root,a.game,a.elf,a.out,a.allow_partial)

if __name__=="__main__": main()
