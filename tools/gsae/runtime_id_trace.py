"""V0.18: immutable probe manifest and offline ID32 trace verifier.

A validated log proves observed events only, not absence of unobserved writes.
Synthetic logs must never be reported as actual game runs.
"""
import argparse,hashlib,json
from pathlib import Path

ELF_SHA={
 "sword":"4eaf6667a06d385db243b11f99207bbd3be293d58bfc6d55a355691333c81f43",
 "shield":"a6045f506af68254a434cc9c33658d5ec3171d18c55b0122b44fc645c347812a"}
# Ghidra VA, independent expected native bytes, profile.
# Edition shifts are explicit; main RVA = GVA - 0x100000.
COMMON={
 "request":(0xd87bd8,"b20b0094","core"),
 "selector":(0xd8ab94,"889200b9","full"),
 "context_read":(0xd8ae48,"b66a5439","full"),
 "secondary_dispatch":(0xd8af98,"00013fd6","full"),
 "context_set":(0xd8afb8,"886a1439","full"),
 "secondary_handler":(0xd8b560,"ffc300d1","full"),
 "flag_query_return":(0xd87040,"080340f9","full"),
 "upper_state":(0xd86c60,"ff8304d1","full"),
}
SHIFTED={
 "generator":(0x1006f50,"fc0f1cf8","fc0f1cf8","core"),
 "rng_before":(0x1006f98,"dae12794","f2e12794","full"),
 "rng_after":(0x1006f9c,"e10b40b9","e10b40b9","full"),
 "setter_before":(0x1524cf0,"010001b9","010001b9","core"),
 "setter_after":(0x1524cf4,"c0035fd6","c0035fd6","core"),
 "reset":(0x1524830,"ff0301d1","ff0301d1","full"),
 "load":(0x1524a60,"ff0301d1","ff0301d1","full"),
 "serialize":(0x1524af0,"ffc300d1","ffc300d1","core"),
 "scene_init":(0x107fb00,"ff0302d1","ff0302d1","full"),
 "language_register":(0x107ff34,"c3060094","c3060094","full"),
 "confirm_register":(0x1080004,"3f080094","3f080094","full"),
}
FIXED={
 "file_write":(0x6e81c0,"0c5a4c94","305a4c94","full"),
 "commit_before":(0x6e5dd4,"f3624c94","17634c94","full"),
 "commit_after":(0x6e5dd8,"f50300aa","f50300aa","full"),
}
FIRST={0xc87f18,0xc87f4c}
SECOND={0xc8b5a4,0xc8b5cc}
MARKS={"before_first_startup","language_visible","role_confirmed","first_save_visible","save_reread"}
def probes(game,profile="core"):
    if game not in ELF_SHA or profile not in ("core","full"):raise ValueError("unknown edition/profile")
    out={}
    for name,(gva,h,p) in COMMON.items():
        if profile=="full" or p=="core":out[name]=(gva-0x100000,h)
    for table,shift in ((SHIFTED,True),(FIXED,False)):
        for name,(gva,s,h,p) in table.items():
            if profile=="full" or p=="core":
                out[name]=(gva-0x100000+(0x30 if game=="shield" and shift else 0),s if game=="sword" else h)
    return out

def phase(lr,base):
    pc=lr-base-4
    return "first" if pc in FIRST else "second" if pc in SECOND else "other"

def is_uint(v,bits):
    return type(v) is int and 0<=v<1<<bits

