import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from joint_lifecycle_trace import ELF_SHA,STAGES,manifest,manifest_json,watch_json,verify

def fixture(game="sword",mode="flag",same=False):
    base=0x7100000000;upper=0x7200100000;second=0x7200200000;req_addr=0x7300000040
    snap={"manager_holder":0x7200000100,"manager":0x7200001000,"context":0x7200002000,
          "save_holder":0x7200000300,"save_manager":0x7200004000,"status":0x7200006000,"flag":0,"id32":0}
    a,b=123456789,123456789 if same else 987654321
    p=manifest(game);lr=base+0xf06fa8+(0x30 if game=="shield" else 0)
    rows=[{"event":"session","schema":"gsae-joint-v25","source":"synthetic","game":game,"base":base,
       "mode":mode,"elf_sha256":ELF_SHA[game],"probes":manifest_json(game),"breakpoint_type":"hardware","all_stop":True}]
    def add(event,**kw):
        row={"event":event,"seq":len(rows),**kw}
        if event in p:row.update(pc=base+p[event][0],bytes=p[event][1],thread="T1",snapshot=snap.copy())
        rows.append(row)
    add("load_store",upper=upper,state=0,load_result=4)
    def gen(prefix,caller,value):
        add(prefix+"_generator",context=snap["context"],lr=base+caller+4)
        add(prefix+"_rng_before",length=4,buffer=0x7300010008)
        add(prefix+"_rng_after",buffer=0x7300010008,rng=value)
        add(prefix+"_setter_before",status=snap["status"],old=snap["id32"],value=value,lr=lr)
        snap["id32"]=value
        add(prefix+"_setter_after",status=snap["status"],lr=lr)
    gen("first",0xc87f18,a)
    w=watch_json(mode,snap)
    if w:add("watch_armed",watches=w,hardware=True)
    add("mark",label="language_visible",manual=True,snapshot=snap.copy())
    add("mark",label="role_confirmed",manual=True,snapshot=snap.copy())
    add("flag_decision",upper=upper,state=16,load_result=4,flag_result=0)
    add("request",upper=upper,state=16,load_result=4,request_address=req_addr,request=0)
    add("selector_before",second=second,request_address=req_addr,request=0)
    add("selector_after",second=second,request=0)
    add("context_gate",second=second,state=0,manager=snap["manager"],context=snap["context"],flag_read=0,request=0)
    if w:add("watch_disarmed",watches=w,hardware=True)
    add("handler",second=second,state=2,manager=snap["manager"],request=0)
    gen("second",0xc8b5a4,b)
    snap["flag"]=1
    add("context_set_after",second=second,context=snap["context"])
    add("end",failed=False,completed=True)
    return rows

def event(r,n):return next(x for x in r if x["event"]==n)
def renumber(r):
    for i,row in enumerate(r[1:],1):row["seq"]=i
    return r

class JointLifecycleTests(unittest.TestCase):
    def test_dual_all_modes(self):
        for game in ELF_SHA:
            for mode in ("sampled","flag","identity"):
                r=verify(fixture(game,mode))
                self.assertEqual(r["verdict"],"JOINT_GATES_AND_TWO_SETTERS_"+("SAMPLED" if mode=="sampled" else "WATCHED_INTERVAL"))
                self.assertEqual(r["checkpoints"],18);self.assertEqual(r["source"],"synthetic")
                self.assertEqual(r["persistence"],"UNKNOWN")
                self.assertTrue(r["changed"])
    def test_same_value_two_setters(self):
        r=verify(fixture(same=True))
        self.assertFalse(r["changed"]);self.assertEqual(r["verdict"],"JOINT_GATES_AND_TWO_SETTERS_WATCHED_INTERVAL")
    def test_transient_flag_change(self):
        r=fixture();i=r.index(event(r,"flag_decision"));a=event(r,"watch_armed")["watches"]["context_flag"]["address"]
        r[i:i]=[{"event":"watch_change","name":"context_flag","address":a,"width":1,"old":0,"new":1,"pc":0x7100100000},
                 {"event":"watch_change","name":"context_flag","address":a,"width":1,"old":1,"new":0,"pc":0x7100100004}]
        v=verify(renumber(r));self.assertEqual(v["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION");self.assertEqual(len(v["watch_changes"]),2)
    def test_identity_change(self):
        r=fixture();event(r,"context_gate")["snapshot"]["manager"]+=0x1000
        self.assertEqual(verify(r)["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION")
    def test_nonzero_request_at_handler(self):
        r=fixture();event(r,"handler")["request"]=1
        self.assertEqual(verify(r)["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION")
    def test_load_change(self):
        r=fixture();event(r,"request")["load_result"]=2
        self.assertEqual(verify(r)["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION")
    def test_game_clear(self):
        r=fixture();event(r,"flag_decision")["flag_result"]=1
        self.assertEqual(verify(r)["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION")
    def test_rng_mismatch(self):
        r=fixture();event(r,"second_rng_after")["rng"]=0
        self.assertEqual(verify(r)["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION")
    def test_wrong_phase(self):
        r=fixture();event(r,"second_generator")["lr"]=r[0]["base"]+0xc87f18+4
        self.assertEqual(verify(r)["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION")
    def test_missing_watch_coverage(self):
        r=[x for x in fixture() if x["event"] not in ("watch_armed","watch_disarmed")]
        self.assertEqual(verify(renumber(r))["verdict"],"INCOMPLETE")
    def test_fake_watch_address(self):
        r=fixture();event(r,"watch_armed")["watches"]["context_flag"]["address"]+=1
        with self.assertRaises(ValueError):verify(r)
    def test_no_final_set(self):
        r=fixture()[:-2];r.append({"event":"end","failed":False})
        self.assertEqual(verify(renumber(r))["verdict"],"INCOMPLETE")
    def test_wrong_bytes(self):
        r=fixture();event(r,"context_gate")["bytes"]="00000000"
        with self.assertRaises(ValueError):verify(r)
    def test_out_of_order(self):
        r=fixture();i=r.index(event(r,"request"));r[i],r[i+1]=r[i+1],r[i]
        with self.assertRaises(ValueError):verify(renumber(r))
    def test_wrong_context_at_gate(self):
        r=fixture();event(r,"context_gate")["context"]+=8
        self.assertEqual(verify(r)["verdict"],"OBSERVED_MISMATCH_OR_CONTRADICTION")
    def test_bad_sequence(self):
        r=fixture();r[3]["seq"]=99
        with self.assertRaises(ValueError):verify(r)
if __name__=="__main__":unittest.main()
