"""V0.7: bounded symbolic member paths and context-tagged SSA/memory edges."""
from collections import defaultdict, deque
from objects import UNKNOWN, op_id, size_of, signed_offset
from fields import direct_target, FieldOrigins, analyze_fields

MAX_PATH=8
CAP=32

def vnode(entry,var):
    return f"v:{entry}:{var}"
def mnode(entry,key):
    return f"m:{entry}:{key}"
def cnode(entry,pc,slot):
    return f"c:{entry}:{pc}:{slot}"

def paths(var,defs,meta,active=frozenset(),budget=None):
    """(root kind, root identity, ordered ADD/DEREF steps), candidate only.
    Do not confuse pointer load with address addition. Unknown is explicit.
    """
    if budget is None: budget=[256]
    budget[0]-=1
    unknown={("unknown","",())}
    if budget[0]<0 or var in active or len(active)>32 or not var: return unknown
    m=meta.get(var,{})
    if m.get("is_constant")=="true":
        try: return {("constant",str(int(m["offset_hex"],16)),())}
        except (KeyError,ValueError): return unknown
    if m.get("is_input")=="true" and m.get("formal_slot","")!="":
        return {("formal",m["formal_slot"],())}
    op=defs.get(var)
    if not op: return unknown
    args=op["inputs"].split(","); k=op["mnemonic"]
    def get(a): return paths(a,defs,meta,active|{var},budget)
    def add(values,step):
        return {(t,b,p+(step,)) if t!="unknown" and len(p)<MAX_PATH else ("unknown","",())
                for t,b,p in values}
    if k in ("COPY","CAST") and len(args)==1 and size_of(meta,args[0])==size_of(meta,var): return get(args[0])
    if k=="MULTIEQUAL":
        out=set()
        for a in args:
            out.update(get(a))
            if len(out)>CAP: return unknown
        return out or unknown
    if k=="LOAD" and len(args)==2:
        return add(get(args[1]),("DEREF",size_of(meta,var)))
    if k in ("CALL","CALLIND"): return {("call_result",op_id(op),())}
    if k in ("PTRSUB","PTRADD","INT_ADD","INT_SUB"):
        if len(args)!=(3 if k=="PTRADD" else 2): return unknown
        rhs=get(args[1]); scale=get(args[2]) if k=="PTRADD" else {("constant","1",())}
        if any(x[0]!="constant" or x[2] for x in rhs|scale): return unknown
        left=get(args[0]); out=set()
        for _,b,_ in rhs:
            for _,s,_ in scale:
                delta=signed_offset(int(b),size_of(meta,args[1]))*int(s)
                if k=="INT_SUB": delta=-delta
                out.update(add(left,("ADD",delta)))
                if len(out)>CAP: return unknown
        return out or unknown
    return unknown

def edges_for(entry,ops,meta,memory,calls):
    defs={r["output_var"]:r for r in ops if r["output_var"]}
    def edge(a,b,k,pc,context=""):
        return (a,b,k,entry,pc,context)
    for r in ops:
        a=r["inputs"].split(","); k=r["mnemonic"]; out=r["output_var"]; pc=r["pc"]
        if k in ("CALL","CALLIND"):
            call=calls.get((entry,pc),{}); target=direct_target(call)
            targets=[target] if target else call.get("targets",[])
            for slot,var in enumerate(a[1:]):
                if var:
                    yield edge(vnode(entry,var),cnode(entry,pc,slot),"ACTUAL_ARGUMENT",pc)
            for t in targets:
                ctx=f"{entry}:{pc}>{t}"
                for slot,var in enumerate(a[1:]):
                    if var:
                        yield edge(cnode(entry,pc,slot),f"formal:{t}:{slot}",
                                   "DIRECT_FORMAL_CANDIDATE" if target else "INDIRECT_FORMAL_CANDIDATE",pc,ctx)
                if out:
                    yield edge(f"return:{t}:0",vnode(entry,out),
                               "DIRECT_RETURN_CANDIDATE" if target else "INDIRECT_RETURN_CANDIDATE",pc,ctx)
            if not target:
                yield edge(f"unknown:{entry}:{pc}",vnode(entry,out) if out else mnode(entry,op_id(r)),
                           "UNKNOWN_CALL",pc)
        elif k=="RETURN":
            for i,var in enumerate(a[1:]):
                if var: yield edge(vnode(entry,var),f"return:{entry}:{i}","RETURN_VALUE",pc)
        elif k=="STORE" and len(a)==3:
            yield edge(vnode(entry,a[2]),mnode(entry,op_id(r)),"STORE_VALUE",pc)
            yield edge(vnode(entry,a[1]),mnode(entry,op_id(r)),"STORE_ADDRESS",pc)
        elif k=="LOAD" and len(a)==2:
            if out:
                yield edge(vnode(entry,a[1]),vnode(entry,out),"LOAD_ADDRESS",pc)
                yield edge(mnode(entry,op_id(r)),vnode(entry,out),"LOAD_VALUE",pc)
        elif out:
            for var in a:
                if var: yield edge(vnode(entry,var),vnode(entry,out),"LOCAL_SSA",pc)
    for var,m in meta.items():
        if m.get("is_input")=="true" and m.get("formal_slot","")!="":
            yield edge(f"formal:{entry}:{m['formal_slot']}",vnode(entry,var),"FORMAL_INPUT","")
    for use in memory["uses"]:
        for definition in use["definitions"]:
            yield edge(mnode(entry,definition),mnode(entry,use["id"]),"MEMORY_REACHING_CANDIDATE",use["pc"])

def field_records(entry,ops,meta,origin):
    defs={r["output_var"]:r for r in ops if r["output_var"]}
    for r in ops:
        k=r["mnemonic"]; a=r["inputs"].split(",")
        if k not in ("LOAD","STORE") or len(a)!=(2 if k=="LOAD" else 3): continue
        var=r["output_var"] if k=="LOAD" else a[2]
        yield {"entry":entry,"pc":r["pc"],"op_id":op_id(r),"kind":k,"width":size_of(meta,var),
               "value":var,"address":a[1],"origins":sorted(origin.get(a[1])),
               "paths":sorted(paths(a[1],defs,meta))}

def bounded_slice(db,seeds,reverse,depth=12,limit=12000):
    """Traverse disk graph, call context tags retained; not balanced-call proof."""
    seen={x:0 for x in seeds}; q=deque(seeds); edges=[]; truncated=False
    col="dst" if reverse else "src"
    while q:
        node=q.popleft()
        if seen[node]>=depth:
            truncated|=db.execute(f"SELECT 1 FROM edges WHERE {col}=? LIMIT 1",(node,)).fetchone() is not None
            continue
        for row in db.execute(f"SELECT src,dst,kind,entry,pc,ctx FROM edges WHERE {col}=?",(node,)):
            if len(edges)>=limit: return {"nodes":seen,"edges":edges,"truncated":True}
            edges.append(row); nxt=row[0] if reverse else row[1]
            if nxt not in seen:
                seen[nxt]=seen[node]+1; q.append(nxt)
    return {"nodes":seen,"edges":edges,"truncated":truncated}
