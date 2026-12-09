import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from game_clear_flag_audit import flag_hash,NAME,KEY,candidate_sequences,request_model
class GameClearTests(unittest.TestCase):
    def test_hash(self):
        self.assertEqual(flag_hash(NAME),KEY)
        self.assertEqual(flag_hash(""),0xcbf29ce484222645)
    def test_native_sequence(self):
        words=[0xd290b6f5,0xf2a95035,0xf2c17975,0xf2ef6535]
        self.assertEqual(list(candidate_sequences(words)),[(0,3,21,[0,1,2,3])])
        self.assertFalse(list(candidate_sequences(words[:-1])))
    def test_request(self):
        for l in range(6):
            self.assertEqual(request_model(True,l),1)
            self.assertEqual(request_model(False,l),int(l in (2,3)))
if __name__=="__main__":unittest.main()
