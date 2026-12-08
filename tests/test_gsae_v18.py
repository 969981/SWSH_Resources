import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from runtime_id_trace import ELF_SHA,probes,phase,verify

def fixture(game="sword",profile="core",second=True,same_value=False,other_object=False):
    base=0x7100000000;status=0x7200010000;points=probes(game,profile)
    rows=[{"event":"session","schema":"gsae-id-v18","source":"synthetic","game":game,"profile":profile,
           "base":base,"elf_sha256":ELF_SHA[game],"probes":{k:{"rva":v[0],"bytes":v[1]} for k,v in points.items()}}]
    def append(event,**kw):
        row={"event":event,"seq":len(rows),**kw}
        if event in points:row.update(pc=base+points[event][0],bytes=points[event][1],thread="thread1")
        rows.append(row)
    def gen(caller,obj,old,new):
        lr=base+0xf06fa8+(0x30 if game=="shield" else 0)
        append("generator",lr=base+caller+4)
        if profile=="full":
            append("rng_before",length=4);append("rng_after",rng=new)
        append("setter_before",status=obj,old=old,value=new,lr=lr)
        append("setter_after",status=obj,id32=new,lr=lr)
    append("mark",label="before_first_startup")
    gen(0xc87f18,status,0,123456789)
    append("mark",label="language_visible",status=status,id32=123456789)
    append("mark",label="role_confirmed",status=status,id32=123456789)
    append("request",request=0,load_result=4)
    if second:gen(0xc8b5a4,status+(0x1000 if other_object else 0),123456789,123456789 if same_value else 987654321)
    append("serialize",status=status,id32=987654321 if second else 123456789)
    append("end",failed=False)
    return rows

class RuntimeIDTests(unittest.TestCase):
    def test_dual_version_probes(self):
        self.assertEqual(len(probes("sword")),5)
        self.assertEqual(len(probes("shield","full")),22)
        self.assertEqual(probes("shield")["setter_before"],(0x1424d20,"010001b9"))
    def test_two_writes(self):
        for game in ELF_SHA:
            for profile in ("core","full"):
                r=verify(fixture(game,profile))
                self.assertEqual(r["verdict"],"TWO_WRITES_CHANGED_AFTER_MANUAL_UI_MARKS")
                self.assertEqual(r["source"],"synthetic")
                self.assertEqual(len(r["writes"]),2)
    def test_one_not_exclusive(self):
        self.assertEqual(verify(fixture(second=False))["verdict"],"ONE_OBSERVED_WRITE_NOT_EXCLUSIVE")
    def test_same_value(self):
        self.assertEqual(verify(fixture(same_value=True))["verdict"],"TWO_WRITES_SAME_VALUE")
    def test_other_object(self):
        self.assertEqual(verify(fixture(other_object=True))["verdict"],"NO_MATCHING_PAIR")
    def test_bad_instruction(self):
        r=fixture();next(x for x in r if x["event"]=="generator")["bytes"]="00000000"
        with self.assertRaises(ValueError):verify(r)
    def test_bad_post_state(self):
        r=fixture();next(x for x in r if x["event"]=="setter_after")["id32"]=0
        self.assertEqual(verify(r)["verdict"],"INCOMPLETE_OR_INVALID")
    def test_unclosed(self):
        self.assertEqual(verify(fixture()[:-1])["verdict"],"INCOMPLETE_OR_INVALID")
    def test_missing_rng(self):
        r=[x for x in fixture(profile="full") if x["event"]!="rng_after"]
        for i,x in enumerate(r[1:],1):x["seq"]=i
        self.assertEqual(verify(r)["verdict"],"INCOMPLETE_OR_INVALID")
    def test_missing_ui(self):
        r=[x for x in fixture() if x.get("label")!="role_confirmed"]
        for i,x in enumerate(r[1:],1):x["seq"]=i
        self.assertEqual(verify(r)["verdict"],"TWO_WRITES_CHANGED_SAME_STATUS")
if __name__=="__main__":unittest.main()
