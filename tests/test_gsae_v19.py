import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from context_window_audit import store_width,overlap,reg
class ContextWindowTests(unittest.TestCase):
    def test_halfword_overlap(self):
        self.assertEqual(store_width("strh","wzr, [x8]"),2)
        self.assertTrue(overlap(0x561,2))
        self.assertFalse(overlap(0x561,1))
    def test_pair(self):
        self.assertEqual(store_width("stp","x19, x20, [x0, #0x558]"),16)
        self.assertTrue(overlap(0x558,16))
        self.assertEqual(store_width("stp","q0, q1, [x0]"),32)
    def test_unscaled_and_exclusive(self):
        self.assertEqual(store_width("sturb","w0, [x1, #-1]"),1)
        self.assertEqual(store_width("stlxr","w8, x9, [x0]"),8)
        self.assertIsNone(store_width("ldr","x0, [x1]"))
        self.assertEqual(reg("w21"),"x21")
if __name__=="__main__":unittest.main()
