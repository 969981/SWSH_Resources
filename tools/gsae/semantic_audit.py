#!/usr/bin/env python3
"""V0.8 evidence audit using verified V0.3 artifacts, no reliance on V0.7 completion."""
import argparse
import bisect
import json
import sqlite3
from collections import defaultdict,deque,Counter
from pathlib import Path
from gsae import sha,ELF_SHA,ANCHORS,connect,dump,tsv
from object_analysis import verify_part,functions,call_index
from fields import analyze_fields
from joint import edges_for, mnode
from relocated_elf import RelocatedElf
from verify_semantics import address_load,add_imm,witness,balanced_slice
from amx_ui import amx_imports,ui_evidence,native_candidates,references

def raw_word(raw):
    try:
        b=bytes.fromhex(raw)
        return int.from_bytes(b,"little") if len(b)==4 else None
    except (ValueError,TypeError): return None

def owner_index(parts,game):
    ranges=[]
    for p in parts:
        for r in tsv(p/"entries-00000"/f"{game}_body_ranges.tsv.gz"):
            ranges.append((int(r["start"],16),int(r["stop"],16),r["entry"]))
    ranges.sort()
    starts=[a for a,b,e in ranges]; ends=[]
    for a,b,e in ranges: ends.append(max(b,ends[-1] if ends else b))
    def owner(pc):
        result=set(); i=bisect.bisect_right(starts,pc)-1
        while i>=0 and ends[i]>=pc:
            a,b,e=ranges[i]
            if a<=pc<=b: result.add(e)
            i-=1
        return result
    return owner

def native_scan(db,elf,owner):
    # Search all decoded ADR/ADRP instructions whose computed address lies
    # on a page with a relocation-backed function pointer. Verify exact body
    # ownership, contiguous bytes, no known branch into the middle.
    pages={((va+elf.base)&~0xfff) for va in elf.reloc if elf.pointer(va+elf.base)}
    counts=Counter(); hits=[]
    def word_at(pc):
        row=db.execute("SELECT bytes_hex FROM instructions WHERE addr=?",(f"{pc:08x}",)).fetchone()
        return raw_word(row[0]) if row else None
    for a,b in db.execute("SELECT addr,bytes_hex FROM instructions WHERE lower(mnemonic) IN ('adr','adrp')"):
        pc=int(a,16); w=raw_word(b)
        if w is None: continue
        start=address_load(w,pc)
        if start is None or start[1]&~0xfff not in pages: continue
        counts["address_page_candidates"]+=1
        w1=word_at(pc+4)
        if w1 is None: continue
        rows=[(pc,w),(pc+4,w1)]
        for n in (2,3):
            if n==3:
                w2=word_at(pc+8)
                if w2 is None: continue
                rows.append((pc+8,w2))
            hit=witness(rows,elf)
            if not hit: continue
            owners=[owner(p) for p,_ in rows]
            if len(owners[0])!=1 or any(x!=owners[0] for x in owners): continue
            # No known direct jump or call into the middle of the sequence.
            if any(db.execute("SELECT 1 FROM references_full WHERE to_addr=? AND (is_jump=1 OR is_call=1) LIMIT 1",
                              (f"{p:08x}",)).fetchone() for p,_ in rows[1:]): continue
            hit.update(entry=next(iter(owners[0])),evidence="NATIVE_CONTIGUOUS_ADDRESS_STORE_CANDIDATE")
            hits.append(hit); counts["native_store_witnesses"]+=1
            break
    return hits,dict(counts)

def graph_neighborhood(parts,game,anchors,extra,limit=2400):
    forward=defaultdict(set); reverse=defaultdict(set)
    for p in parts:
        for r in tsv(p/"entries-00000"/f"{game}_native_calls.tsv.gz"):
            if r["mnemonic"]!="bl" or not r["target"]: continue
            forward[r["entry"]].add(r["target"]); reverse[r["target"]].add(r["entry"])
    seeds=set(anchors)|set(extra)
    visited=set(seeds); todo=deque((x,0) for x in sorted(seeds))
    truncated=False
    while todo:
        x,d=todo.popleft()
        if d>=2: continue
        for y in sorted(forward[x]|reverse[x]):
            if y in visited: continue
            if len(visited)>=limit: truncated=True; break
            visited.add(y); todo.append((y,d+1))
    return visited,truncated,forward,reverse

