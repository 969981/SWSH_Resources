"""V0.17 exact flag name and native/AMX reference audit."""
import argparse,struct,json,subprocess
from pathlib import Path
from collections import Counter
from gsae import sha,ELF_SHA,connect,dump
from startup_constructor import DB_HASH
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges
from startup_ui_audit import owners
from id_persistence_audit import branch
from pawn_vm import expand

KEY=0x7b290bcb4a8185b7
NAME="FSYS_GAME_CLEAR_RIGHT_AFTER"
MASK=(1<<64)-1
def flag_hash(s):
    h=0xcbf29ce484222645
    for b in s.encode("ascii"):h=((h^b)*0x100000001b3)&MASK
    return h

def wide_move(w):
    if w&0xff800000 not in (0xd2800000,0xf2800000,0x92800000):return None
    return (w&0xff800000,w&31,((w>>21)&3)*16,(w>>5)&65535)

def candidate_sequences(words,limit=24):
    for i,w in enumerate(words):
        a=wide_move(w)
        if not a or a[0]==0xf2800000 or a[1]==31:continue
        op,r,sh,imm=a
        value=(imm<<sh) if op==0xd2800000 else (~(imm<<sh)&MASK)
        # Only starts that match a halfword of target.
        if (value>>sh)&65535!=(KEY>>sh)&65535:continue
        used=[i]
        for j in range(i+1,min(i+limit+1,len(words))):
            b=wide_move(words[j])
            if not b or b[1]!=r:continue
            if b[0]!=0xf2800000:break
            _,_,s,k=b
            value=(value&~(65535<<s))|(k<<s);used.append(j)
            if value==KEY:
                yield i,j,r,used[:];break

def request_model(flag,load):
    return 1 if flag or load in (2,3) else 0

