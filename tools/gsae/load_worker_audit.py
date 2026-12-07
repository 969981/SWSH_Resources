"""V0.11: FDE-backed missing function audit and nested load-worker relocation evidence."""
import argparse
import re
import subprocess
from pathlib import Path
from gsae import sha, ELF_SHA, connect, dump
from relocated_elf import RelocatedElf
from state_audit import refs

CALLS=(0xd86cb8,0xd86e7c,0xd87194)
def bl_target(pc,word):
    if word&0xfc000000!=0x94000000: return None
    imm=word&0x3ffffff
    if imm&0x2000000: imm-=0x4000000
    return pc+(imm<<2)

def fde_ranges(text,base):
    return sorted({(int(m[1],16)+base,int(m[2],16)+base)
        for m in re.finditer(r"\bFDE\b[^\n]*\bpc=([0-9a-fA-F]+)\.\.([0-9a-fA-F]+)",text)
        if int(m[2],16)>int(m[1],16)})

def relative32(addr,value):
    return addr+(value-(1<<32) if value&(1<<31) else value)

def resolved(elf,gva):
    rec=elf.reloc.get(gva-elf.base)
    if rec and rec[1] is not None: return rec[1]+elf.base
    return None

def native_rows(db,lo,hi):
    return [list(r) for r in db.execute(
        "SELECT addr,bytes_hex,mnemonic,display_text FROM instructions WHERE addr>=? AND addr<? ORDER BY addr",
        (f"{lo:08x}",f"{hi:08x}"))]

