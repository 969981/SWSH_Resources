#!/usr/bin/env python3
"""V0.7: disk-backed interprocedural SSA/field-memory graph and trainer slice."""
import argparse
import gzip
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from gsae import sha, ELF_SHA, ANCHORS, dump, connect, address
from object_analysis import verify_part, functions, returns_for
from field_analysis import enrich_calls
from fields import allocator_kind, FieldOrigins, analyze_fields
from interproc import FREE_NAMES
from joint import edges_for, field_records, vnode, mnode, bounded_slice
from heap_graph import heap_bindings, cross_heap_edges

def analyze(root,game,elf_path,db_path,out,v06=None):
    if sha(elf_path)!=ELF_SHA[game]: raise ValueError("wrong ELF")
    parts=[]; identity=None; known=None; counts=Counter()
    for i in range(8):
        part=root/f"GSAE-{game}-{i}"
        entries,cov,m=verify_part(part,game,i)
        ids=(m["sqlite_sha256"],m["project_sha256"])
        if known is None: known=entries; identity=ids
        if known!=entries or identity!=ids: raise ValueError("source mismatch")
        parts.append(part); counts["requested"]+=cov["requested"]; counts["decompiled"]+=cov["ok"]
    if sha(db_path)!=identity[0]: raise ValueError("wrong SQLite")
    alloc={}
    with connect(db_path) as db:
        for entry,name in db.execute("SELECT entry,name FROM functions UNION SELECT addr,name FROM symbols WHERE lower(symbol_type)='function'"):
            if allocator_kind(name or ""):
                try: alloc[address(entry)]=name
                except (ValueError,TypeError): pass
    if v06:
        w=json.loads((v06/"allocator_wrappers.json").read_text())
        s=json.loads((v06/"summary.json").read_text())
        if s["game"]!=game or tuple(s["source_identity"])!=identity or s["elf_sha256"]!=sha(elf_path):
            raise ValueError("V0.6 source mismatch")
        alloc.update({k:"wrapper:"+k for k in w["wrappers"]})
    out.mkdir(parents=True,exist_ok=False)
    returns={}
    for part in parts:
        calls=enrich_calls(part,game,alloc)
        for entry,ops,meta,edges in functions(part,game):
            ret=returns_for(ops,FieldOrigins(ops,meta,calls,allocators=alloc))
            if ret: returns[entry]={tuple(x) for r in ret if r["slot"]==0 for x in r["origins"]}
    graph=sqlite3.connect(out/"semantic_graph.sqlite")
    graph.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; CREATE TABLE edges(src TEXT,dst TEXT,kind TEXT,entry TEXT,pc TEXT,ctx TEXT);")
    graph.executescript("""
    CREATE TABLE formal_fields(entry TEXT,slot TEXT,off INTEGER,width INTEGER,kind TEXT,node TEXT,pc TEXT);
    CREATE TABLE heap_bindings(caller TEXT,pc TEXT,callee TEXT,slot TEXT,site TEXT,off INTEGER);
    CREATE TABLE heap_cells(site TEXT,off INTEGER,width INTEGER,kind TEXT,node TEXT,entry TEXT,pc TEXT,ctx TEXT);
    """)
    focus=[]; seeds=[]; anchor=set(ANCHORS[game].values())
    setter=ANCHORS[game]["setter"]
    getter="01524d00" if game=="sword" else "01524d30"
    focus_entries=anchor|{getter,"01524d10" if game=="sword" else "01524d40"}
    heap_members=defaultdict(set)
    with gzip.open(out/"fields.jsonl.gz","wt",encoding="utf-8") as f, gzip.open(out/"heap_memory.jsonl.gz","wt",encoding="utf-8") as h:
        for part in parts:
            calls=enrich_calls(part,game,alloc)
            for entry,ops,meta,edges in functions(part,game):
                origin,memory=analyze_fields(ops,edges,meta,calls,returns,alloc)
                counts["functions_analyzed"]+=1
                counts["truncated_memory_functions"]+=bool(memory["truncated"])
                es=list(edges_for(entry,ops,meta,memory,calls))
                graph.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)",es)
                counts["graph_edges"]+=len(es)
                for e in es: counts[e[2]]+=1
                graph.executemany("INSERT INTO heap_bindings VALUES(?,?,?,?,?,?)",heap_bindings(entry,ops,origin,calls))
                fields=list(field_records(entry,ops,meta,origin))
                for rec in fields:
                    counts["field_accesses"]+=1
                    if any(any(step[0]=="DEREF" for step in p[2]) for p in rec["paths"]):
                        counts["dereference_paths"]+=1
                    f.write(json.dumps(rec)+"\n")
                    for k,b,o in rec["origins"]:
                        if k=="formal" and -(1<<63)<=o<(1<<63):
                            graph.execute("INSERT INTO formal_fields VALUES(?,?,?,?,?,?,?)",(entry,b,o,rec["width"],rec["kind"],mnode(entry,rec["op_id"]),rec["pc"]))
                        if k=="heap_site" and -(1<<63)<=o<(1<<63):
                            graph.execute("INSERT INTO heap_cells VALUES(?,?,?,?,?,?,?,?)",(b,o,rec["width"],rec["kind"],mnode(entry,rec["op_id"]),entry,rec["pc"],"local"))
                            counts["heap_field_accesses"]+=1
                            heap_members[b].add((o,rec["width"]))
                            h.write(json.dumps(dict(rec,allocation_site=b,field_offset=o))+"\n")
                    if entry in focus_entries:
                        focus.append(rec)
                    if entry==setter and rec["kind"]=="STORE" and rec["width"]==4 and ("formal","0",256) in map(tuple,rec["origins"]):
                        seeds.append(mnode(entry,rec["op_id"]))
                # Record graph links from all matching local heap store/load
                # definitions; never assert a global allocation site is one instance.
                for use in memory["uses"]:
                    if any(x[0]=="heap_site" for x in use["locations"]):
                        counts["heap_load_candidates"]+=1
                        h.write(json.dumps({"entry":entry,"kind":"HEAP_LOAD_DEF_CANDIDATE",**use})+"\n")
            graph.commit()
    counts.update(cross_heap_edges(graph))
    graph.commit()
    graph.executescript("CREATE INDEX src_idx ON edges(src); CREATE INDEX dst_idx ON edges(dst);")
    backward=bounded_slice(graph,seeds,True)
    # The setter memory node itself cannot connect across calls without a
    # proven memory binding. Seed the setter input as a second, separate view.
    forward=bounded_slice(graph,seeds,False)
    param_slice=bounded_slice(graph,[f"formal:{setter}:1"],True)
    getter_slice=bounded_slice(graph,[f"return:{getter}:0"],False)
    graph.close()
    dump(out/"heap_members.json",{k:sorted(v) for k,v in heap_members.items()})
    dump(out/"trainer_joint.json",{"game":game,"focus_entries":sorted(focus_entries),
        "setter_store_seeds":seeds,"focus_field_accesses":focus,
        "setter_reverse":backward,"setter_forward":forward,
        "setter_parameter_reverse":param_slice,"getter_return_forward":getter_slice,
        "gates":{"allocation_origin":"UNKNOWN","initialization":"UNKNOWN",
                 "setter_field_match":"MATCHED_STATIC_MODEL" if seeds else "UNKNOWN",
                 "profile_consumer":"CANDIDATE_SLICE_ONLY","save_serialization":"UNKNOWN","ui_screen":"UNKNOWN"},
        "limits":["call context tags not matched on traversal; paths can mix callers",
                  "setter/getter graphs not proof of shared runtime object",
                  "cross-context heap matches are unordered candidates; no interprocedural strong updates",
                  "unknown/truncated local memory not complete"]})
    dump(out/"summary.json",{"game":game,"counts":dict(counts),"source_identity":identity,"elf_sha256":sha(elf_path),
        "allocator_candidates":len(alloc),"heap_sites_with_fields":len(heap_members),
        "setter_seed_count":len(seeds),"setter_reverse_nodes":len(backward["nodes"]),
        "setter_parameter_reverse_nodes":len(param_slice["nodes"]),
        "getter_return_forward_nodes":len(getter_slice["nodes"]),
        "slice_truncated":any(x["truncated"] for x in (backward,forward,param_slice,getter_slice)),
        "limits":["bounded candidate SSA and memory graph, not path proof",
                  "heap field index may summarize multiple runtime objects",
                  "actual save serialization and UI linkage not demonstrated"]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True); p.add_argument("--game",choices=["sword","shield"],required=True)
    p.add_argument("--elf",type=Path,required=True); p.add_argument("--db",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True); p.add_argument("--v06",type=Path)
    a=p.parse_args(); analyze(a.root,a.game,a.elf,a.db,a.out,a.v06)
if __name__=="__main__": main()
