"""V0.25 staged joint gate trace: validate observed checkpoints, not all game paths.
A JSON log (even one marked gdb_observation) is not cryptographic attestation.
"""
import argparse, hashlib, json
from pathlib import Path
from runtime_id_trace import ELF_SHA, probes, phase, is_uint

STAGES=("load_store","first_generator","first_rng_before","first_rng_after",
        "first_setter_before","first_setter_after","flag_decision","request",
        "selector_before","selector_after","context_gate","handler",
        "second_generator","second_rng_before","second_rng_after",
        "second_setter_before","second_setter_after","context_set_after")
IDENTITY=("manager_holder","manager","context","save_holder","save_manager","status")
MODES=("sampled","flag","identity")
EXTRA={
    "load_store":(0xc87dc4,"609600b9"),
    "flag_decision":(0xc87068,"37110036"),
    "selector_after":(0xc8ab98,"680640f9"),
    "context_gate":(0xc8ae54,"56210034"),
    "context_set_after":(0xc8afbc,"880240f9"),
}

def manifest(game):
    p=probes(game,"full")
    out=dict(EXTRA)
    out.update(request=p["request"],selector_before=p["selector"],handler=p["secondary_handler"])
    for prefix in ("first","second"):
        for n in ("generator","rng_before","rng_after","setter_before","setter_after"):
            out[prefix+"_"+n]=p[n]
    return {k:out[k] for k in STAGES}

def manifest_json(game):
    return {k:{"rva":rva,"bytes":raw} for k,(rva,raw) in manifest(game).items()}

def watches(mode,snapshot):
    if mode=="sampled":return {}
    out={"context_flag":(snapshot["context"]+0x562,1)}
    if mode=="identity":
        out.update(manager_pointer=(snapshot["manager_holder"],8),context_pointer=(snapshot["manager"]+0x90,8),
                   save_manager_pointer=(snapshot["save_holder"],8),status_pointer=(snapshot["save_manager"]+0x1e8,8))
    return out

def watch_json(mode,snapshot):
    return {k:{"address":v[0],"width":v[1]} for k,v in watches(mode,snapshot).items()}

def need_uint(row,key,bits=64,nonzero=False):
    v=row.get(key)
    if not is_uint(v,bits) or (nonzero and v==0):raise ValueError("invalid "+key)
    return v

def snapshot_check(s):
    if not isinstance(s,dict):raise ValueError("missing snapshot")
    for k in IDENTITY:need_uint(s,k,64,True)
    need_uint(s,"flag",8);need_uint(s,"id32",32)
    return s

