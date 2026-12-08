import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from first_save_audit import table_use,walk
class FirstSaveTests(unittest.TestCase):
    def test_table_load(self):
        self.assertEqual(table_use(0xf000cc88,0xf942ad08,0xd8b80c),("LDR",8,0x271e558))
    def test_mismatch(self):
        self.assertIsNone(table_use(0xf000cc88,0xf942ad28,0xd8b80c))
    def test_paths(self):
        p,cut=walk({1:[(2,16,"BL")],2:[(3,20,"B")],3:[(1,24,"BL")]},[1],depth=2)
        self.assertEqual(p[3],[(1,16,2,"BL"),(2,20,3,"B")])
        self.assertFalse(cut)
        p,cut=walk({1:[(2,16,"BL")],2:[(3,20,"B")]},[1],depth=1)
        self.assertTrue(cut)
        self.assertNotIn(3,p)
if __name__=="__main__":unittest.main()
