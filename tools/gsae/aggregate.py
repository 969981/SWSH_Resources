#!/usr/bin/env python3
"""Combine all eight partition exports for one edition; no envelope ownership."""
import argparse
import gzip
import json
from collections import defaultdict, Counter, deque
from pathlib import Path
from gsae import tsv, dump
from semantic import bindings

def jsonlines(path):
    with gzip.open(path,"rt",encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)

def traverse(index,root,depth=8,cap=20000):
    seen={root:0}; queue=deque([root]); edges=[]
    truncated=False
    while queue:
        a=queue.popleft()
        if seen[a]>=depth:
            truncated|=bool(index[a]); continue
        for b,edge in index[a]:
            if len(edges)>=cap:
                return {"nodes":seen,"edges":edges,"truncated":True}
            edges.append(edge)
            if b not in seen:
                seen[b]=seen[a]+1; queue.append(b)
    return {"nodes":seen,"edges":edges,"truncated":truncated}

def combine(root,game,out):
    parts=[root/f"GSAE-{game}-{i}" for i in range(8)]
    known=None; seen=set(); formals=defaultdict(list); counts=Counter()
    for i,p in enumerate(parts):
        manifest=json.loads((p/"partition.json").read_text())
        entries=(p/"all_entries.txt").read_text().splitlines()
        chosen=(p/"selected_entries.txt").read_text().splitlines()
        if known is None: known=entries
        if known!=entries or chosen!=entries[i::8] or seen.intersection(chosen):
            raise ValueError("partition inventory mismatch")
        seen.update(chosen)
        s=json.loads((p/"coverage.json").read_text())
        if s["requested"]!=len(chosen) or s["status_rows"]!=len(chosen):
            raise ValueError("incomplete partition")
        counts["requested"]+=s["requested"]; counts["decompiled"]+=s["ok"]
        for r in tsv(p/"entries-00000"/f"{game}_ssa_varnodes.tsv.gz"):
            if r.get("formal_slot","")!="" and r["is_input"]=="true":
                formals[(r["entry"],int(r["formal_slot"]))].append(r["var_id"])
    if seen!=set(known): raise ValueError("global coverage gap")
    out.mkdir(parents=True,exist_ok=False)
    reverse=defaultdict(list); forward=defaultdict(list)
    entryset=set(known)
    def emit(edge):
        a,b=edge["entry"],edge["target"]
        reverse[b].append((a,edge)); forward[a].append((b,edge))
        e.write(json.dumps(edge)+"\n")
    with (out/"exact_graph.jsonl").open("w",encoding="utf-8") as e,(out/"formal_bindings.jsonl").open("w",encoding="utf-8") as f:
        for p in parts:
            for r in tsv(p/"entries-00000"/f"{game}_native_calls.tsv.gz"):
                if r["target"] not in entryset: continue
                if r["mnemonic"]=="bl": kind="DIRECT_NATIVE"
                elif r["mnemonic"]=="b" and r["entry"]!=r["target"]: kind="TAIL_CANDIDATE"
                elif r["mnemonic"] in ("blr","br","blraa","blrab"): kind="INDIRECT_REFERENCE_CANDIDATE"
                else: continue
                emit(dict(r,kind=kind,ownership="GHIDRA_EXACT_BODY")); counts[kind]+=1
            for call in jsonlines(p/"semantic"/"semantic_calls.jsonl.gz"):
                if call["kind"]=="CALLIND":
                    counts["indirect_ssa_sites"]+=1
                    for target in call["targets"]:
                        emit({"entry":call["entry"],"pc":call["pc"],"target":target,
                              "kind":"SSA_INDIRECT_CANDIDATE","ownership":"GHIDRA_PCODE"})
                        counts["indirect_candidates"]+=1
                if "args" in call:
                    for row in bindings(call,formals):
                        f.write(json.dumps(row)+"\n"); counts["formal_bindings"]+=1
    dispatch="00d87d80"
    setter="01524cf0" if game=="sword" else "01524d20"
    dump(out/"trainer_graph.json",{"game":game,"counts":dict(counts),
        "all_entries_accounted":True,"all_decompiled":counts["requested"]==counts["decompiled"],
        "dispatch_callers":traverse(reverse,dispatch),"setter_callers":traverse(reverse,setter),
        "dispatch_callees":traverse(forward,dispatch),
        "limits":["Ghidra exact recovered bodies, not original source boundaries",
                  "tail and indirect edges are candidates","parameter slot mapping is decompiler inferred",
                  "no UI order or persistence proven"]})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args(); combine(a.root,a.game,a.out)
if __name__=="__main__":
    main()
