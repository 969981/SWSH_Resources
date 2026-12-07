#!/usr/bin/env python3
"""V0.6 full-edition analysis using V0.3 partition artifacts and baseline DB."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from gsae import sha, ELF_SHA, ANCHORS, dump, connect, address
from object_analysis import verify_part, functions
from field_analysis import enrich_calls
from fields import allocator_kind, FieldOrigins
from relocated_elf import RelocatedElf
from interproc import local_summary, wrappers, solve, memory_edges, lifecycle, FREE_NAMES

def analyze(root,game,elf_path,db_path,out):
    if sha(elf_path)!=ELF_SHA[game]: raise ValueError("wrong ELF")
    parts=[]; known=None; identity=None; counts=Counter()
    for i in range(8):
        p=root/f"GSAE-{game}-{i}"
        entries,cov,m=verify_part(p,game,i)
        ids=(m["sqlite_sha256"],m["project_sha256"])
        if known is None: known=entries; identity=ids
        if entries!=known or ids!=identity: raise ValueError("mixed source")
        parts.append(p); counts["requested"]+=cov["requested"]; counts["decompiled"]+=cov["ok"]
    if sha(db_path)!=identity[0]: raise ValueError("wrong SQLite")
    alloc={}; frees={}
    with connect(db_path) as db:
        for e,n in db.execute("SELECT entry,name FROM functions UNION SELECT addr,name FROM symbols WHERE lower(symbol_type)='function'"):
            try: e=address(e)
            except (ValueError,TypeError): continue
            if allocator_kind(n or ""): alloc[e]=n
            if (n or "").strip() in FREE_NAMES: frees[e]=n
    elf=RelocatedElf(elf_path,known)
    out.mkdir(parents=True,exist_ok=False)
    summaries={}; constructors=set(); tables={}
    anchors=set(ANCHORS[game].values()); focus=[]
    with gzip.open(out/"vptr_candidates.jsonl.gz","wt",encoding="utf-8") as f:
        for p in parts:
            calls=enrich_calls(p,game,{**alloc,**frees})
            for entry,ops,meta,edges in functions(p,game):
                s=local_summary(entry,ops,meta,calls,alloc)
                summaries[entry]=s
                origin=FieldOrigins(ops,meta,calls,allocators=alloc)
                for r in ops:
                    if r["mnemonic"]!="STORE": continue
                    args=r["inputs"].split(",")
                    if len(args)!=3: continue
                    loc=origin.get(args[1])
                    for k,b,v in origin.get(args[2]):
                        if k!="constant": continue
                        slots=elf.table(v)
                        if not slots: continue
                        key=f"{v:08x}"; tables[key]=slots
                        row={"entry":entry,"pc":r["pc"],"location":sorted(loc),"table":key,
                             "slots":slots,"evidence":"CANDIDATE_RELOCATED_POINTER_RUN_STORE"}
                        f.write(json.dumps(row)+"\n"); counts["vptr_store_candidates"]+=1
                        if any(x[:2]==("formal","0") for x in loc):
                            constructors.add(entry)
                            counts["initializer_candidates"]+=1
                        if entry in anchors: focus.append(row)
    # Also inventory consecutive relocated known function slots even where no
    # decompiler vptr store has yet been recovered. Do not label as C++ vtables.
    runs={}
    for va in sorted(elf.reloc):
        gva=va+elf.base
        if elf.pointer(gva) is None or elf.pointer(gva-8) is not None: continue
        slots=elf.table(gva)
        if slots: runs[f"{gva:08x}"]=slots
    dump(out/"pointer_tables.json",{"store_linked":tables,"relocation_runs":runs,
                                    "relocation_statistics":dict(elf.stats)})
    all_alloc,wrapper_evidence=wrappers(summaries,alloc)
    dump(out/"allocator_wrappers.json",{"seeds":alloc,"wrappers":wrapper_evidence,"free_candidates":frees})
    state,rounds,converged=solve(summaries)
    counts["summary_functions"]=len(summaries)
    counts["summary_unknown_functions"]=sum(u for _,u in state.values())
    counts["summary_effects"]=sum(len(e) for e,_ in state.values())
    counts["allocation_wrapper_candidates"]=len(wrapper_evidence)
    counts["pointer_tables_store_linked"]=len(tables)
    counts["relocation_pointer_runs"]=len(runs)
    with gzip.open(out/"memory_effects.jsonl.gz","wt",encoding="utf-8") as f, gzip.open(out/"call_memory_edges.jsonl.gz","wt",encoding="utf-8") as c:
        for entry,s in summaries.items():
            effects,unknown=state[entry]
            row={"entry":entry,"effects":sorted(effects),"unknown":unknown}
            f.write(json.dumps(row)+"\n")
            for edge in memory_edges(s,state):
                c.write(json.dumps(edge)+"\n"); counts[edge["kind"]]+=1
                if entry in anchors: focus.append(edge)
            if entry in anchors: focus.append(row)
    # Second scan only needed for lifetime events. Wrappers now known.
    with gzip.open(out/"lifetimes.jsonl.gz","wt",encoding="utf-8") as f:
        for p in parts:
            calls=enrich_calls(p,game,{**all_alloc,**frees})
            for entry,ops,meta,edges in functions(p,game):
                for row in lifecycle(ops,meta,calls,all_alloc,constructors,frees):
                    f.write(json.dumps(row)+"\n"); counts[row["event"]]+=1
                    if entry in anchors: focus.append(row)
    dump(out/"trainer_interproc.json",{"anchors":sorted(anchors),"evidence":focus})
    dump(out/"summary.json",{"game":game,"source_identity":identity,"elf_sha256":sha(elf_path),
         "counts":dict(counts),"summary_rounds":rounds,"summary_converged":converged,
         "relocations":dict(elf.stats),
         "limits":["bounded context-insensitive may-effects, not precise cross-function MemorySSA",
                   "unresolved calls and nonconvergence marked unknown",
                   "allocator wrappers require all recovered returns to be direct allocation results",
                   "allocation/initialization/escape/free are candidates, not path-ordered lifetime proof",
                   "RELA only; RELR and unresolved external symbols not applied",
                   "pointer runs and vptr stores not proven C++ classes"]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path); p.add_argument("--game",choices=["sword","shield"],required=True)
    p.add_argument("--elf",required=True,type=Path); p.add_argument("--db",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args(); analyze(a.root,a.game,a.elf,a.db,a.out)
if __name__=="__main__": main()
