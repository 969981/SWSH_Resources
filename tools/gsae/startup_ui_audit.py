"""V0.12 UI evidence audit, no inferred screen names from adjacency alone."""
import argparse,json,re,bisect
from pathlib import Path
from collections import defaultdict,deque
from gsae import sha,ELF_SHA,connect,dump
from relocated_elf import RelocatedElf
from load_worker_audit import fde_ranges
import subprocess

TERMS=("player_select","language_select","startup_demo","playerselect","languageselect","save_data","savedata")
def owners(ranges):
    starts=[x[0] for x in ranges]; ends=[]
    for a,b in ranges: ends.append(max(b,ends[-1] if ends else b))
    def get(pc):
        i=bisect.bisect_right(starts,pc)-1; out=[]
        while i>=0 and ends[i]>pc:
            a,b=ranges[i]
            if a<=pc<b:out.append((a,b))
            i-=1
        return out
    return get

def main():
    p=argparse.ArgumentParser()
    for n in ("elf","db","graph","out"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--game",choices=["sword","shield"],required=True);a=p.parse_args()
    expected={"sword":"a77e2baae0569dd89cfa00dfb9ad00afc3ee8ac6cfd87a581634050341fa23cb","shield":"09b44efe8ed635b265ca8aaef76c1abecfa4fa979882fe57045385e65d1f4164"}
    if sha(a.elf)!=ELF_SHA[a.game] or sha(a.db)!=expected[a.game]:raise ValueError("source hash mismatch")
    graph=json.loads(a.graph.read_text()); a.out.mkdir(parents=True,exist_ok=False)
    with connect(a.db) as db:
        known=[r[0] for r in db.execute("SELECT entry FROM functions WHERE is_external=0")]
        elf=RelocatedElf(a.elf,known)
        ranges=fde_ranges(subprocess.run(["readelf","--debug-dump=frames",str(a.elf)],capture_output=True,text=True,check=True).stdout,elf.base)
        get=owners(ranges); rel_by_target=defaultdict(list)
        for va,(typ,val) in elf.reloc.items():
            if val is not None:rel_by_target[val+elf.base].append(va+elf.base)
        literals=[]
        # Exact ASCII substring, recover surrounding printable bytes only.
        lower=elf.data.lower()
        for term in TERMS:
            pos=0
            while True:
                pos=lower.find(term.encode(),pos)
                if pos<0:break
                for va,off,fs,ms,flags in elf.loads:
                    if not(off<=pos<off+fs) or flags&1:continue
                    lo=pos; hi=pos+len(term)
                    while lo>off and pos-lo<192 and 32<=elf.data[lo-1]<127:lo-=1
                    while hi<off+fs and hi-lo<384 and 32<=elf.data[hi]<127:hi+=1
                    addr=va+lo-off+elf.base
                    record={"term":term,"literal":elf.data[lo:hi].decode("ascii"),"address":f"{addr:08x}","refs":[]}
                    targets={addr,*rel_by_target.get(addr,[])}
                    for target in sorted(targets):
                        for pc,kind in db.execute("SELECT from_addr,ref_type FROM references_full WHERE to_addr=?",(f"{target:08x}",)):
                            try: own=get(int(pc,16))
                            except ValueError:own=[]
                            record["refs"].append({"pc":pc,"type":kind,"via":f"{target:08x}","fde_entries":[f"{x:08x}" for x,y in own]})
                    literals.append(record)
                pos+=len(term)
        # FDE-backed direct call neighborhood. No indirect or data-flow proof.
        target_entries={e for r in literals for ref in r["refs"] for e in ref["fde_entries"]}
        memo={}
        def children(entry):
            if entry in memo:return memo[entry]
            pc=int(entry,16); rr=[(x,y) for x,y in get(pc) if x==pc]
            if len(rr)!=1:return []
            lo,hi=rr[0]
            rows=db.execute("SELECT DISTINCT to_addr FROM references_full WHERE from_addr>=? AND from_addr<? AND is_call=1",(f"{lo:08x}",f"{hi:08x}"))
            memo[entry]=sorted({r[0] for r in rows if r[0] and re.fullmatch(r"[0-9a-f]{8}",r[0])});return memo[entry]
        reach=[]
        for s in graph:
            q=deque((c["target"][2:], [c["target"][2:]]) for c in s["calls"] if c["target"].startswith("0x"))
            seen=set(); hits=[]
            while q and len(seen)<2500:
                e,path=q.popleft()
                if e in seen:continue
                seen.add(e)
                if e in target_entries:hits.append(path)
                if len(path)<4:q.extend((n,path+[n]) for n in children(e) if n not in seen)
            reach.append({"state":s["state"],"visited":len(seen),"truncated":bool(q),"paths":hits})
        slots=[]
        for slot in rel_by_target.get(0xd86c60,[]):
            neighbors=[]
            for off in range(-64,65,8):
                ptr=elf.reloc.get(slot+off-elf.base)
                if ptr and ptr[1] is not None:neighbors.append({"offset":off,"target":f"{ptr[1]+elf.base:08x}"})
            slots.append({"slot":f"{slot:08x}","neighbors":neighbors})
        dump(a.out/"ui_literal_refs.json",literals)
        dump(a.out/"state_ui_call_candidates.json",reach)
        dump(a.out/"upper_callback_slots.json",slots)
        summary={"game":a.game,"literal_hits":len(literals),"literal_ref_functions":len(target_entries),"states_with_candidate_paths":[r["state"] for r in reach if r["paths"]],"relocated_upper_slots":len(slots),"truncated_states":[r["state"] for r in reach if r["truncated"]],"screen_mapping":"UNKNOWN","save_persistence":"UNKNOWN"}
        dump(a.out/"summary.json",summary); print(json.dumps(summary))
if __name__=="__main__":main()
