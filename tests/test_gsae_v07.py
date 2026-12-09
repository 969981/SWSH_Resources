import sys
import sqlite3
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/gsae"))
from joint import paths, edges_for, bounded_slice, mnode, vnode
from heap_graph import cross_heap_edges
from objects import op_id

def op(i,k,a,out="",entry="00100000"):
    return {"entry":entry,"pc":f"{0x100000+i*4:08x}","block_index":"0","op_index":str(i),"mnemonic":k,"inputs":a,"output_var":out}
def const(n): return {"size":"8","is_constant":"true","offset_hex":f"{n:x}"}
def formal(i): return {"size":"8","formal_slot":str(i),"is_input":"true"}

class JointTests(unittest.TestCase):
    def test_pointer_chain_deref_not_add(self):
        meta={"p":formal(0),"a":const(16),"b":const(256),"t":{"size":"8"},"q":{"size":"8"},"f":{"size":"8"}}
        ops=[op(0,"PTRSUB","p,a","t"),op(1,"LOAD","ram,t","q"),op(2,"PTRSUB","q,b","f")]
        self.assertEqual(paths("f",{r["output_var"]:r for r in ops},meta),{("formal","0",(("ADD",16),("DEREF",8),("ADD",256)))})
    def test_actual_formal_return_and_memory_edges(self):
        e="00100000"; target="00101000"
        ops=[op(0,"CALL","t,p","ret"),op(1,"STORE","ram,p,ret"),op(2,"LOAD","ram,p","v")]
        call={(e,ops[0]["pc"]):{"kind":"CALL","targets":[target],"evidence":"NATIVE_DIRECT_REFERENCE"}}
        mem={"uses":[{"id":op_id(ops[2]),"result":"v","pc":ops[2]["pc"],"definitions":[op_id(ops[1])]}]}
        edges=list(edges_for(e,ops,{"p":formal(0)},mem,call))
        self.assertTrue(any(x[2]=="DIRECT_FORMAL_CANDIDATE" for x in edges))
        self.assertTrue(any(x[0]==f"return:{target}:0" and x[1]==vnode(e,"ret") for x in edges))
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE edges(src,dst,kind,entry,pc,ctx)")
        db.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)",edges)
        r=bounded_slice(db,[vnode(e,"v")],True)
        self.assertIn(mnode(e,op_id(ops[1])),r["nodes"])
        self.assertIn(f"return:{target}:0",r["nodes"])
    def test_cross_heap_candidate(self):
        db=sqlite3.connect(":memory:")
        db.executescript("""
        CREATE TABLE edges(src,dst,kind,entry,pc,ctx);
        CREATE TABLE formal_fields(entry,slot,off,width,kind,node,pc);
        CREATE TABLE heap_bindings(caller,pc,callee,slot,site,off);
        CREATE TABLE heap_cells(site,off,width,kind,node,entry,pc,ctx);
        INSERT INTO formal_fields VALUES('ctor','0',16,8,'STORE','store','p1'),('reader','0',16,8,'LOAD','load','p2');
        INSERT INTO heap_bindings VALUES('factory','a','ctor','0','heap1',8),('factory','b','reader','0','heap1',8);
        """)
        stats=cross_heap_edges(db)
        self.assertEqual(stats["heap_cross_edges"],1)
        self.assertEqual(db.execute("SELECT src,dst FROM edges").fetchone(),("store","load"))
    def test_unknown_call(self):
        e="00100000"; ops=[op(0,"CALLIND","x,p","ret")]
        self.assertTrue(any(x[2]=="UNKNOWN_CALL" for x in edges_for(e,ops,{},{"uses":[]},{})))
if __name__=="__main__": unittest.main()
