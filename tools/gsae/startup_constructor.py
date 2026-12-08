"""V0.13: recover upper state-machine vtable/constructor witnesses and scene factory bodies."""
import argparse,json,re,subprocess
from pathlib import Path
from collections import defaultdict,deque
from gsae import sha,ELF_SHA,connect,dump
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges,native_rows,bl_target
from startup_ui_audit import owners
from verify_semantics import address_load,add_imm
DB_HASH={"sword":"a77e2baae0569dd89cfa00dfb9ad00afc3ee8ac6cfd87a581634050341fa23cb","shield":"09b44efe8ed635b265ca8aaef76c1abecfa4fa979882fe57045385e65d1f4164"}

def resolved(elf,gva):
    r=elf.reloc.get(gva-elf.base)
    return r[1]+elf.base if r and r[1] is not None else None

def audit(game,elfpath,dbpath,out):
    if sha(elfpath)!=ELF_SHA[game] or sha(dbpath)!=DB_HASH[game]:raise ValueError("baseline mismatch")
    out.mkdir(parents=True,exist_ok=False)
    with connect(dbpath) as db:
        elf=RelocatedElf(elfpath,[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")])
        ranges=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(elfpath)],capture_output=True,text=True,check=True).stdout,elf.base)
        owner=owners(ranges); reverse=defaultdict(list)
        for va,(typ,val) in elf.reloc.items():
            if val is not None:reverse[val+elf.base].append(va+elf.base)
        def xrefs(addr):
            return [{"pc":pc,"type":kind,"owners":[f"{a:08x}" for a,b in owner(int(pc,16))]} for pc,kind in db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=?",(f"{addr:08x}",)) if re.fullmatch("[0-9a-fA-F]+",pc or "")]
        def data(addr,n):
            off=elf.offset(addr-elf.base,n)
            return elf.data[off:off+n] if off is not None else b""
        def string(addr):
            raw=data(addr,160)
            if not raw:return None
            raw=raw.split(b"\0",1)[0]
            return raw.decode("ascii") if len(raw)>=4 and all(32<=x<127 for x in raw) else None
        slots=reverse[0xd86c60]
        table=[]; seed=set(); address_points=set()
        for slot in slots:
            for a in range(slot-0xb0,slot+0x58,8):
                v=resolved(elf,a); raw=data(a,8)
                rec={"slot":f"{a:08x}","target":f"{v:08x}" if v is not None else None,"raw":raw.hex(),"references":xrefs(a),"pointer_slots":[f"{x:08x}" for x in reverse[a]]}
                for x in [a,*reverse[a]]:
                    for r in xrefs(x):seed.update(r["owners"])
                if reverse[a]:address_points.add(a)
                table.append(rec)
        dump(out/"upper_table.json",table)
        print("UPPER_TABLE",json.dumps(table))
        # Include original factory ranges beyond erroneously noreturn-marked memset.
        roots={0xd88880,0xd88af0,0xd86b60,0xd87fb0,0xd88380,0xd88390,0xd883a0,0x108c400,0x108a910,0x107fb00}
        roots.update(int(x,16) for x in seed)
        # Bounded expansion of direct calls (depth two from constructors/factory).
        q=deque((x,0) for x in sorted(roots)); seen=set(); records=[]; writes=[]
        while q and len(seen)<180:
            entry,depth=q.popleft()
            if entry in seen:continue
            seen.add(entry)
            rr=[(a,b) for a,b in owner(entry) if a==entry and b-a<=0x10000]
            if not rr:continue
            end=rr[0][1]; rows=native_rows(db,entry,end)
            c=db.execute("SELECT status,c FROM decompilation WHERE entry=?",(f"{entry:08x}",)).fetchone()
            direct=[]; literals=[]; register={}
            for addr,h,m,d in rows:
                pc=int(addr,16)
                try:w=int.from_bytes(bytes.fromhex(h),"little")
                except ValueError:continue
                target=bl_target(pc,w)
                if target is not None:
                    direct.append([addr,f"{target:08x}"])
                    if depth<2:q.append((target,depth+1))
                # Local adjacent ADRP + ADD evidence only; records raw sequence.
                a=address_load(w,pc)
                if a is not None:register[a[0]]=(a[1],pc)
                else:
                    a2=add_imm(w)
                    if a2 and a2[1] in register and register[a2[1]][1]==pc-4:
                        dest,src,imm=a2; value=register[src][0]+imm;register[dest]=(value,pc)
                        s=string(value)
                        if s:literals.append({"pc":addr,"address":f"{value:08x}","text":s})
                        if value in address_points or abs(value-0x264d6a8)<0xb0:literals.append({"pc":addr,"table_address":f"{value:08x}"})
                if m.startswith("st") and re.search(r"\[(?:x\d+), #0x68\]",d):
                    writes.append({"entry":f"{entry:08x}","pc":addr,"instruction":d,"window":native_rows(db,max(entry,pc-24),min(end,pc+16))})
            row={"entry":f"{entry:08x}","end":f"{end:08x}","depth":depth,"incoming":xrefs(entry),"direct_calls":direct,"literals":literals,"decompilation":list(c) if c else None,"instructions":rows}
            records.append(row)
            if entry in roots or literals:print("FUNCTION",row["entry"],"end",row["end"],"calls",direct,"literals",literals)
            if entry in roots:print("ROOT_BODY",json.dumps(row))
        dump(out/"constructor_and_scene_bodies.json",records);dump(out/"state68_store_candidates.json",writes)
        for row in writes:print("STATE68_STORE",json.dumps(row))
        summary={"game":game,"upper_slots":[f"{x:08x}" for x in slots],"table_reference_functions":sorted(seed),"functions_examined":len(records),"state68_store_candidates":len(writes),"initial_state":"UNKNOWN","state1_scene":"UNKNOWN","limits":"offset writes and bounded direct-call neighborhoods do not establish object identity or execution order"}
        dump(out/"summary.json",summary);print(json.dumps(summary))
def main():
    p=argparse.ArgumentParser()
    for n in ("elf","db","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True);a=p.parse_args();audit(a.game,a.elf,a.db,a.out)
if __name__=="__main__":main()
