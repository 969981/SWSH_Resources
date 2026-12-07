#!/usr/bin/env python3
"""GSAE 0.2: read-only Ghidra atlas analysis; Python standard library."""
import argparse
import bisect
import csv
import gzip
import hashlib
import json
import mmap
import re
import sqlite3
from collections import defaultdict, deque
from pathlib import Path

BASE = 0x100000
ANCHORS = {
    "sword": {"dispatch": "00d87d80", "generator": "01006f50", "setter": "01524cf0"},
    "shield": {"dispatch": "00d87d80", "generator": "01006f80", "setter": "01524d20"},
}
ELF_SHA = {
    "sword": "4eaf6667a06d385db243b11f99207bbd3be293d58bfc6d55a355691333c81f43",
    "shield": "a6045f506af68254a434cc9c33658d5ec3171d18c55b0122b44fc645c347812a",
}

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def address(value):
    return f"{int(value, 16):08x}"

def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)

def plan(db, out, size):
    if size <= 0:
        raise ValueError("shard size must be positive")
    rows = db.execute("SELECT entry FROM functions WHERE is_external=0 ORDER BY entry")
    entries = sorted({address(r[0]) for r in rows})
    shards = []
    for i in range(0, len(entries), size):
        p = out / f"entries-{i//size:05d}.txt"
        p.write_text("\n".join(entries[i:i+size]) + "\n", encoding="ascii")
        shards.append({"file": p.name, "count": len(entries[i:i+size]), "sha256": sha(p)})
    dump(out / "plan.json", {"scope": "all Ghidra-discovered nonexternal functions",
         "requested": len(entries), "shards": shards})
    return entries

def graph(db):
    # Envelope ownership is only a candidate: noncontiguous bodies can overlap.
    funcs = sorted((int(a,16), int(b,16), address(e)) for e,a,b in
                   db.execute("SELECT entry,min_addr,max_addr FROM functions")
                   if a and b and int(a,16)<=int(b,16))
    starts = [a for a,b,e in funcs]
    max_end = []
    for a,b,e in funcs:
        max_end.append(max(b, max_end[-1] if max_end else b))
    entries = {address(e) for (e,) in db.execute("SELECT entry FROM functions")}
    def owners(pc):
        i = bisect.bisect_right(starts, pc)-1
        result = []
        while i >= 0 and max_end[i] >= pc:
            a,b,e = funcs[i]
            if a <= pc <= b:
                result.append(e)
            i -= 1
        return sorted(set(result))
    for pc,target,typ,mn in db.execute("""
        SELECT r.from_addr,r.to_addr,r.ref_type,i.mnemonic
        FROM references_full r LEFT JOIN instructions i ON i.addr=r.from_addr
        WHERE r.is_call=1 OR (r.is_jump=1 AND lower(i.mnemonic)='b')
        ORDER BY r.from_addr,r.to_addr"""):
        try:
            pc, target = address(pc), address(target)
        except (ValueError, TypeError):
            continue
        source = owners(int(pc,16))
        kind = "DIRECT_CALL" if (mn or "").lower()=="bl" else (
               "TAIL_CANDIDATE" if (mn or "").lower()=="b" else "OTHER_CALL_REFERENCE")
        if kind == "TAIL_CANDIDATE" and (target not in entries or target in source):
            continue
        yield {"pc":pc,"target":target,"owners":source,"kind":kind,"ref_type":typ,
               "target_is_entry":target in entries,"ownership":"CANDIDATE_ENVELOPE" if source else "UNKNOWN"}

def reach(edges, root, reverse, depth, limit):
    ix = defaultdict(list)
    for e in edges:
        if not e["target_is_entry"]:
            continue
        for src in e["owners"]:
            a,b = (e["target"],src) if reverse else (src,e["target"])
            ix[a].append((b,e))
    seen={root:0}
    todo=deque([root])
    found=[]
    truncated=False
    while todo:
        a=todo.popleft()
        if seen[a]>=depth:
            truncated |= bool(ix[a])
            continue
        for b,e in ix[a]:
            if len(found)>=limit:
                return {"nodes":seen,"edges":found,"truncated":True}
            found.append({"from":a,"to":b,"reference":e})
            if b not in seen:
                seen[b]=seen[a]+1
                todo.append(b)
    return {"nodes":seen,"edges":found,"truncated":truncated}

def tsv(path):
    opener=gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",encoding="utf-8",newline="") as f:
        yield from csv.DictReader(f,delimiter="\t")

