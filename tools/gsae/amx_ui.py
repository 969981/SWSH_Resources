"""AMX import-table and UI resource evidence (no guessed opcode decoder)."""
import struct
import json
from pathlib import Path
from collections import defaultdict
from gsae import sha

def amx_imports(path):
    data=Path(path).read_bytes()
    if len(data)<60: raise ValueError("short AMX")
    size,magic,fv,av,flags,defs=struct.unpack_from("<IHBBHH",data)
    cod,dat,hea,stp,cip,pub,nat,lib,pv,tags,names=struct.unpack_from("<11I",data,12)
    if magic!=0xf1e1 or defs!=12 or size!=len(data) or not (60<=pub<=nat<=lib<=pv<=tags<=names<=cod<=len(data)) or (lib-nat)%12:
        raise ValueError("unsupported AMX layout")
    records=[]
    for off in range(nat,lib,12):
        a,b,h=struct.unpack_from("<III",data,off)
        records.append({"index":len(records),"file_offset":off,"words":[f"{v:08x}" for v in (a,b,h)],
                        "native_id_candidate":f"{h:08x}"})
    return {"path":str(path),"sha256":sha(Path(path)),"size":size,"magic":f"{magic:04x}",
            "file_version":fv,"amx_version":av,"flags":flags,"code_offset":cod,"native_start":nat,
            "native_end":lib,"record_size":defs,"records":records,
            "evidence":"PARSED_12_BYTE_IMPORT_RECORDS; identifier semantics unverified"}

def locations(elf,pattern):
    pos=0
    while True:
        pos=elf.data.find(pattern,pos)
        if pos<0: break
        for va,off,fs,ms,flags in elf.loads:
            if off<=pos and pos+len(pattern)<=off+fs:
                yield (pos,va+pos-off+elf.base)
        pos+=1

def references(db,gva,cap=32):
    return [dict(pc=r[0],type=r[1],is_data=r[2]) for r in db.execute(
        "SELECT from_addr,ref_type,is_data FROM references_full WHERE to_addr=? LIMIT ?",
        (f"{gva:08x}",cap))]

def ui_evidence(db,elf,resources):
    rows=[]
    for p in resources:
        for r in json.loads(p.read_text(encoding="utf-8")):
            h=int(r["hash"],16)
            hits=[]
            for label,pattern in [("HASH_LE64",h.to_bytes(8,"little")),("NAME_ASCII",r["name"].encode())]:
                for off,gva in locations(elf,pattern):
                    hits.append({"kind":label,"file_offset":off,"gva":f"{gva:08x}","references":references(db,gva)})
            rows.append({"resource":str(p),"resource_sha256":sha(p),"message":r["name"],
                         "hash":r["hash"],"hits":hits,"evidence":"CANDIDATE_LITERAL_OR_NAME_REFERENCE"})
    return rows

def native_candidates(db,elf,scripts):
    ids=defaultdict(list)
    for s in scripts:
        for r in s["records"]:
            h=int(r["native_id_candidate"],16)
            if h: ids[h].append({"script":s["path"],"index":r["index"]})
    # Search 32-bit identifiers only in mapped data; a single hit is a
    # collision-prone candidate. Require nearby relocated known function
    # pointer for registry candidate, not a guessed API name.
    out=[]
    for h,imports in sorted(ids.items()):
        hits=[]
        for off,gva in locations(elf,h.to_bytes(4,"little")):
            va=gva-elf.base
            seg=next((s for s in elf.loads if s[0]<=va< s[0]+s[2]),None)
            if not seg or seg[4]&1: continue
            neighbors=[]
            for delta in (-16,-8,4,8,12,16):
                if (gva+delta)%8: continue
                if va+delta not in elf.reloc: continue
                ptr=elf.pointer(gva+delta)
                if ptr:
                    neighbors.append({"offset":delta,"function":f"{ptr[0]:08x}","source":ptr[1]})
            if neighbors:
                hits.append({"file_offset":off,"gva":f"{gva:08x}","nearby_function_pointers":neighbors,
                             "references":references(db,gva)})
        if hits:
            out.append({"id":f"{h:08x}","imports":imports,"hits":hits,
                        "evidence":"CANDIDATE_32BIT_ID_NEAR_RELOCATED_FUNCTION_POINTER"})
    return out
