"""Cross-function heap-cell candidates from direct actual/formal bindings."""
from collections import defaultdict
from fields import direct_target
from joint import mnode

def heap_bindings(entry,ops,origin,calls):
    for op in ops:
        if op["mnemonic"]!="CALL": continue
        callee=direct_target(calls.get((entry,op["pc"]),{}))
        if not callee: continue
        for slot,var in enumerate(op["inputs"].split(",")[1:]):
            for k,site,off in origin.get(var):
                if k=="heap_site":
                    yield (entry,op["pc"],callee,str(slot),site,off)

def cross_heap_edges(db,cap=128):
    """Exact symbolic site/field/width candidates, no ordering or alias proof.
    Cap Cartesian products explicitly. Allocation sites summarize instances.
    """
    counts={"heap_cells":0,"heap_cross_edges":0,"heap_cells_truncated":0}
    db.executescript("""
    CREATE INDEX field_formal_idx ON formal_fields(entry,slot);
    INSERT INTO heap_cells
      SELECT b.site,b.off+f.off,f.width,f.kind,f.node,f.entry,f.pc,
             b.caller||':'||b.pc||'>'||b.callee
      FROM heap_bindings b JOIN formal_fields f ON f.entry=b.callee AND f.slot=b.slot
      WHERE f.width>0;
    CREATE INDEX heap_cell_idx ON heap_cells(site,off,width,kind);
    """)
    groups=db.execute("SELECT site,off,width,SUM(kind='STORE'),SUM(kind='LOAD') FROM heap_cells GROUP BY site,off,width")
    for site,off,width,ns,nl in groups:
        counts["heap_cells"]+=1
        if not ns or not nl: continue
        if ns*nl>cap:
            counts["heap_cells_truncated"]+=1; continue
        rows=list(db.execute("SELECT kind,node,entry,pc,ctx FROM heap_cells WHERE site=? AND off=? AND width=?",(site,off,width)))
        stores=[r for r in rows if r[0]=="STORE"]; loads=[r for r in rows if r[0]=="LOAD"]
        edges=[(s[1],l[1],"HEAP_CELL_CROSS_CONTEXT_CANDIDATE",l[2],l[3],s[4]+"|"+l[4])
               for s in stores for l in loads if s[2]!=l[2] or s[4]!=l[4]]
        db.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)",edges)
        counts["heap_cross_edges"]+=len(edges)
    return counts
