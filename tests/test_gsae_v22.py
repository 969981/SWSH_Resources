import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from scene_orchestrator_audit import gfhash,branch
class SceneOrchestratorTests(unittest.TestCase):
    def test_confirm_names(self):
        self.assertEqual(gfhash(b"State_Intro_Confirm"),0xb39b2bce9e264a18)
        self.assertEqual(gfhash(b"State_Intro_End"),0x0edbb4ddd5ebb9dd)
        self.assertEqual(gfhash(b"State_FromCoToNi"),0xa3d468beb1937441)
    def test_buttons(self):
        self.assertEqual(gfhash(b"button_00"),0x4e037850425419da)
        self.assertEqual(gfhash(b"button_01"),0x4e03795042541b8d)
    def test_branch(self):
        self.assertEqual(branch(0x1000,0x94000001),0x1004)
        self.assertEqual(branch(0x1000,0x17ffffff),0xffc)
        self.assertIsNone(branch(0x1000,0xd65f03c0))
if __name__=="__main__":unittest.main()
