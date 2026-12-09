import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from load_worker_audit import bl_target, fde_ranges, relative32, merge_result
class WorkerTests(unittest.TestCase):
    def test_verified_calls(self):
        for pc,w in [(0xd86cb8,0x94000432),(0xd86e7c,0x940003c1),(0xd87194,0x940002fb)]:
            self.assertEqual(bl_target(pc,w),0xd87d80)
        self.assertEqual(bl_target(0x1000,0x97ffffff),0xffc)
        self.assertIsNone(bl_target(0x1000,0x14000000))
    def test_fde(self):
        self.assertEqual(fde_ranges("0000 0000 0000 FDE cie=0000 pc=0000000000c86b00..0000000000c87d80",0x100000),[(0xd86b00,0xd87d80)])
    def test_relative32(self):
        self.assertEqual(relative32(0x24122c0,0xfe975ac0),0xd87d80)
    def test_merge(self):
        self.assertEqual(merge_result(2,4,2),3)
        self.assertEqual(merge_result(2,4,3),2)
        self.assertEqual(merge_result(4,0,3),4)
        self.assertEqual(merge_result(0,0,3),0)
if __name__=="__main__": unittest.main()