def slice_ops(rows, seeds, limit=10000):
    # Varnode IDs are function scoped, never global. LOAD is a memory boundary.
    defs={}
    calls=defaultdict(list)
    for r in rows:
        key=(r["entry"],r["output_var"])
        if r["output_var"]:
            if key in defs:
                raise ValueError(f"duplicate SSA definition {key}")
            defs[key]=r
        if r["mnemonic"] in ("CALL","CALLIND"):
            calls[r["entry"]].append(r)
    todo=deque(seeds)
    seen=set()
    result=[]
    while todo and len(seen)<limit:
        key=tuple(todo.popleft())
        if key in seen:
            continue
        seen.add(key)
        op=defs.get(key)
        if op is None:
            result.append({"entry":key[0],"var":key[1],"boundary":"INPUT_OR_CONSTANT"})
            continue
        result.append({"entry":key[0],"var":key[1],"op":op,
                       "boundary":"MEMORY_UNRESOLVED" if op["mnemonic"]=="LOAD" else
                       "CALL_RETURN_UNRESOLVED" if op["mnemonic"] in ("CALL","CALLIND") else None})
        todo.extend((key[0],x) for x in op["inputs"].split(",") if x)
    return {"records":result,"truncated":bool(todo)}

def ui_hits(elf, resource):
    # Raw 64-bit matches are candidate constants only, not proven code references.
    rows=json.loads(resource.read_text(encoding="utf-8"))
    with elf.open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        for r in rows:
            h=int(r["hash"],16)
            pattern=h.to_bytes(8,"little")
            hits=[]
            pos=0
            while True:
                pos=data.find(pattern,pos)
                if pos<0:
                    break
                hits.append(pos)
                pos+=1
            yield {"message":r.get("name"),"hash":r["hash"],"file_offsets":hits,
                   "evidence":"CANDIDATE_RAW_CONSTANT" if hits else "UNKNOWN_NO_LITERAL_MATCH"}

def case(db, out, game, elf, resources, pcode, depth, limit):
    if sha(elf)!=ELF_SHA[game]:
        raise ValueError("ELF identity mismatch")
    edges=list(graph(db))
    anchors=ANCHORS[game]
    with (out/"call_edges.jsonl").open("w",encoding="utf-8") as f:
        for edge in edges:
            f.write(json.dumps(edge)+"\n")
    backwards=reach(edges,anchors["setter"],True,depth,limit)
    forwards=reach(edges,anchors["dispatch"],False,depth,limit)
    selected=set(backwards["nodes"]) | set(anchors.values())
    # For each recovered caller in the reverse slice, trace every direct call's
    # input variables at its actual instruction address, not guessed parameters.
    incoming={(e["reference"]["pc"], e["to"]) for e in backwards["edges"]}
    rows=[]
    for p in pcode:
        rows.extend(r for r in tsv(p) if r["entry"] in selected)
    seeds=[]
    bridges=[]
    for r in rows:
        if r["mnemonic"]=="CALL" and (r["pc"],r["entry"]) in incoming:
            args=[x for x in r["inputs"].split(",")[1:] if x]
            seeds.extend((r["entry"],x) for x in args)
            bridges.append({"entry":r["entry"],"pc":r["pc"],"args":args,
                            "evidence":"CANDIDATE_CALL_ARGUMENTS_NO_FORMAL_BINDING"})
        if r["entry"]==anchors["setter"] and r["mnemonic"]=="STORE":
            seeds.extend((r["entry"],x) for x in r["inputs"].split(",") if x)
    dump(out/"trainer_lifecycle.json",{
        "version":"0.2.0","game":game,"elf_sha256":sha(elf),"anchors":anchors,
        "graph_edges":len(edges),"backward_call_slice":backwards,
        "forward_call_slice":forwards,"call_argument_bridges":bridges,
        "local_ssa_slices":slice_ops(rows,seeds),"pcode_files":[{"path":str(p),"sha256":sha(p)} for p in pcode],
        "ui_resources":[{"path":str(p),"sha256":sha(p),"hits":list(ui_hits(elf,p))} for p in resources],
        "limits":["function ownership uses envelopes, not exact bodies",
                  "indirect call targets and Memory SSA are unresolved",
                  "call arguments are not proven callee formal bindings",
                  "UI hashes do not establish callbacks or execution order",
                  "runtime and persistence not observed"]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("plan")
    a.add_argument("--shard-size",type=int,default=500)
    a=sub.add_parser("case")
    a.add_argument("--game",choices=ANCHORS,required=True)
    a.add_argument("--elf",type=Path,required=True)
    a.add_argument("--resource",type=Path,action="append",default=[])
    a.add_argument("--pcode",type=Path,action="append",default=[])
    a.add_argument("--depth",type=int,default=6)
    a.add_argument("--limit",type=int,default=10000)
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    with connect(args.db) as db:
        if args.command=="plan":
            plan(db,args.out,args.shard_size)
        else:
            if args.depth<0 or args.limit<=0:
                p.error("invalid depth/limit")
            case(db,args.out,args.game,args.elf,args.resource,args.pcode,args.depth,args.limit)
    print(args.out)

if __name__=="__main__":
    main()
