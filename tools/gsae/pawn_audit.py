"""Native registration candidates and evidence-constrained trainer audit."""
import argparse
from pathlib import Path
from collections import defaultdict,deque,Counter
from gsae import sha,ELF_SHA,ANCHORS,connect,dump
from object_analysis import verify_part
from relocated_elf import RelocatedElf
from semantic_audit import owner_index,graph_neighborhood
from pawn_vm import decode,native_hash,dispatch_guard

def mapped_cstring(elf,va):
    off=elf.offset(va,1)
    if off is None: return None
    for start,fo,fs,ms,flags in elf.loads:
        if start<=va<start+fs and not(flags&1):
            end=elf.data.find(b"\0",off,min(fo+fs,off+128))
            if end<0: return None
            raw=elf.data[off:end]
            if len(raw)<2 or not all(x==95 or 48<=x<=57 or 65<=x<=90 or 97<=x<=122 for x in raw):
                return None
            return raw.decode("ascii")
    return None

def registry_pairs(elf,ids):
    """Relocation-backed name-pointer/function-pointer pairs. Hash equality
    plus adjacent valid relocated code target is structural evidence only."""
    for va,(typ,val) in sorted(elf.reloc.items()):
        if val is None or va%8 or va+8 not in elf.reloc: continue
        ptr=elf.pointer(va+8+elf.base)
        if not ptr: continue
        name=mapped_cstring(elf,val)
        if not name: continue
        h=native_hash(name)
        if h in ids:
            yield {"name":name,"native_id":h,"name_slot":f"{va+elf.base:08x}",
                   "function_slot":f"{va+8+elf.base:08x}","function":f"{ptr[0]:08x}",
                   "name_relocation":typ,"function_relocation":ptr[1],
                   "evidence":"HASH_MATCH_RELOCATED_NAME_FUNCTION_PAIR"}

def reverse_paths(rev,target,depth=6,cap=5000):
    paths={target:[target]}; q=deque([target]); truncated=False
    while q:
        x=q.popleft()
        if len(paths[x])-1>=depth:
            truncated|=bool(rev[x]-paths.keys()); continue
        for p in sorted(rev[x]):
            if p in paths: continue
            if len(paths)>=cap: truncated=True; continue
            paths[p]=[p]+paths[x]; q.append(p)
    return paths,truncated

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
    scripts=[]; all_ids=set()
    for name in ("init_scr","main_event_0020","main_event_0030"):
        script=decode(rom/"v1.3.2/1/bin/script/amx"/(name+".amx"))
        scripts.append(script)
        all_ids.update(x["native_id_candidate"] for x in script["records"])
    elf=RelocatedElf(elf_path,known)
    pairs=list(registry_pairs(elf,all_ids))
    byid=defaultdict(list)
    for p in pairs: byid[p["native_id"]].append(p)
    dispatch=ANCHORS[game]["dispatch"]; setter=ANCHORS[game]["setter"]
    generator=ANCHORS[game]["generator"]
    selected,cut,fwd,rev=graph_neighborhood(parts,game,{dispatch,setter,generator},set())
    to_dispatch,dcut=reverse_paths(rev,dispatch)
    to_generator,gcut=reverse_paths(rev,generator)
    owner=owner_index(parts,game)
    with connect(db_path) as db:
        # External research provides an address hint, not a verified label.
        register_hints=[]
        for entry in ("0066d970","0076d970"):
            row=db.execute("SELECT entry,name,signature FROM functions WHERE entry=?",(entry,)).fetchone()
            if row:
                refs=db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=? LIMIT 64",(entry,)).fetchall()
                register_hints.append({"entry":row[0],"name":row[1],"signature":row[2],"references":refs,
                                       "evidence":"EXTERNAL_ADDRESS_HINT_ONLY"})
        # Find data/vtable slots holding dispatcher and cross-references to slots.
        slots=[]
        for va,(typ,val) in elf.reloc.items():
            if val is None or val+elf.base!=int(dispatch,16): continue
            gva=va+elf.base
            refs=[]
            for pc,kind in db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=? LIMIT 128",(f"{gva:08x}",)):
                try: owners=sorted(owner(int(pc,16)))
                except (ValueError,TypeError): owners=[]
                refs.append({"pc":pc,"type":kind,"owners":owners})
            slots.append({"slot":f"{gva:08x}","type":typ,"references":refs})
        direct_refs=db.execute("SELECT from_addr,to_addr,ref_type,is_call,is_data FROM references_full WHERE to_addr=?",(dispatch,)).fetchall()
    joined=[]
    for script in scripts:
        for row in script["native_calls"]:
            targets=byid[row["native_id"]]
            if not targets: continue
            joined.append({"script":script["path"],"pc":row["pc"],"native_id":row["native_id"],
                           "reachable_overapprox":row["pc"] in script["reachable_from_entry"],
                           "candidates":[dict(x,dispatch_path=to_dispatch.get(x["function"]),
                                               generator_path=to_generator.get(x["function"])) for x in targets]})
    guard=[dispatch_guard(state,flag) for state in (0,1,2,3,4,5,0xffffffff) for flag in (0,1)]
    dump(out/"amx_disassembly.json",scripts); dump(out/"native_registry_pairs.json",pairs)
    dump(out/"script_native_bindings.json",joined)
    dump(out/"trainer_state_constraints.json",{"dispatch":dispatch,"generator":generator,"setter":setter,
        "local_predicates":guard,"source":"docs/obsidian/SWSH-v1.3.2/28-剑盾训练家ID-双版ELF与Ghidra逐行审计.md",
        "dispatch_incoming_references":direct_refs,"dispatch_relocation_slots":slots,
        "register_hints":register_hints,"direct_dispatch_callers":sorted(rev[dispatch]),
        "direct_generator_callers":sorted(rev[generator]),"direct_setter_callers":sorted(rev[setter]),
        "path_truncated":dcut or gcut,"creation_screen":"UNKNOWN","save_persistence":"UNKNOWN",
        "limits":["finite local state predicate only, no UI-state transition proof",
                  "script CFG reachability overapproximation, no actual VM execution",
                  "registry pairs not proof of amx_Register callsite or runtime dispatch"]})
    dump(out/"summary.json",{"game":game,"source_identity":identity,"elf_sha256":sha(elf_path),
        "scripts":[{"name":Path(s["path"]).name,"instructions":len(s["instructions"]),
                    "native_calls":len(s["native_calls"]),"complete":s["complete_decode"],"errors":len(s["errors"])} for s in scripts],
        "registry_pairs":len(pairs),"matched_import_ids":len({p["native_id"] for p in pairs}),
        "script_native_bindings":len(joined),"dispatch_relocation_slots":len(slots),
        "dispatch_incoming_refs":len(direct_refs),"direct_dispatch_callers":sorted(rev[dispatch]),
        "native_calls_with_direct_generator_path":sum(any(c["generator_path"] for c in r["candidates"]) for r in joined),
        "creation_screen":"UNKNOWN","save_persistence":"UNKNOWN"})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","elf","db","rom","out"): p.add_argument("--"+n,required=True,type=Path)
    p.add_argument("--game",choices=["sword","shield"],required=True)
    a=p.parse_args(); run(a.root,a.game,a.elf,a.db,a.rom,a.out)
if __name__=="__main__": main()
