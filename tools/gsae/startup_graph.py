"""V0.12 bounded per-case native CFG audit; no claim of feasible runtime paths."""
import json,re,argparse
from pathlib import Path
from collections import deque

def audit(body,table):
    rows={int(r[0],16):r for r in body['instructions']}
    results=[]
    for c in table['cases']:
        state=c['state']; start=int(c['target'],16)
        # Verified prologue: X19=this, X25=this+0x68.
        q=deque([(start,True,True,None,False,None)])
        seen=set(); writes=set(); unknown=set(); calls=set(); returns=set(); deps=set(); stops=set()
        while q:
            pc,a19,a25,w8,wrote,cmp8=q.popleft()
            key=(pc,a19,a25,w8,wrote,cmp8)
            if key in seen: continue
            if len(seen)>=50000: stops.add('budget'); break
            seen.add(key)
            r=rows.get(pc)
            if not r: stops.add('missing_instruction:'+hex(pc)); continue
            _,raw,m,d=r; args=d.split(' ',1)[1].strip() if ' ' in d else ''
            if m=='str' and args in ('w8,[x25]','w8,[x19, #0x68]'):
                valid=a25 if '[x25]' in args else a19
                if valid and w8 is not None:
                    writes.add((pc,w8)); wrote=True
                else: unknown.add((pc,valid,w8))
            if m in ('bl','blr'):
                calls.add((pc,args)); w8=None
                if m=='bl' and args=='0x00d87d80': deps.add(pc)
            elif m=='ret':
                returns.add('after_write' if wrote else 'no_write'); continue
            elif m in ('br','eret','brk','hlt'):
                stops.add(m+':'+hex(pc)); continue
            else:
                nonwrite=m.startswith(('st','b.','cb','tb')) or m in ('cmp','cmn','tst','ccmp','ccmn','b','nop','clrex','dmb','dsb','isb')
                if not nonwrite:
                    first=args.split(',')[0]
                    if first in ('x19','w19'): a19=False
                    if first in ('x25','w25'): a25=False
                    if m.startswith('ldp'):
                        second=args.split(',')[1] if ',' in args else ''
                        if second in ('x19','w19'): a19=False
                        if second in ('x25','w25'): a25=False
                    if first in ('w8','x8'):
                        v=re.fullmatch(r'w8,#(0x[0-9a-f]+|\d+)',args) if m=='mov' else re.fullmatch(r'w8,wzr,#(0x[0-9a-f]+|\d+)',args) if m=='orr' else None
                        w8=int(v[1],0) if v else None
                if re.search(r'\[x19[^\]]*\]!|\[x19\],',args): a19=False
                if re.search(r'\[x25[^\]]*\]!|\[x25\],',args): a25=False
            if m=="cmp":
                v=re.fullmatch(r"w8,#(0x[0-9a-f]+|\d+)",args); cmp8=int(v[1],0) if v else None
            elif m not in ("b.eq","b.ne"): cmp8=None
            nxt=[]
            if m=='b' or m.startswith('b.') or m in ('cbz','cbnz','tbz','tbnz'):
                target=re.search(r'0x[0-9a-f]+$',args)
                if target: nxt.append(int(target[0],16))
                else: stops.add('unparsed_branch:'+hex(pc))
                if m!='b': nxt.append(pc+4)
            else: nxt=[pc+4]
            for n in nxt:
                v=w8
                if cmp8 is not None and m in ("b.eq","b.ne") and len(nxt)==2:
                    eq=(n==nxt[0])==(m=="b.eq")
                    if w8 is not None and (w8==cmp8)!=eq: continue
                    if eq: v=cmp8
                q.append((n,a19,a25,v,wrote,cmp8 if m=="cmp" else None))
        results.append({'state':state,'entry':c['target'],
            'writes':[{'pc':f'{p:08x}','value':v} for p,v in sorted(writes)],
            'unresolved_stores':[{'pc':f'{p:08x}','base_valid':b,'value':v} for p,b,v in sorted(unknown,key=str)],
            'dispatch_calls':[f'{p:08x}' for p in sorted(deps)],'returns':sorted(returns),
            'stops':sorted(stops),'calls':[{'pc':f'{p:08x}','target':t} for p,t in sorted(calls)],'visited':len(seen)})
    return results

def main():
    p=argparse.ArgumentParser();p.add_argument('--audit',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    body=json.loads((a.audit/'fde_00d86c60.json').read_text()); table=json.loads((a.audit/'upper_state_jump_table.json').read_text())
    r=audit(body,table); a.out.write_text(json.dumps(r,indent=2)+'\n')
    for x in r: print("STATE_GRAPH",x['state'],sorted({w['value'] for w in x['writes']}),x['dispatch_calls'],x['returns'],x['stops'],x['unresolved_stores'])
if __name__=='__main__':main()
