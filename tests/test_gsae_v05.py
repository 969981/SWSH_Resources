import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from fields import FieldOrigins, field_memory, analyze_fields, allocator_kind, allocations, constructor_candidates, construction_calls
from objects import UNKNOWN, ENTRY, op_id

def op(i,kind,inputs,out="",block="0"):
    return {"entry":"00100000","pc":f"{0x100000+i*4:08x}","block_index":block,
            "op_index":str(i),"mnemonic":kind,"inputs":inputs,"output_var":out}
def c(n,size=8): return {"is_constant":"true","offset_hex":f"{n:x}","size":str(size)}
def p(slot): return {"is_input":"true","formal_slot":str(slot),"size":"8"}
def v(size=8): return {"size":str(size)}

class FieldTests(unittest.TestCase):
    def test_strong_update_and_field_separation(self):
        meta={"p":p(0),"off":c(16),"f":v(),"a":c(1),"b":c(2),"out":v(),"other":v()}
        ops=[op(0,"PTRSUB","p,off","f"),op(1,"STORE","ram,p,a"),
             op(2,"STORE","ram,p,b"),op(3,"LOAD","ram,p","out"),
             op(4,"LOAD","ram,f","other")]
        m,loaded=field_memory(ops,[],FieldOrigins(ops,meta),meta)
        self.assertEqual(m["uses"][0]["definitions"],[op_id(ops[2])])
        self.assertEqual(m["uses"][1]["definitions"],[ENTRY])
        self.assertEqual(loaded["out"],{("constant","",2)})
        self.assertEqual(m["strong_updates"],2)
    def test_weak_alias_and_call(self):
        meta={"p":p(0),"q":p(1),"a":c(1),"b":c(2),"out":v()}
        ops=[op(0,"STORE","ram,p,a"),op(1,"STORE","ram,q,b"),
             op(2,"CALL","target"),op(3,"LOAD","ram,p","out")]
        m,loaded=field_memory(ops,[],FieldOrigins(ops,meta),meta)
        self.assertEqual(set(m["uses"][0]["definitions"]),{op_id(x) for x in ops[:3]})
        self.assertIn(UNKNOWN,loaded["out"])
    def test_phi_and_partial_store(self):
        meta={"p":p(0),"a":c(1),"b":c(2,4),"out":v()}
        ops=[op(0,"STORE","ram,p,a",block="1"),op(1,"STORE","ram,p,b",block="2"),
             op(2,"LOAD","ram,p","out",block="3")]
        edges=[{"from_block":a,"to_block":b} for a,b in [("0","1"),("0","2"),("1","3"),("2","3")]]
        m,loaded=field_memory(ops,edges,FieldOrigins(ops,meta),meta)
        self.assertEqual(len(m["phis"]),1)
        self.assertEqual(set(m["uses"][0]["definitions"]),{ENTRY,op_id(ops[0]),op_id(ops[1])})
        self.assertIn(UNKNOWN,loaded["out"])
    def test_loaded_member_pointer(self):
        meta={"p":p(0),"q":p(1),"n":c(8),"tmp":v(),"field":v(),"r":v()}
        ops=[op(0,"STORE","ram,p,q"),op(1,"LOAD","ram,p","tmp"),
             op(2,"PTRSUB","tmp,n","field"),op(3,"LOAD","ram,field","r")]
        origin,m=analyze_fields(ops,[],meta,{}, {}, {})
        self.assertIn(("formal","1",8),origin.get("field"))
        self.assertIn(UNKNOWN,origin.get("field"))
    def test_heap_and_constructor_link(self):
        meta={"n":c(32),"obj":v()}
        ops=[op(0,"CALL","malloc,n","obj"),op(1,"CALL","ctor,obj")]
        calls={(x["entry"],x["pc"]):{"kind":"CALL","targets":[target],"evidence":"NATIVE_DIRECT_REFERENCE"}
               for x,target in zip(ops,["malloc","ctor"])}
        origin=FieldOrigins(ops,meta,calls,allocators={"malloc":"malloc"})
        self.assertEqual(len(list(allocations(ops,meta,calls,{"malloc":"malloc"},origin))),1)
        self.assertEqual(len(list(construction_calls(ops,calls,origin,{"ctor"}))),1)
        self.assertIn(UNKNOWN,origin.get("obj"))
        self.assertIsNone(allocator_kind("new_game"))
        self.assertEqual(allocator_kind("_Znwm"),"_Znwm")
    def test_constructor_candidate(self):
        tables=[{"entry":"a","pc":"b","table_address":"c","object_locations":[("formal","0",0)]}]
        defs={"d":{"kind":"STORE","locations":[("formal","0",0),("formal","0",16)]}}
        row=list(constructor_candidates(tables,{"definitions":defs}))[0]
        self.assertEqual(row["field_offsets"],[0,16])
        self.assertIn("DESTRUCTOR",row["evidence"])
    def test_budget_explicit(self):
        meta={"p":p(0),"out":v()}
        ops=[op(0,"LOAD","ram,p","out")]
        m,_=field_memory(ops,[],FieldOrigins(ops,meta),meta,max_cells=0)
        self.assertTrue(m["truncated"])
if __name__=="__main__": unittest.main()
