#!/usr/bin/env python3
"""Run existing Ghidra P-code exporter over every planned shard, serially per project."""
import argparse
import csv
import json
import subprocess
from pathlib import Path
from gsae import dump, sha

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--headless",required=True,type=Path)
    p.add_argument("--project-dir",required=True,type=Path)
    p.add_argument("--project",required=True)
    p.add_argument("--game",choices=("sword","shield"),required=True)
    p.add_argument("--plan",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--timeout",type=int,default=7200)
    args=p.parse_args()
    root=args.plan.resolve()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((root/"plan.json").read_text(encoding="utf-8"))
    results=[]
    seen=set()
    scripts=Path(__file__).resolve().parents[1]/"ghidra"
    for shard in manifest["shards"]:
        entries=root/shard["file"]
        if sha(entries)!=shard["sha256"]:
            raise ValueError(f"plan hash mismatch: {entries}")
        expected=set(entries.read_text(encoding="ascii").splitlines())
        if len(expected)!=shard["count"] or seen&expected:
            raise ValueError("duplicate or missing entries")
        seen.update(expected)
        dest=out/entries.stem
        dest.mkdir(exist_ok=False)
        cmd=[str(args.headless.resolve()),str(args.project_dir.resolve()),args.project,
             "-process",args.game+"_main.elf","-noanalysis","-readOnly",
             "-scriptPath",str(scripts),"-postScript","SWSHExportPcodeSSA.java",
             str(entries),str(dest),args.game]
        record={"shard":entries.name,"requested":len(expected)}
        try:
            with (dest/"console.log").open("w",encoding="utf-8") as log:
                proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=args.timeout)
            if proc.returncode:
                raise RuntimeError(f"headless returncode {proc.returncode}")
            status=dest/(args.game+"_function_status.tsv")
            with status.open(encoding="utf-8",newline="") as f:
                rows=list(csv.DictReader(f,delimiter="\t"))
            actual=[r["entry"] for r in rows]
            if len(actual)!=len(expected) or set(actual)!=expected:
                raise ValueError("function status coverage mismatch")
            ok=sum(r["status"]=="OK" for r in rows)
            record.update(status="EXPORTED" if ok==len(rows) else "PARTIAL",
                          decompiled=ok,failed=len(rows)-ok,
                          outputs={x.name:sha(x) for x in dest.glob("*.tsv")})
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as e:
            record.update(status="FAILED",error=str(e))
        results.append(record)
        dump(out/"coverage.json",{"requested":manifest["requested"],"attempted":len(seen),
             "shards":results,"complete":False})
    complete=len(seen)==manifest["requested"] and all(r["status"]=="EXPORTED" for r in results)
    dump(out/"coverage.json",{"requested":manifest["requested"],"attempted":len(seen),
         "shards":results,"complete":complete})
    return 0 if complete else 1

if __name__=="__main__":
    raise SystemExit(main())