def run(game,elf_path,db_path,out):
    if sha(elf_path)!=ELF_SHA[game]: raise ValueError("wrong ELF")
    expected_db={"sword":"a77e2baae0569dd89cfa00dfb9ad00afc3ee8ac6cfd87a581634050341fa23cb","shield":"09b44efe8ed635b265ca8aaef76c1abecfa4fa979882fe57045385e65d1f4164"}
    if sha(db_path)!=expected_db[game]: raise ValueError("wrong baseline SQLite")
    out.mkdir(parents=True,exist_ok=False)
    with connect(db_path) as db:
        known=[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")]
        elf=RelocatedElf(elf_path,known)
        frames=subprocess.run(["readelf","--debug-dump=frames",str(elf_path)],capture_output=True,text=True,check=True)
        ranges=fde_ranges(frames.stdout,elf.base)
        def owner(pc): return {f"{a:08x}" for a,b in ranges if a<=pc<b}
        evidence=[]
        for pc in CALLS:
            rows=native_rows(db,pc-16,pc+20)
            at=next((r for r in rows if int(r[0],16)==pc),None)
            off=elf.offset(pc-elf.base,4)
            raw=elf.data[off:off+4] if off is not None else b""
            target=bl_target(pc,int.from_bytes(raw,"little")) if len(raw)==4 else None
            fdes=[(a,b) for a,b in ranges if a<=pc<b]
            row={"pc":f"{pc:08x}","raw":raw.hex(),"db_matches":bool(at and at[1].lower()==raw.hex()),
                 "target":f"{target:08x}" if target is not None else None,"fde_ranges":[[f"{a:08x}",f"{b:08x}"] for a,b in fdes],
                 "window":rows}
            for a,b in fdes:
                if b-a>0x20000: continue
                key=f"{a:08x}"
                body=native_rows(db,a,b)
                # List all actual branch-with-link targets, independent of Ghidra function bodies.
                direct=[]
                for addr,h,mn,display in body:
                    try: t=bl_target(int(addr,16),int.from_bytes(bytes.fromhex(h),"little"))
                    except ValueError: continue
                    if t is not None: direct.append([addr,f"{t:08x}",display])
                entry=db.execute("SELECT entry,name,min_addr,max_addr FROM functions WHERE entry=?",(key,)).fetchone()
                c=db.execute("SELECT status,c FROM decompilation WHERE entry=?",(key,)).fetchone()
                dump(out/f"fde_{key}.json",{"range":[key,f"{b:08x}"],"instructions":body,"direct_calls":direct,
                    "ghidra_function":list(entry) if entry else None,"decompilation":list(c) if c else None,
                    "incoming":refs(db,key,owner)})
                row.setdefault("body_files",[]).append(f"fde_{key}.json")
            evidence.append(row); print("CALL_AUDIT",row)
        # Actual native state-machine jump table: the upper function reads
        # this+0x68, checks <=17, then LDRSW from table+index*4.
        table=0x0215ff04
        prelude=native_rows(db,0xd86c84,0xd86cb0)
        # Require the independently reviewed dispatch instructions in both editions.
        required={"00d86c84":"288f46b8","00d86c88":"1f450071","00d86c90":"c99e00b0","00d86c94":"29113c91","00d86c9c":"2879a8b8","00d86ca0":"0801098b","00d86cac":"00011fd6"}
        if not all(any(x[0]==a and x[1]==w for x in prelude) for a,w in required.items()):
            raise ValueError("state-machine prelude mismatch")
        cases=[]
        for state in range(18):
            addr=table+state*4; off=elf.offset(addr-elf.base,4)
            if off is None: raise ValueError("jump table unmapped")
            raw=elf.data[off:off+4]; target=relative32(table,int.from_bytes(raw,"little"))
            cases.append({"state":state,"slot":f"{addr:08x}","raw":raw.hex(),
                          "target":f"{target:08x}","inside_fde":0xd86c60<=target<0xd87d74,
                          "first_instructions":native_rows(db,target,target+24)})
        dump(out/"upper_state_jump_table.json",{"base":f"{table:08x}","cases":cases})
        print("STATE_CASES",[(x["state"],x["target"],x["inside_fde"]) for x in cases])
        # Resolve local relocation pointers even when the target is missing from the Ghidra function catalog.
        # These slot addresses are independently established for Sword only.
        tables={}
        if game=="sword":
            for label,slot in (("outer_worker",0x272aeb0),("hashdb_worker",0x272aeb8),("thread_entry",0x2715310)):
                base=resolved(elf,slot); record={"slot":f"{slot:08x}","target":f"{base:08x}" if base else None,"entries":[]}
                if base:
                    for off in ([0] if label=="thread_entry" else range(0,0xc0,8)):
                        a=base+off
                        t=base if label=="thread_entry" else resolved(elf,a)
                        if t is None: continue
                        executable=any(v<=t-elf.base<v+fs and fl&1 for v,fo,fs,ms,fl in elf.loads)
                        if not executable: continue
                        key=f"{t:08x}"
                        c=db.execute("SELECT status,c FROM decompilation WHERE entry=?",(key,)).fetchone()
                        matches=[(x,y) for x,y in ranges if x<=t<y]
                        limit=next((y for x,y in matches if x==t),t+0x100)
                        body=native_rows(db,t,min(limit,t+0x10000))
                        result={"table_offset":off,"slot":f"{a:08x}","target":key,
                                "fde":[[f"{x:08x}",f"{y:08x}"] for x,y in matches],
                                "decompilation":list(c) if c else None,"instructions":body}
                        record["entries"].append(result)
                        print("WORKER_TARGET",label,hex(off),key,"FDE",result["fde"])
                        if c: print("WORKER_C",key,(c[1] or "")[:20000])
                tables[label]=record
        dump(out/"worker_relocation_targets.json",tables)
        dump(out/"dispatch_fde_audit.json",evidence)
    dump(out/"summary.json",{"game":game,"elf_sha256":sha(elf_path),"sqlite_sha256":sha(db_path),
        "fde_ranges":len(ranges),"verified_bl":sum(x["db_matches"] and x["target"]=="00d87d80" for x in evidence),
        "calls_with_fde":sum(bool(x["fde_ranges"]) for x in evidence),
        "worker_targets":{k:len(v["entries"]) for k,v in tables.items()},
        "creation_screen":"UNKNOWN","save_persistence":"UNKNOWN"})

def merge_result(a,b,version):
    """Exact local signed-max rule, conditioned on subloads completing."""
    first=3 if a==2 and version<3 else a
    second=2 if b==4 else b
    return max(0,first,second)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("elf","db","out"): p.add_argument("--"+n,required=True,type=Path)
    p.add_argument("--game",choices=["sword","shield"],required=True)
    a=p.parse_args(); run(a.game,a.elf,a.db,a.out)
if __name__=="__main__": main()
