import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from startup_graph import audit
class StartupTests(unittest.TestCase):
    def run_case(self,ins):
        body={"instructions":[[f"{0x1000+i*4:08x}","",m,d] for i,(m,d) in enumerate(ins)]}
        return audit(body,{"cases":[{"state":0,"target":"00001000"}]})[0]
    def test_store(self):
        r=self.run_case([("mov","mov w8,#0x3"),("str","str w8,[x25]"),("ret","ret")])
        self.assertEqual(r["writes"][0]["value"],3)
    def test_alias_kill(self):
        r=self.run_case([("adrp","adrp x25,0x2000"),("mov","mov w8,#0x3"),("str","str w8,[x25]"),("ret","ret")])
        self.assertFalse(r["writes"]);self.assertEqual(len(r["unresolved_stores"]),1)
    def test_equal_branch(self):
        r=self.run_case([("cmp","cmp w8,#0x3"),("b.ne","b.ne 0x00001010"),("str","str w8,[x25]"),("ret","ret"),("ret","ret")])
        self.assertEqual(r["writes"][0]["value"],3);self.assertIn("no_write",r["returns"])
    def test_call_clobber(self):
        r=self.run_case([("mov","mov w8,#0x3"),("bl","bl 0x00d87d80"),("str","str w8,[x25]"),("ret","ret")])
        self.assertFalse(r["writes"]);self.assertEqual(r["dispatch_calls"],["00001004"])
if __name__=="__main__":unittest.main()
