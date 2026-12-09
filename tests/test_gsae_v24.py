import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from new_game_gate_audit import load_result,request,next_state,generation,overlaps
class NewGameGateTests(unittest.TestCase):
    def test_missing_main_trade(self):
        self.assertEqual(load_result(4,4),4)
        self.assertEqual(load_result(4,5),5)
        self.assertEqual(load_result(2,4,True),3)
    def test_gate(self):
        self.assertEqual(request(4,0),0)
        self.assertEqual(request(0,0),0)
        self.assertEqual(request(4,1),1)
        self.assertEqual(request(3,0),1)
        self.assertTrue(generation(4,0,0,1))
        self.assertFalse(generation(4,0,1,1))
        self.assertFalse(generation(4,0,0,0))
        self.assertEqual(next_state(1),3)
    def test_pair_overlap(self):
        self.assertTrue(overlaps(0x88,16,0x94,4))
        self.assertFalse(overlaps(0x88,8,0x94,4))
if __name__=="__main__":unittest.main()