def verify(rows):
    if not rows or rows[0].get("event")!="session":raise ValueError("missing session")
    meta=rows[0]
    if meta.get("schema")!="gsae-joint-v25" or meta.get("source") not in ("synthetic","gdb_observation"):raise ValueError("invalid provenance")
    game=meta["game"];base=need_uint(meta,"base",64,True);mode=meta["mode"]
    if base%4096 or mode not in MODES or meta.get("elf_sha256")!=ELF_SHA[game] or meta.get("probes")!=manifest_json(game):
        raise ValueError("invalid manifest")
    if meta.get("breakpoint_type")!="hardware" or meta.get("all_stop") is not True:raise ValueError("invalid debugger mode")
    p=manifest(game);seen={};changes=[];errors=[];contradictions=[];marks=[];armed=None;disarmed=None;closed=False;interruptions=0
    setter_lr=base+0xf06fa8+(0x30 if game=="shield" else 0)
    baseline=None;watch_values={}
    def require(cond,msg):
        if not cond:contradictions.append(msg)
    for seq,row in enumerate(rows[1:],1):
        if row.get("seq")!=seq or type(row.get("seq")) is not int or closed:raise ValueError("sequence gap or data after end")
        ev=row.get("event")
        if ev=="end":
            closed=True
            if row.get("failed") is not False:errors.append("capture failed")
            continue
        if ev=="error":errors.append(str(row.get("message","capture error")));continue
        if ev=="interruption":interruptions+=1;continue
        if ev=="mark":
            if row.get("label") not in ("language_visible","role_confirmed","first_save_visible"):raise ValueError("invalid mark")
            marks.append(row);continue
        if ev=="watch_armed":
            if armed or disarmed or "first_setter_after" not in seen or "flag_decision" in seen or mode=="sampled":raise ValueError("invalid watch interval start")
            if row.get("watches")!=watch_json(mode,baseline) or row.get("hardware") is not True:raise ValueError("invalid watch definition")
            armed=row;watch_values={"context_flag":baseline["flag"],"manager_pointer":baseline["manager"],"context_pointer":baseline["context"],"save_manager_pointer":baseline["save_manager"],"status_pointer":baseline["status"]}
            continue
        if ev=="watch_change":
            if not armed or disarmed or row.get("name") not in armed["watches"]:raise ValueError("change outside watch interval")
            name=row["name"];w=armed["watches"][name]
            if row.get("address")!=w["address"] or row.get("width")!=w["width"]:raise ValueError("wrong watch location")
            old=need_uint(row,"old",w["width"]*8);new=need_uint(row,"new",w["width"]*8)
            need_uint(row,"pc",64,True)
            if old!=watch_values[name] or old==new:raise ValueError("invalid watch change")
            watch_values[name]=new;changes.append(row);continue
        if ev=="watch_disarmed":
            if not armed or disarmed or "context_gate" not in seen or "handler" in seen or row.get("watches")!=armed["watches"]:raise ValueError("invalid watch interval end")
            if row.get("hardware") is not True:raise ValueError("watch health unverified")
            disarmed=row;continue
        if ev not in p or len(seen)>=len(STAGES) or ev!=STAGES[len(seen)]:raise ValueError("unexpected checkpoint "+str(ev))
        rva,raw=p[ev]
        if row.get("pc")!=base+rva or row.get("bytes")!=raw or not isinstance(row.get("thread"),str) or not row["thread"]:
            raise ValueError("checkpoint PC/bytes/thread mismatch")
        s=snapshot_check(row.get("snapshot"));seen[ev]=row
        if ev=="load_store":
            need_uint(row,"upper",64,True)
            require(need_uint(row,"load_result",32)==4,"initial LoadResult != 4")
            require(need_uint(row,"state",32)==0,"initial upper state != 0")
        elif ev.endswith("_generator"):
            prefix=ev.split("_")[0]
            require(phase(need_uint(row,"lr"),base)==prefix,"generator caller phase mismatch")
            require(need_uint(row,"context",64,True)==s["context"],"generator Context differs from global Context")
        elif ev.endswith("_rng_before"):
            require(need_uint(row,"length")==4,"RNG length != 4")
            need_uint(row,"buffer",64,True)
            prefix=ev.split("_")[0]
            require(row["thread"]==seen[prefix+"_generator"]["thread"],"RNG thread mismatch")
        elif ev.endswith("_rng_after"):
            prefix=ev.split("_")[0]
            require(need_uint(row,"buffer",64,True)==seen[prefix+"_rng_before"]["buffer"],"RNG buffer mismatch")
            need_uint(row,"rng",32)
            require(row["thread"]==seen[prefix+"_generator"]["thread"],"RNG return thread mismatch")
        elif ev.endswith("_setter_before"):
            prefix=ev.split("_")[0]
            require(need_uint(row,"lr")==setter_lr,"setter return address mismatch")
            require(need_uint(row,"status",64,True)==s["status"],"setter Status differs from global Status")
            require(need_uint(row,"old",32)==s["id32"],"setter old value mismatch")
            require(need_uint(row,"value",32)==seen[prefix+"_rng_after"]["rng"],"RNG/Setter value mismatch")
            require(row["thread"]==seen[prefix+"_generator"]["thread"],"setter thread mismatch")
        elif ev.endswith("_setter_after"):
            prefix=ev.split("_")[0];before=seen[prefix+"_setter_before"]
            require(need_uint(row,"lr")==setter_lr,"setter post LR mismatch")
            require(need_uint(row,"status",64,True)==before["status"]==s["status"],"setter object mismatch")
            require(s["id32"]==before["value"],"setter post value mismatch")
            require(row["thread"]==before["thread"],"setter post thread mismatch")
            if prefix=="first":
                baseline=s
                for earlier in ("first_generator","first_rng_before","first_rng_after","first_setter_before"):
                    for k in IDENTITY:require(seen[earlier]["snapshot"][k]==s[k],k+" changed during first generator at "+earlier)
                require(s["flag"]==0,"Context flag nonzero at first Setter completion")
            else:
                require(before["old"]==baseline["id32"],"second Setter old ID differs from first")
        elif ev=="flag_decision":
            require(need_uint(row,"upper",64,True)==seen["load_store"]["upper"],"upper object changed")
            require(need_uint(row,"state",32)==16,"flag decision outside State16")
            require(need_uint(row,"flag_result",1)==0,"game-clear flag true")
            require(need_uint(row,"load_result",32)==4,"LoadResult changed before flag decision")
            if mode!="sampled" and not armed:errors.append("watch not armed before flag decision")
        elif ev=="request":
            require(need_uint(row,"upper",64,True)==seen["load_store"]["upper"],"request upper object changed")
            require(need_uint(row,"state",32)==16,"request outside State16")
            require(need_uint(row,"load_result",32)==4,"LoadResult changed before request")
            require(need_uint(row,"request",32)==0,"submitted Request != 0")
            need_uint(row,"request_address",64,True)
        elif ev=="selector_before":
            require(need_uint(row,"request_address",64,True)==seen["request"]["request_address"],"request pointer changed")
            require(need_uint(row,"request",32)==seen["request"]["request"],"request copy input mismatch")
            need_uint(row,"second",64,True)
        elif ev=="selector_after":
            require(need_uint(row,"second",64,True)==seen["selector_before"]["second"],"second object changed during copy")
            require(need_uint(row,"request",32)==seen["selector_before"]["request"],"selector copy failed")
        elif ev=="context_gate":
            require(need_uint(row,"second",64,True)==seen["selector_after"]["second"],"context gate second object mismatch")
            require(need_uint(row,"state",32)==0,"Context read outside second State0")
            require(need_uint(row,"manager",64,True)==s["manager"],"context gate manager mismatch")
            require(need_uint(row,"context",64,True)==s["context"],"context gate receiver mismatch")
            require(need_uint(row,"flag_read",8)==0,"actual Context read nonzero")
            require(row["flag_read"]==s["flag"],"Context sampled value differs from actual read")
            require(need_uint(row,"request",32)==0,"selector changed before State0")
        elif ev=="handler":
            require(need_uint(row,"second",64,True)==seen["selector_after"]["second"],"handler second object mismatch")
            require(need_uint(row,"state",32)==2,"handler outside State2")
            require(need_uint(row,"manager",64,True)==s["manager"],"handler manager mismatch")
            require(need_uint(row,"request",32)==0,"handler Request != 0")
        elif ev=="context_set_after":
            require(need_uint(row,"second",64,True)==seen["selector_after"]["second"],"final second object mismatch")
            require(need_uint(row,"context",64,True)==s["context"],"final Context mismatch")
            require(s["flag"]==1,"Context final set not observed")
            require(s["id32"]==seen["second_setter_after"]["snapshot"]["id32"],"ID changed after second Setter")
        if baseline:
            for k in IDENTITY:require(s[k]==baseline[k],k+" changed at "+ev)
            if ev not in ("second_setter_after","context_set_after"):require(s["id32"]==baseline["id32"],"ID differs before second Setter completion at "+ev)
            if ev not in ("context_set_after",):require(s["flag"]==0,"Context flag nonzero at "+ev)
    if not closed:errors.append("capture not closed")
    complete=tuple(seen)==STAGES
    if not complete:errors.append("missing checkpoints")
    if mode!="sampled" and (not armed or not disarmed):errors.append("watch interval incomplete")
    if changes:contradictions.append("observed watched value change during first-to-second Context gate interval")
    first=seen.get("first_setter_after");second=seen.get("second_setter_after")
    integrity_errors=[e for e in errors if e not in ("missing checkpoints","watch interval incomplete")]
    if integrity_errors:verdict="INCOMPLETE"
    elif contradictions:verdict="OBSERVED_MISMATCH_OR_CONTRADICTION"
    elif errors:verdict="INCOMPLETE"
    elif mode=="sampled":verdict="JOINT_GATES_AND_TWO_SETTERS_SAMPLED"
    else:verdict="JOINT_GATES_AND_TWO_SETTERS_WATCHED_INTERVAL"
    return {"source":meta["source"],"game":game,"mode":mode,"verdict":verdict,"complete":complete,"checkpoints":len(seen),
      "first_id32":first["snapshot"]["id32"] if first else None,"second_id32":second["snapshot"]["id32"] if second else None,
      "changed":first["snapshot"]["id32"]!=second["snapshot"]["id32"] if first and second else None,
      "initial_load":seen.get("load_store",{}).get("load_result"),"state16_load":seen.get("request",{}).get("load_result"),
      "state16_flag":seen.get("flag_decision",{}).get("flag_result"),"request":seen.get("request",{}).get("request"),
      "context_gate_flag":seen.get("context_gate",{}).get("flag_read"),"handler_request":seen.get("handler",{}).get("request"),
      "watch_armed":armed,"watch_disarmed":disarmed,"watch_changes":changes,"interruptions":interruptions,"marks":marks,
      "contradictions":list(dict.fromkeys(contradictions)),"errors":errors,
      "persistence":"UNKNOWN","limits":["staged probes are not exhaustive; same addresses do not prove allocation lifetime",
      "watchpoints report value changes only and depend on target fidelity/all-thread coverage",
      "watch interval ends at second Context gate; later flag values sampled",
      "identity mode watches pointer slots, not allocator lifetime or GOT slot writes",
      "fresh profile and UI marks are operator assertions; a single trace is not universal proof",
      "synthetic fixtures are not game observations"]}

