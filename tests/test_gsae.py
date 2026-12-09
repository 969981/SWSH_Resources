import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("gsae",Path(__file__).resolve().parents[1]/"tools/gsae/gsae.py")
g=importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

class GSAETest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript("""
        CREATE TABLE functions(entry TEXT,min_addr TEXT,max_addr TEXT,is_external INTEGER);
        CREATE TABLE instructions(addr TEXT,mnemonic TEXT);
        CREATE TABLE references_full(from_addr TEXT,to_addr TEXT,ref_type TEXT,is_call INTEGER,is_jump INTEGER);
        INSERT INTO functions VALUES ('00001000','00001000','00001020',0),
        ('00002000','00002000','00002020',0),('00003000','00003000','00003020',0),
        ('00004000','00004000','00004020',1);
        INSERT INTO instructions VALUES ('00001004','bl'),('00002004','bl'),('00003004','b');
        INSERT INTO references_full VALUES ('00001004','00002000','CALL',1,0),
        ('00002004','00003000','CALL',1,0),('00003004','00003000','JUMP',0,1);
        """)
    def tearDown(self):
        self.db.close()
    def test_sharding(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            self.assertEqual(len(g.plan(self.db,p,2)),3)
            m=json.loads((p/"plan.json").read_text())
            self.assertEqual([s["count"] for s in m["shards"]],[2,1])
            for s in m["shards"]:
                self.assertEqual(g.sha(p/s["file"]),s["sha256"])
    def test_reverse_and_forward(self):
        edges=list(g.graph(self.db))
        self.assertEqual(len(edges),2)
        self.assertEqual(g.reach(edges,"00003000",True,3,10)["nodes"],
                         {"00003000":0,"00002000":1,"00001000":2})
        self.assertEqual(g.reach(edges,"00001000",False,3,10)["nodes"],
                         {"00001000":0,"00002000":1,"00003000":2})
        self.assertTrue(g.reach(edges,"00003000",True,1,10)["truncated"])
        self.assertEqual(edges[0]["ownership"],"CANDIDATE_ENVELOPE")
    def test_ssa_scopes(self):
        rows=[{"entry":"a","output_var":"v1","mnemonic":"COPY","inputs":"v0"},
              {"entry":"b","output_var":"v1","mnemonic":"LOAD","inputs":"v2"}]
        records=g.slice_ops(rows,[("a","v1"),("b","v1")])["records"]
        self.assertEqual(len(records),4)
        self.assertEqual(records[1]["boundary"],"MEMORY_UNRESOLVED")
    def test_ui_literal_not_callback(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            b=p/"synthetic.bin"; b.write_bytes(b"abc"+(0x0123456789abcdef).to_bytes(8,"little"))
            r=p/"resource.json"; r.write_text(json.dumps([{"hash":"0123456789ABCDEF","name":"test"}]))
            hit=list(g.ui_hits(b,r))[0]
            self.assertEqual(hit["file_offsets"],[3])
            self.assertEqual(hit["evidence"],"CANDIDATE_RAW_CONSTANT")

if __name__=="__main__":
    unittest.main()
