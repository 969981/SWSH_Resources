"""V0.9 independent GF Pawn 64-bit decoder.
Format references: lincoln-lm/swsh-pawn-decomp (opcode layout);
Decryptu/pokeldn docs/swsh.md (compact encoding and name hash).
Unsupported opcodes stop decoding; no bytewise resynchronization.
"""
import struct
from collections import Counter,deque
from pathlib import Path
from amx_ui import amx_imports

ZERO={0,9,23,25,27,33,34,35,36,37,42,43,46,47,48,65,66,67,
      *range(72,87),89,90,93,94,*range(95,105),107,108,111,112,113,116,122,131,132,134,137,*range(162,213)}
ONE={*range(1,9),10,*range(11,23),24,26,28,29,30,31,32,38,39,40,41,
     44,45,49,51,52,*range(53,65),68,69,70,71,87,88,91,92,105,106,109,110,114,115,
     117,118,119,120,121,123,129,133}
TWO={135,138,139,140,141,154,155,156,157}
ARITY={**dict.fromkeys(ZERO,0),**dict.fromkeys(ONE,1),**dict.fromkeys(TWO,2),
       **{i:3+(i-142)//4 for i in range(142,154)}}
BRANCHES={51,*range(53,65)}
NAMES={46:"PROC",47:"RET",48:"RETN",49:"CALL",51:"JUMP",52:"JREL",53:"JZER",54:"JNZ",
       120:"HALT",123:"SYSREQ.C",129:"SWITCH",130:"CASETBL",135:"SYSREQ.N",188:"PUSH.P.C",
       190:"PUSH.P.S",210:"HALT.P"}

def native_hash(name):
    h=0
    for c in name.encode("ascii"): h=((h*131)^c)&0xffffffff
    return f"{h:08x}"

def expand(blob,expected):
    if expected<0 or expected%8 or expected>64*1024*1024: raise ValueError("invalid expanded size")
    cells=[]; value=0; width=0
    for byte in blob:
        if not width: value=(byte&127)-(128 if byte&64 else 0)
        else: value=(value<<7)|(byte&127)
        width+=1
        if width>10: raise ValueError("overlong compact cell")
        if not byte&128:
            if not -(1<<63)<=value<(1<<64): raise ValueError("cell outside 64-bit range")
            cells.append((value+(1<<63))%(1<<64)-(1<<63)); width=0
            if len(cells)*8>expected: raise ValueError("expanded size overflow")
    if width or len(cells)*8!=expected: raise ValueError("compact stream length mismatch")
    return cells

def decode(path):
    path=Path(path); report=amx_imports(path); data=path.read_bytes()
    cod,dat,hea,stp,cip=struct.unpack_from("<5I",data,12)
    if not report["flags"]&4 or not cod<=dat<=hea or (dat-cod)%8: raise ValueError("unsupported code layout")
    code=expand(data[cod:],hea-cod)[:(dat-cod)//8]
    ids=[r["native_id_candidate"] for r in report["records"]]
    rows=[]; pos=0; errors=[]
    while pos<len(code):
        cell=code[pos]; op=cell&0xffffffff; pc=pos*8; count=ARITY.get(op)
        if op==130:
            if pos+1>=len(code) or not 0<=code[pos+1]<=100000:
                errors.append({"pc":pc,"error":"invalid switch table"}); break
            count=2+2*code[pos+1]
        if count is None or pos+count>=len(code):
            errors.append({"pc":pc,"error":"unsupported/truncated opcode","opcode":op}); break
        args=code[pos+1:pos+1+count]
        row={"pc":pc,"opcode":op,"name":NAMES.get(op,f"OP_{op}"),"args":args,"size":8*(count+1)}
        if 162<=op<=212: row["packed_param"]=cell>>32
        if op in (123,135):
            idx=args[0]
            if not 0<=idx<len(ids): errors.append({"pc":pc,"error":"native index out of range"})
            else: row.update(native_index=idx,native_id=ids[idx],argument_bytes=args[1] if op==135 else None)
        if op in BRANCHES|{49,129}: row["target"]=pc+args[0]
        if op==130:
            row["case_targets"]=[pc+8+args[1]]+[pc+8*(3+2*i)+args[3+2*i] for i in range(args[0])]
        rows.append(row); pos+=count+1
    boundaries={r["pc"] for r in rows}; edges=[]
    for r in rows:
        pc=r["pc"]; op=r["opcode"]; nxt=pc+r["size"]
        def emit(t,k):
            if t in boundaries: edges.append((pc,t,k))
            else: errors.append({"pc":pc,"target":t,"error":"target not decoded boundary"})
        if op in BRANCHES|{49,129}: emit(r["target"],"CALL" if op==49 else "SWITCH" if op==129 else "BRANCH")
        elif op==130:
            for t in r["case_targets"]: emit(t,"CASE")
        if op not in (47,48,51,52,120,129,130,210) and nxt in boundaries:
            edges.append((pc,nxt,"FALLTHROUGH_OR_CALL_CONTINUATION"))
        if op==52: errors.append({"pc":pc,"error":"JREL semantics not modeled"})
    # Overapproximate reachable code, not a symbolic VM execution. Calls and
    # continuation both possible; conditional edges retain both branches.
    adjacency={}
    for a,b,k in edges: adjacency.setdefault(a,[]).append(b)
    reached=set(); q=deque([cip] if cip in boundaries else [])
    while q:
        a=q.popleft()
        if a in reached: continue
        reached.add(a); q.extend(adjacency.get(a,()))
    report.update(expanded_bytes=hea-cod,code_bytes=dat-cod,entry=cip,decoded_bytes=pos*8,
                  complete_decode=pos==len(code),instructions=rows,edges=edges,errors=errors,
                  reachable_from_entry=sorted(reached),
                  native_calls=[r for r in rows if "native_id" in r])
    return report

def dispatch_guard(state,flags):
    """Exact local predicate from audited FUN_00d87d80 C; not screen semantics."""
    state=state&0xffffffff
    return {"state":state,"flag_bit0":flags&1,"requested":2 if flags&1 else 1,
            "state4_reset":state==4,"generator_branch":(state|1)!=3,
            "existing_id_read_branch":(state|1)==3 and not(flags&1)}
