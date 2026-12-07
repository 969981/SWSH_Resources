#!/usr/bin/env python3
"""Run V0.5 over SHA-verified V0.3 partitions, streaming per function."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from gsae import tsv, dump, sha, ELF_SHA, ANCHORS, connect, address
from objects import ElfPointers, vtable_stores
from object_analysis import functions, verify_part, call_index, returns_for
from fields import (allocator_kind, FieldOrigins, analyze_fields, allocations,
                    constructor_candidates, construction_calls)

def enrich_calls(part,game,allocators):
    calls=call_index(part)
    # V0.3 semantic candidates were restricted to discovered internal entries.
    # Recover exact native BL references to named allocator symbols as well.
    native={}
    for r in tsv(part/"entries-00000"/f"{game}_native_calls.tsv.gz"):
        if r["mnemonic"]=="bl" and r["target"] in allocators:
            native.setdefault((r["entry"],r["pc"]),set()).add(r["target"])
    for key,targets in native.items():
        old=calls.get(key,{})
        if len(targets)==1 and not old.get("ambiguous_pcode_pc"):
            calls[key]=dict(old,kind="CALL",targets=sorted(targets),evidence="NATIVE_DIRECT_REFERENCE")
    return calls

def analyze(root,game,elf_path,out,db_path=None):
    if sha(elf_path)!=ELF_SHA[game]: raise ValueError("wrong ELF")
    parts=[]; known=None; identity=None; counts=Counter(); allocators={}
    for i in range(8):
        p=root/f"GSAE-{game}-{i}"
        entries,cov,m=verify_part(p,game,i)
        ids=(m["sqlite_sha256"],m["project_sha256"])
        if known is None: known=entries; identity=ids
        if known!=entries or identity!=ids: raise ValueError("inconsistent source")
        parts.append(p); counts["requested"]+=cov["requested"]; counts["decompiled"]+=cov["ok"]
        for r in tsv(p/"entries-00000"/f"{game}_function_prototypes.tsv.gz"):
            name=r.get("function_name","")
            if allocator_kind(name): allocators[r["entry"]]=name
    if db_path:
        if sha(db_path)!=identity[0]: raise ValueError("SQLite source mismatch")
        with connect(db_path) as db:
            for entry,name in db.execute("SELECT entry,name FROM functions"):
                if allocator_kind(name or ""):
                    try: allocators[address(entry)]=name
                    except (ValueError,TypeError): pass
            for entry,name in db.execute("SELECT addr,name FROM symbols WHERE symbol_type='Function' OR symbol_type='FUNCTION'"):
                if allocator_kind(name or ""):
                    try: allocators[address(entry)]=name
                    except (ValueError,TypeError): pass
    out.mkdir(parents=True,exist_ok=False)
    elf=ElfPointers(elf_path,known)
    # First pass: summaries and candidate this/vptr initialization. This does
    # not infer unknown allocator wrappers from a function's name or size.
    returns={}; constructors=set(); focus=[]; anchors=set(ANCHORS[game].values())
    with gzip.open(out/"constructors.jsonl.gz","wt",encoding="utf-8") as f:
        for p in parts:
            calls=enrich_calls(p,game,allocators)
            for entry,ops,meta,edges in functions(p,game):
                origin=FieldOrigins(ops,meta,calls,allocators=allocators)
                ret=returns_for(ops,origin)
                if ret: returns[entry]={tuple(x) for r in ret if r["slot"]==0 for x in r["origins"]}
                tables=list(vtable_stores(ops,origin,elf))
                if not tables: continue
                defs={}
                for op in ops:
                    a=op["inputs"].split(",")
                    if op["mnemonic"]=="STORE" and len(a)==3:
                        defs[str(len(defs))]={"kind":"STORE","locations":sorted(origin.get(a[1]))}
                for row in constructor_candidates(tables,{"definitions":defs}):
                    constructors.add(entry); counts["constructor_candidates"]+=1
                    f.write(json.dumps(row)+"\n")
    dump(out/"allocator_symbols.json",allocators)
    with gzip.open(out/"field_memory.jsonl.gz","wt",encoding="utf-8") as f, gzip.open(out/"heap_sites.jsonl.gz","wt",encoding="utf-8") as h:
        for p in parts:
            calls=enrich_calls(p,game,allocators)
            for entry,ops,meta,edges in functions(p,game):
                origin,memory=analyze_fields(ops,edges,meta,calls,returns,allocators)
                alloc=list(allocations(ops,meta,calls,allocators,origin))
                links=list(construction_calls(ops,calls,origin,constructors))
                counts["functions_analyzed"]+=1
                counts["memory_defs"]+=len(memory["definitions"])
                counts["memory_uses"]+=len(memory["uses"])
                counts["field_phi"]+=len(memory["phis"])
                counts["strong_updates"]+=memory["strong_updates"]
                counts["truncated_functions"]+=bool(memory["truncated"])
                counts["heap_sites"]+=len(alloc); counts["construction_links"]+=len(links)
                if alloc or links: h.write(json.dumps({"entry":entry,"allocations":alloc,"links":links})+"\n")
                row={"entry":entry,"memory":memory,"allocations":alloc,"construction_links":links}
                if memory["definitions"] or memory["uses"]: f.write(json.dumps(row)+"\n")
                if entry in anchors: focus.append(row)
    dump(out/"trainer_fields.json",{"anchors":sorted(anchors),"functions":focus})
    dump(out/"summary.json",{"game":game,"partitions":len(parts),"counts":dict(counts),
          "allocator_symbol_candidates":len(allocators),"constructor_function_candidates":len(constructors),
          "source_identity":identity,"elf_sha256":sha(elf_path),
          "limits":["symbol-based allocators only; stripped targets and wrappers unresolved",
                    "constructor and destructor not distinguished",
                    "field-sensitive intraprocedural memory versions, not complete MemorySSA",
                    "heap sites are summary objects; no strong updates to them",
                    "two-pass pointer refinement, retains unknown",
                    "no relocation-aware vtable recovery or runtime proof"]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path); p.add_argument("--game",choices=["sword","shield"],required=True)
    p.add_argument("--elf",required=True,type=Path); p.add_argument("--out",required=True,type=Path)
    p.add_argument("--db",type=Path)
    a=p.parse_args(); analyze(a.root,a.game,a.elf,a.out,a.db)
if __name__=="__main__": main()