def verify(rows):
    """Strict ordered event correlation, no claim of exhaustive tracing."""
    if not rows or rows[0].get("event")!="session":raise ValueError("missing session")
    meta=rows[0];game=meta["game"];profile=meta["profile"];base=meta["base"]
    expected=probes(game,profile)
    if not is_uint(base,64) or base==0 or base%0x1000:raise ValueError("invalid main base")
    if meta.get("elf_sha256")!=ELF_SHA[game] or meta.get("probes")!={k:{"rva":v[0],"bytes":v[1]} for k,v in expected.items()}:raise ValueError("manifest mismatch")
    if meta.get("source") not in ("gdb_observation","synthetic"):raise ValueError("invalid source")
    if meta.get("schema")!="gsae-id-v18":raise ValueError("schema mismatch")
    active={};writes=[];generations=[];markers=[];requests=[];serialized=[];errors=[];commits=[];observations=[]
    last=0;ended=False
    setter_return=(0x1006fa8-0x100000)+(0x30 if game=="shield" else 0)
    for row in rows[1:]:
        seq=row.get("seq")
        if type(seq) is not int or seq!=last+1 or ended:raise ValueError("sequence gap or event after end")
        last=seq;event=row["event"]
        if event=="end":
            ended=True
            if row.get("failed"):errors.append({"seq":seq,"reason":"capture marked failed"})
            continue
        if event=="error":errors.append(row);continue
        if event=="mark":
            if row.get("label") not in MARKS:raise ValueError("unknown marker")
            markers.append(row);continue
        if event not in expected:raise ValueError("unconfigured event "+event)
        rva,raw=expected[event]
        if row.get("pc")!=base+rva or row.get("bytes")!=raw:raise ValueError("probe PC/bytes mismatch")
        t=row.get("thread")
        if not isinstance(t,str) or not t:raise ValueError("missing thread")
        if event=="generator":
            if not is_uint(row.get("lr"),64):raise ValueError("missing generator LR")
            g={"seq":seq,"phase":phase(row["lr"],base),"thread":t,"lr":row["lr"],"rng":None,"rng_call":False,"write":None}
            generations.append(g);active[t]=g
        elif event=="rng_before":
            if t in active and row.get("length")==4:active[t]["rng_call"]=True
            else:errors.append({"seq":seq,"reason":"unmatched CSPRNG call or wrong size"})
        elif event=="rng_after":
            if t in active and active[t]["rng_call"] and is_uint(row.get("rng"),32):active[t]["rng"]=row["rng"]
            else:errors.append({"seq":seq,"reason":"unmatched CSPRNG return"})
        elif event=="setter_before":
            if not all(is_uint(row.get(k),n) for k,n in (("status",64),("old",32),("value",32),("lr",64))):raise ValueError("invalid setter input")
            if not row["status"]:raise ValueError("null Status")
            g=active.get(t)
            if row["lr"]!=base+setter_return or not g:
                errors.append({"seq":seq,"reason":"setter without matching generator call"});continue
            if g["write"] is not None or "pending" in g:
                errors.append({"seq":seq,"reason":"duplicate setter in one generation"});continue
            g["pending"]=row
        elif event=="setter_after":
            g=active.get(t);p=g.pop("pending",None) if g else None
            if not p or row.get("status")!=p["status"] or row.get("lr")!=p["lr"] or row.get("id32")!=p["value"]:
                errors.append({"seq":seq,"reason":"setter post-state mismatch"});continue
            w={"phase":g["phase"],"generator_seq":g["seq"],"seq":seq,"thread":t,"status":p["status"],"old":p["old"],"id32":p["value"],"rng":g["rng"]}
            if profile=="full" and g["rng"] is None:errors.append({"seq":seq,"reason":"missing CSPRNG observation"})
            if g["rng"] is not None and g["rng"]!=w["id32"]:errors.append({"seq":seq,"reason":"RNG/ID mismatch"})
            g["write"]=w;writes.append(w)
        elif event=="request":requests.append(row)
        elif event=="serialize":serialized.append(row)
        elif event=="commit_after":commits.append(row)
        else:observations.append(row)
    first=[w for w in writes if w["phase"]=="first"];second=[w for w in writes if w["phase"]=="second"]
    pairs=[{"first":a,"second":b,"changed":a["id32"]!=b["id32"]} for a in first for b in second if a["seq"]<b["seq"] and a["status"]==b["status"] and b["old"]==a["id32"]]
    ordered=[]
    for p in pairs:
        a,b=p["first"],p["second"]
        lang=[m for m in markers if m["label"]=="language_visible" and a["seq"]<m["seq"]<b["generator_seq"] and m.get("status")==a["status"] and m.get("id32")==a["id32"]]
        confirm=[m for m in markers if m["label"]=="role_confirmed" and a["seq"]<m["seq"]<b["seq"] and m.get("status")==a["status"] and m.get("id32")==a["id32"]]
        if lang and confirm and lang[0]["seq"]<confirm[-1]["seq"]:ordered.append(p)
    if not ended:errors.append({"reason":"capture not closed"})
    if any(g["write"] is None for g in generations):errors.append({"reason":"incomplete generator/Setter pairing"})
    if errors:verdict="INCOMPLETE_OR_INVALID"
    elif any(p["changed"] for p in ordered):verdict="TWO_WRITES_CHANGED_AFTER_MANUAL_UI_MARKS"
    elif any(p["changed"] for p in pairs):verdict="TWO_WRITES_CHANGED_SAME_STATUS"
    elif pairs:verdict="TWO_WRITES_SAME_VALUE"
    elif len(writes)==1:verdict="ONE_OBSERVED_WRITE_NOT_EXCLUSIVE"
    else:verdict="NO_MATCHING_PAIR"
    return {"source":meta["source"],"game":game,"profile":profile,"verdict":verdict,"closed":ended,
      "generators":len(generations),"writes":writes,"pairs":pairs,"ui_order_pairs":ordered,"markers":markers,"requests":requests,
      "serialize_observations":serialized,"commit_observations":commits,"errors":errors,
      "persistence":"UNKNOWN_NO_INDEPENDENT_FIRST_SAVE_REREAD",
      "limits":["manual UI marks are user observations, not renderer proof","same address may be reused; no allocation-lifetime proof","hardware breakpoints may miss uninstrumented writes","generic commit is not proof of MyStatus persistence","log provenance is not cryptographic attestation"]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("trace",type=Path);p.add_argument("--out",type=Path);a=p.parse_args()
    rows=[json.loads(l) for l in a.trace.read_text(encoding="utf-8").splitlines() if l.strip()]
    report=verify(rows);report["trace_sha256"]=hashlib.sha256(a.trace.read_bytes()).hexdigest()
    out=json.dumps(report,indent=2)+"\n"
    if a.out:
        with a.out.open("x",encoding="utf-8") as f:f.write(out)
    print(out,end="")
if __name__=="__main__":main()
