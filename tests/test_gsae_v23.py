import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from post_confirm_audit import display_id,payload_slot,overlaps,TASKS
class PostConfirmTests(unittest.TestCase):
    def test_display_id(self):
        self.assertEqual(display_id(0xffffffff),967295)
        self.assertEqual(display_id(123456789),456789)
    def test_payload_slots(self):
        self.assertEqual(payload_slot(7),0x40)
        self.assertEqual(payload_slot(10),0x58)
        for i in (7,10):self.assertFalse(overlaps(payload_slot(i),8,0xa0,4))
    def test_card_field(self):
        self.assertTrue(overlaps(0x60,0x1c4,0x7c,4))
        self.assertEqual(len(TASKS),6)
if __name__=="__main__":unittest.main()