def check_elf(game,path):
    from relocated_elf import RelocatedElf
    data=Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest()!=ELF_SHA[game]:raise ValueError("ELF SHA mismatch")
    elf=RelocatedElf(Path(path),[])
    for name,(rva,raw) in manifest(game).items():
        off=elf.offset(rva,4)
        if off is None or data[off:off+4].hex()!=raw:raise ValueError("ELF probe mismatch "+name)
    return {"game":game,"sha256":ELF_SHA[game],"elf_bytes":len(data),"checkpoints":len(STAGES),"unique_addresses":len(set(manifest(game).values())),"probes":manifest_json(game)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trace",nargs="?",type=Path);p.add_argument("--out",type=Path)
    p.add_argument("--elf",type=Path);p.add_argument("--game",choices=list(ELF_SHA))
    a=p.parse_args()
    if a.elf:
        if a.trace or not a.game:p.error("--elf needs --game and no trace")
        r=check_elf(a.game,a.elf)
    else:
        if not a.trace:p.error("provide trace or --elf")
        r=verify([json.loads(x) for x in a.trace.read_text(encoding="utf-8").splitlines() if x.strip()])
        r["trace_sha256"]=hashlib.sha256(a.trace.read_bytes()).hexdigest()
    s=json.dumps(r,indent=2)+"\n"
    if a.out:
        with a.out.open("x",encoding="utf-8") as f:f.write(s)
    print(s,end="")
if __name__=="__main__":main()
