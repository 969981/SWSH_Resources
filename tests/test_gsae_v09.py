import sys,struct,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from pawn_vm import native_hash,expand,decode,dispatch_guard
from pawn_audit import registry_pairs,reverse_paths
from collections import defaultdict

class PawnTests(unittest.TestCase):
    def test_hash(self):
        self.assertEqual(native_hash("_Suspend"),"0b13a389")
        self.assertEqual(native_hash("GetPublicRand"),"2919f06a")
    def test_compact(self):
        self.assertEqual(expand(bytes([0,0x81,0,0x7f,0xc0,0]),32),[0,128,-1,-8192])
        with self.assertRaises(ValueError): expand(b"\x80",8)
    def test_decode(self):
        # Packed HALT 0, SYSREQ.N 0, 8, HALT.P 0. Encode signed groups.
        def compact(x):
            a=[x&127]; x>>=7
            while not ((x==0 and not a[-1]&64) or (x==-1 and a[-1]&64)):
                a.append(x&127); x>>=7
            return bytes([n|128 for n in a[:0:-1]]+[a[0]])
        cells=[210,135,0,8,210]; body=b"".join(compact(x) for x in cells)
        cod=72; data=bytearray(cod)
        struct.pack_into("<IHBBHH",data,0,cod+len(body),0xf1e1,10,10,28,12)
        struct.pack_into("<11I",data,12,cod,cod+40,cod+40,cod+80,8,60,60,72,72,72,72)
        struct.pack_into("<III",data,60,0,0,int(native_hash("_Suspend"),16))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.amx"; p.write_bytes(data+body)
            report=decode(p)
            self.assertTrue(report["complete_decode"])
            self.assertEqual(report["native_calls"][0]["native_id"],"0b13a389")
            self.assertIn(8,report["reachable_from_entry"])
    def test_guard(self):
        self.assertFalse(dispatch_guard(2,0)["generator_branch"])
        self.assertTrue(dispatch_guard(3,0)["existing_id_read_branch"])
        self.assertTrue(dispatch_guard(4,1)["state4_reset"])
        self.assertTrue(dispatch_guard(4,1)["generator_branch"])
    def test_relocated_registry(self):
        class Elf:
            base=0x100000
            data=b"_Suspend\0"
            loads=[(0x500,0,9,9,4)]
            reloc={0x100:(1027,0x500),0x108:(1027,0x800)}
            def offset(self,va,n): return va-0x500 if 0x500<=va and va+n<=0x509 else None
            def pointer(self,a): return (0x100800,"RELOCATION_RELRO") if a==0x100108 else None
        self.assertEqual(list(registry_pairs(Elf(),{"0b13a389"}))[0]["name"],"_Suspend")
    def test_reverse_paths(self):
        rev=defaultdict(set,{"c":{"b"},"b":{"a"}})
        paths,cut=reverse_paths(rev,"c")
        self.assertEqual(paths["a"],["a","b","c"])
if __name__=="__main__": unittest.main()
