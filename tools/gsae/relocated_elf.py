"""AArch64 ELF64 relocation-aware pointer candidates."""
import struct
from collections import Counter
from pathlib import Path

class RelocatedElf:
    def __init__(self,path,known,base=0x100000):
        self.data=Path(path).read_bytes(); d=self.data
        self.known={int(x,16) for x in known}; self.base=base
        if len(d)<64 or d[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",d,18)[0]!=183:
            raise ValueError("expected LE AArch64 ELF64")
        phoff=struct.unpack_from("<Q",d,32)[0]
        phsize,n=struct.unpack_from("<HH",d,54)
        if phsize<56 or phoff+phsize*n>len(d): raise ValueError("bad program headers")
        self.loads=[]; self.relro=[]; dynamic=[]; self.reloc={}; self.stats=Counter(); self.cache={}
        for i in range(n):
            t,flags,off,va,pa,fs,ms,align=struct.unpack_from("<IIQQQQQQ",d,phoff+i*phsize)
            if off+fs>len(d): raise ValueError("segment outside file")
            if t==1: self.loads.append((va,off,fs,ms,flags))
            elif t==0x6474e552: self.relro.append((va,va+ms))
            elif t==2: dynamic.append((off,fs))
        sections=[]
        shoff=struct.unpack_from("<Q",d,40)[0]; shsize,shnum=struct.unpack_from("<HH",d,58)
        if shnum and shsize>=64 and shoff+shsize*shnum<=len(d):
            sections=[struct.unpack_from("<IIQQQQIIQQ",d,shoff+i*shsize) for i in range(shnum)]
        for sec in sections:
            _,kind,flags,va,off,sz,link,info,align,ent=sec
            if kind==4 and ent>=24 and off+sz<=len(d):
                sym=sections[link] if link<len(sections) else None
                self.rela(off,sz,ent,sym)
        for off,sz in dynamic:
            tags={}
            for p in range(off,off+sz-15,16):
                t,v=struct.unpack_from("<qQ",d,p)
                if t==0: break
                tags[t]=v
            sym=None
            if 6 in tags and tags.get(11,24)>=24:
                p=self.offset(tags[6],24)
                if p is not None: sym=(0,0,0,0,p,len(d)-p,0,0,0,tags.get(11,24))
            for addr,size,ent in [(tags.get(7,0),tags.get(8,0),tags.get(9,24)),
                                  (tags.get(23,0),tags.get(2,0),24 if tags.get(20)==7 else 0)]:
                pos=self.offset(addr,size)
                if size and ent>=24 and pos is not None: self.rela(pos,size,ent,sym)
            if any(t in tags for t in (35,36,37)): self.stats["RELR_UNSUPPORTED"]+=1
    def offset(self,va,n):
        matches={off+va-start for start,off,fs,ms,flags in self.loads if start<=va and va+n<=start+fs}
        return next(iter(matches)) if len(matches)==1 else None
    def rela(self,off,size,ent,sym):
        for pos in range(off,off+size-23,ent):
            va,info,add=struct.unpack_from("<QQq",self.data,pos)
            typ=info&0xffffffff; index=info>>32; value=None
            if typ==1027 and index==0: value=add
            elif typ in (257,1025,1026) and sym and sym[9]>=24:
                p=sym[4]+index*sym[9]
                if p+24<=sym[4]+sym[5] and p+24<=len(self.data):
                    _,_,_,shndx,sv,_=struct.unpack_from("<IBBHQQ",self.data,p)
                    if shndx not in (0,0xfff1,0xfff2): value=sv+add
            record=(typ,value)
            if va in self.reloc:
                if self.reloc[va]!=record: self.reloc[va]=(-1,None)
                continue
            self.reloc[va]=record
            self.stats[f"relocation_{typ}"]+=1
            self.stats["resolved_relocations" if value is not None else "unresolved_relocations"]+=1
    def pointer(self,gva):
        va=gva-self.base
        seg=next((s for s in self.loads if s[0]<=va and va+8<=s[0]+s[3]),None)
        if not seg or seg[4]&1: return None
        readonly=not bool(seg[4]&2) or any(a<=va and va+8<=b for a,b in self.relro)
        if va in self.reloc:
            typ,val=self.reloc[va]
            if val is not None and val+self.base in self.known:
                return val+self.base,("RELOCATION_RELRO" if readonly else "RELOCATION_WRITABLE_CANDIDATE")
            return None
        if not readonly: return None
        off=self.offset(va,8)
        if off is None: return None
        value=struct.unpack_from("<Q",self.data,off)[0]
        matches={x for x in (value,value+self.base) if x in self.known}
        return (next(iter(matches)),"RAW_READONLY") if len(matches)==1 else None
    def table(self,gva):
        if gva in self.cache: return self.cache[gva]
        slots=[]
        for i in range(64):
            p=self.pointer(gva+i*8)
            if p is None: break
            target,source=p
            slots.append({"offset":i*8,"target":f"{target:08x}","source":source})
        result=slots if len(slots)>=2 else []
        self.cache[gva]=result
        return result
