import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from verify_semantics import address_load,add_imm,str64,witness,balanced_slice
from amx_ui import amx_imports

class V08Tests(unittest.TestCase):
    def test_native_witness(self):
        class Elf:
            def table(self,a):
                return [{"target":"1234"},{"target":"5678"}] if a==0x101120 else []
        # ADRP x8,+0x1000; ADD x8,x8,#0x120; STR x8,[x0,#16]
        rows=[(0x100000,0xb0000008),(0x100004,0x91048108),(0x100008,0xf9000808)]
        self.assertEqual(address_load(rows[0][1],rows[0][0]),(8,0x101000))
        self.assertEqual(add_imm(rows[1][1]),(8,8,0x120))
        self.assertEqual(str64(rows[2][1]),(8,0,16))
        self.assertEqual(witness(rows,Elf())["field_offset"],16)
        self.assertIsNone(witness(rows[:2]+[(0x100008,0xf9000809)],Elf()))
    def test_context_mismatch(self):
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE edges(src,dst,kind,entry,pc,ctx)")
        db.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)",[
            ("a","formal","DIRECT_FORMAL_CANDIDATE","e","1","c1"),
            ("formal","return","LOCAL_SSA","e","2",""),
            ("return","good","DIRECT_RETURN_CANDIDATE","e","1","c1"),
            ("return","bad","DIRECT_RETURN_CANDIDATE","e","3","c2")])
        out=balanced_slice(db,["a"],False)
        self.assertIn("good",out["nodes"]); self.assertNotIn("bad",out["nodes"])
        self.assertGreater(out["blocked"],0)
    def test_amx_records(self):
        data=bytearray(84)
        struct.pack_into("<IHBBHH",data,0,84,0xf1e1,10,10,28,12)
        struct.pack_into("<11I",data,12,84,100,120,140,0,60,60,84,84,84,84)
        struct.pack_into("<III",data,60,0,0,0x0b13a389)
        struct.pack_into("<III",data,72,0,0,0xf9ddf340)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"init.amx";p.write_bytes(data)
            self.assertEqual(amx_imports(p)["records"][0]["native_id_candidate"],"0b13a389")
            self.assertEqual(len(amx_imports(p)["records"]),2)
            p.write_bytes(data[:-1])
            with self.assertRaises(ValueError): amx_imports(p)
if __name__=="__main__": unittest.main()
