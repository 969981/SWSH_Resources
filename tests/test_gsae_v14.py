import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from id_persistence_audit import branch,key_materialization,BLOCK_KEY
class IdentityTests(unittest.TestCase):
    def test_bl_and_tail(self):
        self.assertEqual(branch(0xd86cb8,0x94000432),("BL",0xd87d80))
        self.assertEqual(branch(0x1000,0x17ffffff),("B",0xffc))
        self.assertIsNone(branch(0x1000,0xd63f0100))
    def test_key(self):
        lo=0x52800000|((BLOCK_KEY&65535)<<5)|8
        hi=0x72a00000|((BLOCK_KEY>>16)<<5)|8
        self.assertEqual(key_materialization(lo,hi),BLOCK_KEY)
        self.assertIsNone(key_materialization(lo,hi^1))
        self.assertIsNone(key_materialization(lo|0x80000000,hi))
    def test_reversed_key(self):
        hi=0x52a00000|((BLOCK_KEY>>16)<<5)|8
        lo=0x72800000|((BLOCK_KEY&65535)<<5)|8
        self.assertEqual(key_materialization(hi,lo),BLOCK_KEY)
if __name__=="__main__":unittest.main()
