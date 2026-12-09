import sys
import tempfile
import unittest
import struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from objects import Origins, UNKNOWN, ENTRY, ElfPointers, memory_defs, alias, op_id, virtual_loads, vtable_stores
from object_analysis import returns_for

def op(i,kind,inputs,out="",block="0",entry="00100000"):
    return {"entry":entry,"block_index":block,"op_index":str(i),"pc":f"{0x100000+i*4:08x}",
            "mnemonic":kind,"inputs":inputs,"output_var":out}
def const(n):
    return {"is_constant":"true","offset_hex":f"{n:x}","size":"8"}

class ObjectTests(unittest.TestCase):
    def test_formal_and_field(self):
        meta={"p":{"formal_slot":"0","is_input":"true","size":"8"},"off":const(0x100)}
        ops=[op(0,"PTRSUB","p,off","field")]
        self.assertEqual(Origins(ops,meta).get("field"),{("formal","0",256)})
    def test_return_substitution(self):
        meta={"p":{"formal_slot":"1","is_input":"true","size":"8"}}
        c=op(0,"CALL","target,p","rv")
        orig=Origins([c],meta,{(c["entry"],c["pc"]):{"targets":["callee"]}},
                     {"callee":{("formal","0",16)}})
        self.assertIn(("formal","1",16),orig.get("rv"))
        self.assertIn(("call_return",op_id(c),0),orig.get("rv"))
    def test_alias_fields(self):
        self.assertFalse(alias(("formal","0",0),8,("formal","0",16),8))
        self.assertTrue(alias(("formal","0",0),8,("formal","1",16),8))
        self.assertTrue(alias(UNKNOWN,0,("formal","0",16),8))
    def test_cfg_memory_phi_and_clobber(self):
        meta={"p":{"formal_slot":"0","is_input":"true","size":"8"},"q":const(4),
              "v":const(123),"load":{"size":"8"}}
        store=op(0,"STORE","ram,p,v",block="1")
        call=op(1,"CALL","target",block="2")
        load=op(2,"LOAD","ram,p","load",block="3")
        edges=[{"from_block":a,"to_block":b} for a,b in [("0","1"),("0","2"),("1","3"),("2","3")]]
        ops=[store,call,load]
        m=memory_defs(ops,edges,Origins(ops,meta),meta)
        use=next(u for u in m["uses"] if u["kind"]=="LOAD_USE")
        self.assertEqual(set(use["may_defs"]),{ENTRY,op_id(store),op_id(call)})
        self.assertTrue(any(u["kind"]=="MEMORY_PHI_CANDIDATE" for u in m["uses"]))
        self.assertFalse(m["truncated"])
    def test_loop_reaches_backedge_store(self):
        meta={"p":const(0x2000),"v":const(7),"load":{"size":"8"}}
        load=op(0,"LOAD","ram,p","load"); store=op(1,"STORE","ram,p,v")
        ops=[load,store]
        m=memory_defs(ops,[{"from_block":"0","to_block":"0"}],Origins(ops,meta),meta)
        self.assertIn(op_id(store),m["uses"][0]["may_defs"])
    def test_readonly_pointer_run_and_virtual_chain(self):
        with tempfile.TemporaryDirectory() as d:
            b=bytearray(0x200)
            b[:6]=b"\x7fELF\x02\x01"
            struct.pack_into("<H",b,18,183); struct.pack_into("<Q",b,32,64)
            struct.pack_into("<HH",b,54,56,1)
            struct.pack_into("<IIQQQQQQ",b,64,1,4,0x100,0x2000,0,0x100,0x100,8)
            struct.pack_into("<QQ",b,0x100,0x3000,0x4000)
            path=Path(d)/"x.elf"; path.write_bytes(b)
            elf=ElfPointers(path,{"00103000","00104000"})
            self.assertEqual(len(elf.table(0x102000)),2)
            meta={"obj":{"formal_slot":"0","is_input":"true","size":"8"},
                  "table":const(0x102000),"slot":const(8),"vptr":{"size":"8"},"fn":{"size":"8"}}
            ops=[op(0,"STORE","ram,obj,table"),op(1,"LOAD","ram,obj","vptr"),
                 op(2,"PTRSUB","vptr,slot","address"),op(3,"LOAD","ram,address","fn"),
                 op(4,"CALLIND","fn,obj")]
            origin=Origins(ops,meta)
            memory=memory_defs(ops,[],origin,meta)
            tables=list(vtable_stores(ops,origin,elf))
            self.assertEqual(len(tables),1)
            hits=list(virtual_loads(ops,origin,memory,tables))
            self.assertEqual([h["target"] for h in hits],["00104000"])
    def test_return_summary(self):
        ops=[op(0,"RETURN","ret,p")]
        meta={"p":{"formal_slot":"2","is_input":"true","size":"8"}}
        self.assertEqual(returns_for(ops,Origins(ops,meta))[0]["origins"],[("formal","2",0)])
if __name__=="__main__": unittest.main()