def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser()
    for n in ("elf","db","rom","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True);a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game] or sha(a.db)!=DB_HASH[a.game]:raise ValueError("baseline mismatch")
    parsed=a.rom/"Unpack/v1.3.2/parsed/bin/flagwork/system_flags.tbl.json"
    raw=a.rom/"v1.3.2/1/bin/flagwork/system_flags.tbl"
    rows=json.loads(parsed.read_text())
    match=[r for r in rows if int(r["hash"],16)==KEY]
    if len(match)!=1 or match[0]["name"]!=NAME or flag_hash(NAME)!=KEY:raise ValueError("flag mapping mismatch")
    blob=raw.read_bytes()
    pos=blob.find(KEY.to_bytes(8,"little")); namepos=blob.find(NAME.encode())
    if pos<0 or namepos<0:raise ValueError("raw flag record missing")
    with connect(a.db) as db:
        elf=RelocatedElf(a.elf,[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")])
        rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
        own=owners(rr);md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.detail=True
        delta=0 if a.game=="sword" else 0x30
        apis={0x1510f00+delta:"query",0x1511030+delta:"set",0x1511120+delta:"clear"}
        def read(pc,n):
            off=elf.offset(pc-elf.base,n);return elf.data[off:off+n] if off is not None else b""
        def dis(lo,hi):
            return [[f"{i.address:08x}",i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(lo,hi-lo),lo)]
        def rnames(i):
            try:return {i.reg_name(x) for x in i.regs_access()[1]}
            except Exception:return set()
        material=[];literals=[];nwords=0
        for va,off,sz,ms,fl in elf.loads:
            base=va+elf.base
            if fl&1:
                words=[w[0] for w in struct.iter_unpack("<I",memoryview(elf.data)[off:off+sz-sz%4])]
                nwords+=len(words)
                for i,j,r,used in candidate_sequences(words):
                    pc=base+4*i;end=base+4*j
                    # Reject intervening control transfer or target register overwrite.
                    ins=list(md.disasm(read(pc,end-pc+4),pc))
                    used_pc={base+4*k for k in used}
                    valid=len(ins)==j-i+1 and all(x.address in used_pc or (not x.mnemonic.startswith(("b","cb","tb","ret")) and not {f"x{r}",f"w{r}"}&rnames(x)) for x in ins)
                    if not valid:continue
                    # Nearby direct API references; use explicit provenance,
                    # not a claim that all nearby calls receive this constant.
                    oo=own(pc);stop=min(end+0x140,oo[0][1]) if len(oo)==1 else end+0x140
                    nearby=[]
                    for x in md.disasm(read(end+4,max(0,stop-end-4)),end+4):
                        b=branch(x.address,int.from_bytes(x.bytes,"little"))
                        if b and b[1] in apis:nearby.append({"pc":f"{x.address:08x}","api":apis[b[1]],"target":f"{b[1]:08x}"})
                    material.append({"start":f"{pc:08x}","end":f"{end:08x}","reg":r,"owners":[f"{lo:08x}" for lo,hi in oo],"nearby_api_candidates":nearby,"window":dis(pc-16,stop)})
            else:
                k=off
                while True:
                    k=elf.data.find(KEY.to_bytes(8,"little"),k,off+sz)
                    if k<0:break
                    pc=base+k-off
                    refs=[list(x) for x in db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=?",(f"{pc:08x}",))]
                    literals.append({"address":f"{pc:08x}","references":refs});k+=8
        # Full FDE bodies and exact inbound raw B/BL, plus relocation slots.
        entries={lo:hi for lo,hi in rr if 0<hi-lo<=0x20000}
        roots={int(e,16) for row in material for e in row["owners"]}
        roots.update(apis)
        focus=roots|{0xe7e260+delta}
        incoming=[]; slots=[]
        for va,off,sz,ms,fl in elf.loads:
            if not fl&1:continue
            base=va+elf.base
            for i,(w,) in enumerate(struct.iter_unpack("<I",memoryview(elf.data)[off:off+sz-sz%4])):
                if w&0x7c000000!=0x14000000:continue
                pc=base+i*4;b=branch(pc,w)
                if b and b[1] in roots:
                    owners_here=[lo for lo,hi in own(pc)]
                    incoming.append({"pc":f"{pc:08x}","target":f"{b[1]:08x}","kind":b[0],"owners":[f"{x:08x}" for x in owners_here]})
                    # All API calls are potentially thousands of generic callers.
                    if b[1] not in apis:focus.update(owners_here)
        for va,(typ,val) in elf.reloc.items():
            if val is not None and val+elf.base in roots:
                slot=va+elf.base
                slots.append({"slot":f"{slot:08x}","target":f"{val+elf.base:08x}","refs":[list(x) for x in db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=?",(f"{slot:08x}",))]})
        bodies=[]
        for e in sorted(focus):
            if e not in entries:continue
            c=db.execute("SELECT c FROM decompilation WHERE entry=?",(f"{e:08x}",)).fetchone()
            bodies.append({"entry":f"{e:08x}","end":f"{entries[e]:08x}","instructions":dis(e,entries[e]),"decompilation":c[0] if c else None})
        # All actual AMX code and initialized data cells, not just decoded operands.
        scripts=sorted((a.rom/"v1.3.2/1/bin/script/amx").glob("*.amx"))
        if not scripts:raise ValueError("AMX input missing")
        script_hits=[];errors=[]
        for f in scripts:
            try:
                data=f.read_bytes();cod,dat,hea=struct.unpack_from("<3I",data,12)
                cells=expand(data[cod:],hea-cod);code_count=(dat-cod)//8
                hit=[{"offset":i*8,"region":"code" if i<code_count else "data"} for i,v in enumerate(cells) if v&MASK==KEY]
                name_hit=NAME.encode() in data or NAME.encode() in b"".join((v&MASK).to_bytes(8,"little") for v in cells)
                if hit or name_hit:script_hits.append({"path":str(f.relative_to(a.rom)),"sha256":sha(f),"cells":hit,"name_bytes":name_hit})
            except (ValueError,struct.error) as e:errors.append({"path":str(f),"error":str(e)})
        a.out.mkdir(parents=True,exist_ok=False)
        dump(a.out/"flag_resource.json",{"record":match[0],"record_count":len(rows),"recomputed":f"{flag_hash(NAME):016x}","binary_sha256":sha(raw),"json_sha256":sha(parsed),"raw_hash_offset":pos,"raw_name_offset":namepos})
        dump(a.out/"native_incoming.json",incoming);dump(a.out/"native_slots.json",slots);dump(a.out/"focused_bodies.json",bodies)
        dump(a.out/"native_materializations.json",material);dump(a.out/"native_data_literals.json",literals);dump(a.out/"amx_hits.json",script_hits);dump(a.out/"amx_errors.json",errors)
        dump(a.out/"request_model.json",[{"flag":f,"load":l,"request":request_model(f,l)} for f in (False,True) for l in range(6)])
        summary={"game":a.game,"words":nwords,"materializations":len(material),"focused_bodies":len(bodies),"native_incoming":len(incoming),"native_slots":len(slots),"data_literals":len(literals),"amx_files":len(scripts),"amx_errors":len(errors),"amx_matching_files":len(script_hits),"flag_name":NAME,"normal_request":"CONDITIONAL_0_IF_FLAG_FALSE_AND_LOAD_NOT_2_3","limits":"bounded wide-move scan, nearby calls not argument proof; raw AMX exact cell/name scan misses computed/indexed accesses; normal runtime flag and persistence not observed"}
        dump(a.out/"summary.json",summary);print(json.dumps(summary))
        for r in material:print("HASH_MATERIALIZATION",json.dumps(r))
if __name__=="__main__":main()
