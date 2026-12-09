import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from semantic import value_set, resolve_call, bindings
from aggregate import traverse

class GSAEV03(unittest.TestCase):
    def test_phi_and_pointer(self):
        meta={"base":{"is_constant":"true","offset_hex":"1000"},
              "delta":{"is_constant":"true","offset_hex":"20"},
              "alt":{"is_constant":"true","offset_hex":"2000"}}
        defs={"ptr":{"mnemonic":"PTRSUB","inputs":"base,delta"},
              "target":{"mnemonic":"MULTIEQUAL","inputs":"ptr,alt"}}
        self.assertEqual(value_set("target",defs,meta),({0x1020,0x2000},True))
        op={"entry":"00000001","pc":"00000010","mnemonic":"CALLIND","inputs":"target,actual"}
        c=resolve_call(op,defs,meta,{"00001020","00002000"})
        self.assertEqual(c["targets"],["00001020","00002000"])
        self.assertTrue(c["complete_value_set"])
        self.assertEqual(len(list(bindings(c,{("00001020",0):["v1"],("00002000",0):["v2"]}))),2)
    def test_load_is_unknown(self):
        self.assertEqual(value_set("x",{"x":{"mnemonic":"LOAD","inputs":"ram,ptr"}},{}),(set(),False))
    def test_cycle_and_partial_phi(self):
        defs={"x":{"mnemonic":"MULTIEQUAL","inputs":"x,k"}}
        self.assertEqual(value_set("x",defs,{"k":{"is_constant":"true","offset_hex":"1000"}}),({4096},False))
    def test_exact_traversal_keeps_reference(self):
        from collections import defaultdict
        ix=defaultdict(list,{"a":[("b",{"pc":"0010"})]})
        r=traverse(ix,"a")
        self.assertEqual(r["nodes"],{"a":0,"b":1})
        self.assertEqual(r["edges"],[{"pc":"0010"}])
if __name__=="__main__":
    unittest.main()