def run(root,game,elf_path,db_path,rom,out):
    if sha(elf_path)!=ELF_SHA[game]: raise ValueError("wrong ELF")
    parts=[]; known=None; identity=None
    for i in range(8):
        p=root/f"GSAE-{game}-{i}"; entries,cov,m=verify_part(p,game,i)
        ids=(m["sqlite_sha256"],m["project_sha256"])
        if known is None: known=entries; identity=ids
        if known!=entries or identity!=ids: raise ValueError("mixed source")
        parts.append(p)
    if sha(db_path)!=identity[0]: raise ValueError("wrong SQLite")
    out.mkdir(parents=True,exist_ok=False)
    elf=RelocatedElf(elf_path,known); owner=owner_index(parts,game)
    with connect(db_path) as db:
        hits,scan=native_scan(db,elf,owner)
        resources=[rom/"Unpack/v1.3.2/parsed/bin/message/Simp_Chinese/common"/f"{x}.tbl.json"
                   for x in ("player_select","language_select")]
        scripts=[amx_imports(rom/"v1.3.2/1/bin/script/amx"/f"{x}.amx")
                 for x in ("init_scr","main_event_0020","main_event_0030")]
        ui=ui_evidence(db,elf,resources); native=native_candidates(db,elf,scripts)
        # Pointer run xrefs independently of store witness.
        table_refs=[]
        for va in sorted(elf.reloc):
            gva=va+elf.base
            if not elf.pointer(gva) or elf.pointer(gva-8): continue
            slots=elf.table(gva)
            if not slots: continue
            refs=references(db,gva)
            if refs:
                table_refs.append({"table":f"{gva:08x}","references":refs,"slots":slots})
    dump(out/"native_vptr_witnesses.json",hits)
    dump(out/"pointer_table_xrefs.json",table_refs)
    dump(out/"amx_imports.json",scripts); dump(out/"native_registry_candidates.json",native)
    dump(out/"ui_message_evidence.json",ui)
    anchors=set(ANCHORS[game].values())
    setter=ANCHORS[game]["setter"]; getter="01524d00" if game=="sword" else "01524d30"
    anchors.add(getter)
    ui_functions=set()
    for row in ui:
        for hit in row["hits"]:
            for ref in hit["references"]:
                try: ui_functions.update(owner(int(ref["pc"],16)))
                except (TypeError,ValueError): pass
    selected,cut,fwd,rev=graph_neighborhood(parts,game,anchors,ui_functions)
    graph=sqlite3.connect(out/"focused_graph.sqlite")
    graph.execute("CREATE TABLE edges(src TEXT,dst TEXT,kind TEXT,entry TEXT,pc TEXT,ctx TEXT)")
    seeds=[]; processed=set()
    for p in parts:
        calls=call_index(p)
        for entry,ops,meta,cfg in functions(p,game):
            if entry not in selected: continue
            origin,memory=analyze_fields(ops,cfg,meta,calls,{}, {})
            graph.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)",edges_for(entry,ops,meta,memory,calls))
            processed.add(entry)
            if entry==setter:
                for r in ops:
                    a=r["inputs"].split(",")
                    if r["mnemonic"]=="STORE" and len(a)==3 and ("formal","0",256) in origin.get(a[1]):
                        from objects import size_of,op_id
                        if size_of(meta,a[2])==4: seeds.append(mnode(entry,op_id(r)))
        graph.commit()
    graph.executescript("CREATE INDEX src_idx ON edges(src); CREATE INDEX dst_idx ON edges(dst);")
    slices={"setter_reverse":balanced_slice(graph,seeds,True),
            "setter_parameter_reverse":balanced_slice(graph,[f"formal:{setter}:1"],True),
            "getter_forward":balanced_slice(graph,[f"return:{getter}:0"],False)}
    graph.close()
    dump(out/"trainer_semantic_audit.json",{"anchors":sorted(anchors),"setter_seeds":seeds,
        "direct_dispatch_callers":sorted(rev[ANCHORS[game]["dispatch"]]),
        "direct_setter_callers":sorted(rev[setter]),"ui_reference_functions":sorted(ui_functions),
        "selected_functions":len(selected),"processed_functions":len(processed),"neighborhood_truncated":cut,
        "slices":slices,"creation_screen":"UNKNOWN","save_persistence":"UNKNOWN",
        "limitations":["bounded neighborhood; balanced tracked frames with open seed boundary",
                       "AMX import records only; no opcode or registration proof",
                       "native address-store witnesses are candidates, not C++ type proof"]})
    dump(out/"summary.json",{"game":game,"source_identity":identity,"elf_sha256":sha(elf_path),
        "native_scan":scan,"pointer_tables_with_xrefs":len(table_refs),
        "amx_records":sum(len(x["records"]) for x in scripts),"amx_registry_id_candidates":len(native),
        "ui_messages":len(ui),"ui_messages_with_literal_hits":sum(bool(x["hits"]) for x in ui),
        "ui_reference_functions":len(ui_functions),"selected_functions":len(selected),
        "processed_functions":len(processed),"setter_seeds":len(seeds),
        "dispatch_direct_callers":sorted(rev[ANCHORS[game]["dispatch"]]),
        "setter_direct_callers":sorted(rev[setter]),
        "balanced_slice_states":{k:v["states"] for k,v in slices.items()},
        "blocked_context_edges":{k:v["blocked"] for k,v in slices.items()},
        "creation_screen":"UNKNOWN","save_persistence":"UNKNOWN"})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","elf","db","rom","out"): p.add_argument("--"+n,required=True,type=Path)
    p.add_argument("--game",choices=["sword","shield"],required=True)
    a=p.parse_args(); run(a.root,a.game,a.elf,a.db,a.rom,a.out)
if __name__=="__main__": main()
