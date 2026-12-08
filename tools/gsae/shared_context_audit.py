"""V0.16: byte-field access inventory and candidate shared-context provenance."""
import argparse,struct,json,subprocess
from collections import defaultdict
from pathlib import Path
from gsae import sha,ELF_SHA,connect,dump
from startup_constructor import DB_HASH
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges
from startup_ui_audit import owners
from first_save_audit import table_use
from id_persistence_audit import branch

def imm_access(w):
    # A64 unsigned immediate integer/SIMD LDR/STR. Pair and register
    # indexed forms are not covered by this decoder.
    if w&0x3b000000!=0x39000000:return None
    sz=(w>>30)&3;opc=(w>>22)&3;vec=bool(w&0x04000000)
    if vec:
        if opc>=2:
            if sz!=0:return None
            width=16
        else:width=1<<sz
        load=bool(opc&1)
    else:
        if sz==3 and opc>=2:return None
        width=1<<sz;load=opc!=0
    off=((w>>10)&0xfff)*width
    return ("read" if load else "write", (w>>5)&31,w&31,off,width)

def overlaps(offset,width,target):
    return offset<=target<offset+width

def main():
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN
    p=argparse.ArgumentParser()
    for n in ("elf","db","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True);a=p.parse_args()
    if sha(a.elf)!=ELF_SHA[a.game] or sha(a.db)!=DB_HASH[a.game]:raise ValueError("baseline mismatch")
    with connect(a.db) as db:
        elf=RelocatedElf(a.elf,[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")])
        rr=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
        own=owners(rr);entries={lo:hi for lo,hi in rr if 0<hi-lo<=0x10000}
        md=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN);md.skipdata=True
        def read(pc,n):
            off=elf.offset(pc-elf.base,n);return elf.data[off:off+n] if off is not None else b""
        def dis(lo,hi):return [[f"{i.address:08x}",i.bytes.hex(),i.mnemonic,i.op_str] for i in md.disasm(read(lo,hi-lo),lo)]
        def ownstr(pc):return [f"{lo:08x}" for lo,hi in own(pc)]
        hits=[];calls=[];globalrefs=[];words=0
        # Both coordinates are candidates, because +0x51a is relative to a
        # secondary interface at +0x48, not an arbitrary object base.
        delta=0 if a.game=='sword' else 0x30
        wanted={0xd8aca0,0xd867c0,0xd8bc00,0xd8ade0,0xd86c60,0xd86730,0xd8aaa0,0x10040a0+delta}
        immediate_candidates=[]
        global_slot=0x2710848
        globpage=global_slot&~0xfff
        from verify_semantics import address_load
        for va,off,sz,ms,fl in elf.loads:
            if not fl&1:continue
            base=va+elf.base;mem=memoryview(elf.data)[off:off+sz-sz%4]
            for i,(w,) in enumerate(struct.iter_unpack("<I",mem)):
                pc=base+i*4;words+=1
                ac=imm_access(w)
                if ac:
                    kind,rn,rt,disp,width=ac
                    coords=[x for x in (0x562,0x51a) if overlaps(disp,width,x)]
                    if coords:
                        hits.append({"pc":f"{pc:08x}","kind":kind,"base_reg":rn,"value_reg":rt,"disp":disp,"width":width,"coordinate_candidates":coords,"owners":ownstr(pc),"window":dis(pc-24,pc+28)})
                b=branch(pc,w)
                if b and b[1] in wanted:
                    calls.append({"pc":f"{pc:08x}","target":f"{b[1]:08x}","kind":b[0],"owners":ownstr(pc),"window":dis(pc-32,pc+20)})
                # Candidate immediate materializations, not resolved uses.
                if (w&0x7f800000==0x52800000 and ((w>>21)&3)==0 and ((w>>5)&0xffff) in (0x560,0x561,0x562,0x518,0x519,0x51a)) or (w&0xff800000==0x91000000 and not w&0x400000 and ((w>>10)&0xfff) in (0x562,0x51a)):
                    immediate_candidates.append({"pc":f"{pc:08x}","owners":ownstr(pc),"window":dis(pc-12,pc+36)})
                ar=address_load(w,pc)
                if ar and ar[1]&~0xfff==globpage:
                    for j in range(1,5):
                        if i+j>=len(mem)//4:break
                        u=table_use(w,struct.unpack_from("<I",mem,(i+j)*4)[0],pc)
                        if u and u[2]==global_slot:
                            globalrefs.append({"pc":f"{pc:08x}","use":f"{pc+4*j:08x}","gap":j,"owners":ownstr(pc),"window":dis(pc-8,pc+32)})
        # Include exact functions containing immediate hits or wrapper calls;
        # do not equate same offset with same object.
        focus={int(e,16) for r in hits+calls for e in r["owners"]}
        focus|=wanted|{0xd87d80,0xd8b560,0xd8b600,0xd8b470,0xd8b4d0,0x1006730+delta,0x10194a0+delta,0x10195a0+delta,0x1019670+delta}
        rows=[]
        for e in sorted(focus):
            if e not in entries:continue
            c=db.execute("SELECT c FROM decompilation WHERE entry=?",(f"{e:08x}",)).fetchone()
            rows.append({"entry":f"{e:08x}","instructions":dis(e,entries[e]),"decompilation":c[0] if c else None})
        # Second object methods: exact table window; +0x90 stores candidates.
        selector=[]
        for slot in range(0x264d958,0x264d9e8,8):
            rec=elf.reloc.get(slot-elf.base)
            if not rec or rec[1] is None:continue
            e=rec[1]+elf.base
            if e not in entries:continue
            for pc,h,m,d in dis(e,entries[e]):
                if len(h)!=8:continue
                ac=imm_access(int.from_bytes(bytes.fromhex(h),"little"))
                if ac and ac[0]=="write" and overlaps(ac[3],ac[4],0x90):
                    selector.append({"entry":f"{e:08x}","slot":f"{slot:08x}","pc":pc,"instruction":m+" "+d})
        a.out.mkdir(parents=True,exist_ok=False)
        for n,data in [("flag_access_candidates",hits),("factory_calls",calls),("global_context_refs",globalrefs),("focused_bodies",rows),("selector_store_candidates",selector),("flag_immediate_candidates",immediate_candidates)]:dump(a.out/(n+".json"),data)
        summary={"game":a.game,"words":words,"flag_candidates":len(hits),"read_candidates":sum(x["kind"]=="read" for x in hits),"write_candidates":sum(x["kind"]=="write" for x in hits),"factory_calls":len(calls),"global_context_refs":len(globalrefs),"focused_functions":len(rows),"selector_store_candidates":len(selector),"flag_immediate_candidates":len(immediate_candidates),"shared_flag":"UNKNOWN","limits":"unsigned immediate access inventory only; missing computed address, pair, bulk and indirect aliases; no same-instance proof"}
        dump(a.out/"summary.json",summary);print(json.dumps(summary))
if __name__=="__main__":main()
