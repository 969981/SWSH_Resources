"""V0.10 targeted evidence: dispatcher references, loader result writes, full AMX inventory."""
import argparse
import json
import gzip
import re
import sqlite3
from collections import Counter,defaultdict
from pathlib import Path
from gsae import sha, ELF_SHA, ANCHORS, connect, dump, tsv
from object_analysis import verify_part, functions
from semantic_audit import owner_index
from relocated_elf import RelocatedElf
from pawn_vm import decode
from pawn_audit import registry_pairs
from joint import paths

def refs(db,target,owner):
    results=[]
    for row in db.execute("SELECT from_addr,to_addr,ref_type,op_index,is_call,is_jump,is_data,is_read,is_write FROM references_full WHERE to_addr=? ORDER BY from_addr,id",(target,)):
        pc=row[0]
        try: n=int(pc,16); owners=sorted(owner(n))
        except (ValueError,TypeError): n=None; owners=[]
        window=[]
        if n is not None:
            window=[list(r) for r in db.execute("SELECT addr,bytes_hex,mnemonic,display_text FROM instructions WHERE addr BETWEEN ? AND ? ORDER BY addr",(f"{max(0,n-16):08x}",f"{n+16:08x}"))]
        data=db.execute("SELECT addr,byte_length,datatype,preview FROM defined_data WHERE addr=?",(pc,)).fetchone()
        results.append({"ref":list(row),"owners":owners,"instruction_window":window,"defined_data":list(data) if data else None})
    return results

def worker_tables(elf,db,owner,gva):
    rows=[]
    for delta in range(0,0xc0,8):
        slot=gva+delta; va=slot-elf.base
        rec=elf.reloc.get(va)
        p=elf.pointer(slot)
        off=elf.offset(va,8)
        raw=int.from_bytes(elf.data[off:off+8],"little") if off is not None else None
        rows.append({"slot":f"{slot:08x}","offset":delta,"relocation":rec,"raw":raw,
                     "target":f"{p[0]:08x}" if p else None,"references":refs(db,f"{slot:08x}",owner)})
    return rows

def field_writes(ops,meta,entry):
    defs={r["output_var"]:r for r in ops if r["output_var"]}
    for r in ops:
        a=r["inputs"].split(",")
        if r["mnemonic"]!="STORE" or len(a)!=3: continue
        # Candidate offsets only; many unrelated classes have offset 0x350.
        addr=paths(a[1],defs,meta)
        selected=[p for p in addr if p[2] and p[2][-1]==("ADD",0x350)]
        if selected:
            yield {"entry":entry,"pc":r["pc"],"address_paths":selected,
                   "value_paths":sorted(paths(a[2],defs,meta)),
                   "evidence":"CANDIDATE_FIELD_OFFSET_NOT_OBJECT_IDENTITY"}

def scan_scripts(rom,out,elf,db,owner):
    scripts=sorted((rom/"v1.3.2/1/bin/script/amx").glob("*.amx"))
    if not scripts: raise ValueError("no AMX input")
    counts=Counter(); inventory=[]; ids=set(); calls=Counter()
    with gzip.open(out/"amx_all.jsonl.gz","wt",encoding="utf-8") as f:
        for p in scripts:
            counts["files"]+=1
            try:
                r=decode(p)
                counts["complete_decode"]+=bool(r["complete_decode"])
                counts["zero_errors"]+=not bool(r["errors"])
                counts["instructions"]+=len(r["instructions"])
                counts["native_calls"]+=len(r["native_calls"])
                ids.update(x["native_id_candidate"] for x in r["records"])
                calls.update(x["native_id"] for x in r["native_calls"])
                record={"name":p.name,"sha256":r["sha256"],"complete":r["complete_decode"],
                        "errors":r["errors"],"instructions":len(r["instructions"]),"native_calls":len(r["native_calls"])}
                f.write(json.dumps(r)+"\n")
            except (ValueError,AssertionError,IndexError,KeyError,OverflowError) as e:
                counts["exceptions"]+=1; record={"name":p.name,"sha256":sha(p),"error":str(e)}
            inventory.append(record)
    pairs=list(registry_pairs(elf,ids))
    for pair in pairs:
        pair["native_call_count"]=calls[pair["native_id"]]
        pair["name_slot_refs"]=refs(db,pair["name_slot"],owner)
        pair["function_slot_refs"]=refs(db,pair["function_slot"],owner)
    counts["distinct_import_ids"]=len(ids)
    counts["registry_pair_candidates"]=len(pairs)
    counts["matched_ids"]=len({p["native_id"] for p in pairs})
    counts["matched_call_sites"]=sum(calls[i] for i in {p["native_id"] for p in pairs})
    dump(out/"amx_inventory.json",inventory); dump(out/"native_registry_candidates.json",pairs)
    return dict(counts)

