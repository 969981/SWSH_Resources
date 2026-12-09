import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from shared_context_audit import imm_access,overlaps
class SharedContextTests(unittest.TestCase):
    def test_verified_byte_instructions(self):
        self.assertEqual(imm_access(0x39546ab6),("read",21,22,0x51a,1))
        self.assertEqual(imm_access(0x39146a88),("write",20,8,0x51a,1))
    def test_overlap(self):
        self.assertEqual(imm_access(0xf9000000|((0x560//8)<<10)),("write",0,0,0x560,8))
        self.assertTrue(overlaps(0x560,8,0x562))
        self.assertFalse(overlaps(0x560,2,0x562))
    def test_not_memory(self):
        self.assertIsNone(imm_access(0x94000000))
if __name__=="__main__":unittest.main()
