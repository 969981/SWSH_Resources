"""V0.8: bounded native vptr store witness and context-balanced SSA traversal."""
from collections import deque

def sx(v,bits):
    return v-(1<<bits) if v&(1<<(bits-1)) else v

def address_load(word,pc):
    # ADR/ADRP: raw immediate relative to instruction PC, with page semantics.
    if word&0x9f000000 not in (0x10000000,0x90000000): return None
    imm=sx(((word>>5)&0x7ffff)<<2 | ((word>>29)&3),21)
    value=((pc&~0xfff)+(imm<<12)) if word&0x80000000 else pc+imm
    rd=word&31
    return (rd,value) if rd!=31 else None

def add_imm(word):
    if word&0xff800000!=0x91000000: return None
    rd=word&31; rn=(word>>5)&31
    if 31 in (rd,rn): return None
    return rd,rn,((word>>10)&0xfff)<<(12 if word&0x400000 else 0)

def str64(word):
    if word&0xffc00000!=0xf9000000: return None
    return word&31,(word>>5)&31,((word>>10)&0xfff)*8

def witness(rows,elf):
    """Only adjacent ADR[P] [+ADD] + STR Xn and validated table pointer.
    Rows must be consecutive instructions of the same recovered function and
    same basic block. No propagation through unmodeled instructions.
    """
    if len(rows) not in (2,3): return None
    if any(rows[i][0]!=rows[0][0]+4*i for i in range(len(rows))): return None
    start=address_load(rows[0][1],rows[0][0])
    if start is None: return None
    reg,val=start
    if len(rows)==3:
        a=add_imm(rows[1][1])
        if a is None or a[1]!=reg: return None
        reg,val=a[0],val+a[2]
    s=str64(rows[-1][1])
    if s is None or s[0]!=reg or s[1] in (31,reg): return None
    slots=elf.table(val)
    if not slots: return None
    return {"pc":f"{rows[-1][0]:08x}","address_pc":f"{rows[0][0]:08x}",
            "table":f"{val:08x}","object_register":f"x{s[1]}","field_offset":s[2],
            "words":[f"{w:08x}" for _,w in rows],"slots":slots,
            "evidence":"CANDIDATE_ADR_ADD_STR_POINTER_RUN"}

def native_store_witnesses(db,entry,ops,elf):
    # Verify the native store is an actual P-code STORE in the same recovered
    # block, and the preceding instruction PCs appear in that same block.
    byblock={}
    for r in ops:
        if r["pc"]: byblock.setdefault(r["block_index"],set()).add(int(r["pc"],16))
    for r in ops:
        if r["mnemonic"]!="STORE" or not r["pc"]: continue
        pc=int(r["pc"],16); members=byblock[r["block_index"]]
        for n in (2,3):
            pcs=[pc-4*(n-i-1) for i in range(n)]
            if not all(x in members for x in pcs): continue
            rows=[]
            for x in pcs:
                row=db.execute("SELECT bytes_hex,byte_length FROM instructions WHERE addr=?",(f"{x:08x}",)).fetchone()
                if not row or row[1]!=4: break
                try: raw=bytes.fromhex(row[0])
                except (ValueError,TypeError): break
                if len(raw)!=4: break
                rows.append((x,int.from_bytes(raw,"little")))
            if len(rows)!=n: continue
            hit=witness(rows,elf)
            if hit:
                yield dict(hit,entry=entry,block=r["block_index"],source="baseline instruction bytes + P-code block")
                break

def transition(kind,ctx,stack,reverse,max_stack=8):
    formal=kind in ("DIRECT_FORMAL_CANDIDATE","INDIRECT_FORMAL_CANDIDATE")
    ret=kind in ("DIRECT_RETURN_CANDIDATE","INDIRECT_RETURN_CANDIDATE")
    if kind=="HEAP_CELL_CROSS_CONTEXT_CANDIDATE": return None
    if not (formal or ret): return stack
    if not ctx: return None
    push=(formal and not reverse) or (ret and reverse)
    if push: return stack+(ctx,) if len(stack)<max_stack else None
    # Open-boundary seeds may originate inside a callee. Once a call frame
    # is tracked, a different callsite cannot pop it.
    if not stack: return ()
    return stack[:-1] if stack[-1]==ctx else None

def balanced_slice(db,seeds,reverse,depth=18,limit=20000):
    col="dst" if reverse else "src"
    seen={(n,()):0 for n in seeds}; q=deque(seen); edges=[]; blocked=0; truncated=False
    while q:
        node,stack=q.popleft(); level=seen[(node,stack)]
        if level>=depth:
            truncated|=db.execute(f"SELECT 1 FROM edges WHERE {col}=? LIMIT 1",(node,)).fetchone() is not None
            continue
        for row in db.execute(f"SELECT src,dst,kind,entry,pc,ctx FROM edges WHERE {col}=?",(node,)):
            nxt=transition(row[2],row[5],stack,reverse)
            if nxt is None: blocked+=1; continue
            if len(edges)>=limit:
                return {"states":len(seen),"nodes":sorted({x[0] for x in seen}),"edges":edges,
                        "blocked":blocked,"truncated":True}
            edges.append({"edge":row,"stack_before":stack,"stack_after":nxt})
            state=(row[0] if reverse else row[1],nxt)
            if state not in seen: seen[state]=level+1; q.append(state)
    return {"states":len(seen),"nodes":sorted({x[0] for x in seen}),"edges":edges,
            "blocked":blocked,"truncated":truncated}
