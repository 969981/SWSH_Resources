import sys
import struct
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from relocated_elf import RelocatedElf
from interproc import local_summary, wrappers, solve, memory_edges, lifecycle
from objects import UNKNOWN, op_id

def op(i,k,args,out="",entry="00101000"):
    return {"entry":entry,"pc":f"{0x101000+i*4:08x}","block_index":"0","op_index":str(i),"mnemonic":k,"inputs":args,"output_var":out}
def direct(target): return {"kind":"CALL","targets":[target],"evidence":"NATIVE_DIRECT_REFERENCE"}
def formal(slot): return {"formal_slot":str(slot),"is_input":"true","size":"8"}
def constant(n): return {"is_constant":"true","offset_hex":f"{n:x}","size":"8"}

class V06Tests(unittest.TestCase):
    def test_relocated_writable_relro(self):
        b=bytearray(0x500)
        b[:6]=b"\x7fELF\x02\x01"; struct.pack_into("<H",b,18,183)
        struct.pack_into("<Q",b,32,64); struct.pack_into("<HH",b,54,56,3)
        struct.pack_into("<IIQQQQQQ",b,64,1,6,0x200,0x2000,0,0x300,0x300,8)
        struct.pack_into("<IIQQQQQQ",b,120,0x6474e552,4,0x200,0x2000,0,16,16,8)
        struct.pack_into("<IIQQQQQQ",b,176,2,6,0x300,0x2100,0,64,64,8)
        for i,(k,v) in enumerate([(7,0x2180),(8,48),(9,24),(0,0)]):
            struct.pack_into("<qQ",b,0x300+i*16,k,v)
        struct.pack_into("<QQq",b,0x380,0x2000,1027,0x3000)
        struct.pack_into("<QQq",b,0x398,0x2008,1027,0x4000)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.elf"; p.write_bytes(b)
            elf=RelocatedElf(p,{"00103000","00104000"})
            self.assertEqual([x["target"] for x in elf.table(0x102000)],["00103000","00104000"])
            self.assertEqual(elf.table(0x102000)[0]["source"],"RELOCATION_RELRO")
            self.assertEqual(elf.stats["resolved_relocations"],2)
    def test_interprocedural_field_binding(self):
        callee={"entry":"b","effects":[("STORE","formal","0",16,4)],"unknown":False,"calls":[],"returns":[]}
        caller={"entry":"a","effects":[],"unknown":False,"calls":[{"target":"b","pc":"p","args":[[("formal","1",32)]]}],"returns":[]}
        state,rounds,ok=solve({"a":caller,"b":callee})
        self.assertTrue(ok)
        self.assertEqual(state["a"],({("STORE","formal","1",48,4)},False))
        self.assertEqual(list(memory_edges(caller,state))[0]["location"],["formal","1",48])
    def test_unknown_call_and_budget(self):
        caller={"entry":"a","effects":[],"unknown":False,"calls":[{"target":None,"pc":"p","args":[]}],"returns":[]}
        state,_,_=solve({"a":caller})
        self.assertTrue(state["a"][1])
        self.assertEqual(list(memory_edges(caller,state))[0]["kind"],"UNKNOWN_CLOBBER")
        state,_,ok=solve({"a":caller},max_rounds=0)
        self.assertFalse(ok); self.assertTrue(state["a"][1])
    def test_wrapper_and_lifetime(self):
        ops=[op(0,"CALL","t,n","obj"),op(1,"RETURN","ret,obj")]
        calls={(ops[0]["entry"],ops[0]["pc"]):direct("malloc")}
        meta={"n":constant(32),"obj":{"size":"8"}}
        s=local_summary("00101000",ops,meta,calls,{"malloc":"malloc"})
        alloc,evidence=wrappers({"00101000":s},{"malloc":"malloc"})
        self.assertIn("00101000",alloc); self.assertEqual(evidence["00101000"],["malloc"])
        events=list(lifecycle(ops,meta,calls,alloc,set(),{}))
        self.assertEqual([x["event"] for x in events],["ALLOCATE_CANDIDATE","RETURN_ESCAPE_CANDIDATE"])
        s["returns"].append([UNKNOWN])
        self.assertNotIn("00101000",wrappers({"00101000":s},{"malloc":"malloc"})[0])
if __name__=="__main__": unittest.main()
