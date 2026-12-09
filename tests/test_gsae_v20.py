import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from scene_context_audit import covers,load_provenance,COMPONENTS
class SceneContextTests(unittest.TestCase):
    def test_global_chain(self):
        self.assertEqual(load_provenance("slot",0),("holder",0))
        self.assertEqual(load_provenance("holder",0),("manager",0))
        self.assertEqual(load_provenance("manager",0x90),("context",0))
        self.assertIsNone(load_provenance("context",0x90))
    def test_overlap(self):
        self.assertTrue(covers(0x561,2,0x562))
        self.assertTrue(covers(0x88,16,0x90,8))
        self.assertFalse(covers(0x98,8,0x90,8))
    def test_components(self):
        self.assertEqual(len({v[2] for v in COMPONENTS.values()}),4)
        self.assertEqual(COMPONENTS["LangSelect"][3],0x600)
if __name__=="__main__":unittest.main()