def run(root,game,elf_path,db_path,rom,out):
    if sha(elf_path)!=ELF_SHA[game]: raise ValueError("wrong ELF")
    parts=[]; known=None; identity=None
    for i in range(8):
        p=root/f"GSAE-{game}-{i}"; entries,cov,m=verify_part(p,game,i)
        ids=(m["sqlite_sha256"],m["project_sha256"])
        if known is None: known=entries; identity=ids
        if known!=entries or ids!=identity: raise ValueError("source mismatch")
        parts.append(p)
    if sha(db_path)!=identity[0]: raise ValueError("wrong DB")
    out.mkdir(parents=True,exist_ok=False)
    elf=RelocatedElf(elf_path,known); owner=owner_index(parts,game)
    target=ANCHORS[game]["dispatch"]
    # Sword worker addresses recovered directly from prior C. Shield must
    # independently establish corresponding function addresses before using them.
    known_worker={"0153d5a0","0153d060","01560720","01560770","01560780","015607a0","015607c0","01560800","01560d50","006d0560"} if game=="sword" else set()
    with connect(db_path) as db:
        incoming=refs(db,target,owner)
        # Direct raw pointer occurrences can include non-relocated tables.
        raw=[]
        for value in {int(target,16),int(target,16)-elf.base}:
            pat=value.to_bytes(8,"little"); pos=0
            while True:
                pos=elf.data.find(pat,pos)
                if pos<0: break
                for va,off,fs,ms,flags in elf.loads:
                    if off<=pos and pos+8<=off+fs and not(flags&1):
                        gva=f"{va+pos-off+elf.base:08x}"
                        raw.append({"slot":gva,"file_offset":pos,"value":value,"references":refs(db,gva,owner)})
                pos+=1
        dump(out/"dispatch_xrefs.json",{"target":target,"incoming":incoming,"raw_pointer_literals":raw})
        worker=[]
        if game=="sword":
            # PTR_DAT_0272aeb0 is a recovered pointer variable, not necessarily
            # the table itself. Resolve the relocation/raw target first.
            slot=0x0272aeb0; rec=elf.reloc.get(slot-elf.base)
            off=elf.offset(slot-elf.base,8)
            value=rec[1]+elf.base if rec and rec[1] is not None else None
            if value is None and off is not None:
                v=int.from_bytes(elf.data[off:off+8],"little")
                if elf.offset(v,8) is not None: value=v+elf.base
            worker=worker_tables(elf,db,owner,value) if value else []
            known_worker.update(x["target"] for x in worker if x["target"])
            dump(out/"worker_table.json",{"pointer_slot":f"{slot:08x}","relocation":rec,"table_address":value,"rows":worker})
        owners={o for x in incoming for o in x["owners"]}
        focus=known_worker|owners|{target,ANCHORS[game]["generator"],ANCHORS[game]["setter"]}
        source={}
        for entry in sorted(focus):
            r=db.execute("SELECT status,c FROM decompilation WHERE entry=?",(entry,)).fetchone()
            if r: source[entry]={"status":r[0],"c":r[1],"incoming":refs(db,entry,owner)}
        dump(out/"focused_decompilation.json",source)
        # Print precise xrefs for durable CI log, not only counts.
        for x in incoming: print("DISPATCH_XREF",json.dumps(x,ensure_ascii=False))
        for row in worker:
            if row["target"]: print("WORKER_SLOT",json.dumps({k:v for k,v in row.items() if k!="references"}))
        for entry,row in source.items():
            c=row["c"] or ""
            if entry in known_worker:
                print("WORKER_C",entry,c[:16000])
        scripts=scan_scripts(rom,out,elf,db,owner)
    candidates=[]
    for part in parts:
        for entry,ops,meta,edges in functions(part,game):
            if entry in focus:
                candidates.extend(field_writes(ops,meta,entry))
    dump(out/"worker_result_store_candidates.json",candidates)
    for row in candidates: print("RESULT_STORE",json.dumps(row))
    summary={"game":game,"source_identity":identity,"dispatch_incoming":len(incoming),
             "dispatch_ref_types":dict(Counter(x["ref"][2] for x in incoming)),
             "dispatch_raw_pointer_hits":len(raw),"worker_table_targets":sum(bool(x["target"]) for x in worker),
             "focus_functions":len(focus),"result_store_candidates":len(candidates),"amx":scripts,
             "creation_screen":"UNKNOWN","save_persistence":"UNKNOWN",
             "limits":["Sword worker anchors only, Shield correspondence pending",
                       "offset candidates not proof of worker identity",
                       "AMX linear decode/CFG only, no complete symbolic interpreter",
                       "native pairs are candidates; no runtime registration or state-machine proof"]}
    dump(out/"summary.json",summary)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","elf","db","rom","out"): p.add_argument("--"+n,required=True,type=Path)
    p.add_argument("--game",choices=["sword","shield"],required=True)
    a=p.parse_args(); run(a.root,a.game,a.elf,a.db,a.rom,a.out)
if __name__=="__main__": main()
