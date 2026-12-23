"""Conservative core-only compilation of simple Lean4 declarations."""
import argparse
import gzip,json,re,subprocess,tempfile,collections
from src.processed import collect, iter_lines
from pathlib import Path

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--processed',type=Path,default=Path('data/processed'))
parser.add_argument('--out',type=Path,default=Path('data/verification'))
parser.add_argument('--lean',default='lean')
args=parser.parse_args()
outdir=args.out
sources=collect(args.processed)
outdir.mkdir(exist_ok=True)
lean=args.lean
tactic=re.compile(r'(?:by\s+)?(?:rfl|trivial|decide|simp|omega|assumption|exact\s+[A-Za-z0-9_.]+)')
decl=re.compile(r'^(?:theorem|lemma)\s+[^\s({\[:]+\s*(.*)$')
disallowed=re.compile(r'\b(?:by|where|let|import|set_option|run_tac|run_meta|sorry|admit|unsafe|axiom|elab|macro|syntax|command|def|theorem|lemma|instance|namespace|mutual|section|end|IO|Lean|Meta|eval|do|intrinsic)\b')
def candidate(row):
    p=row.get('proof') or ''
    if not tactic.fullmatch(p.strip()):return None
    s=row['statement']
    if row['dataset']=='lean-workbook':
        if not s.endswith(':= by sorry'):return None
        s=s[:-len(':= by sorry')].rstrip()
        p=p if p.startswith('by ') else 'by '+p
    elif row['dataset']=='lean-github':
        if not s.startswith('⊢'):return None
        s=': '+s[1:].strip()
        p=p if p.startswith('by ') else 'by '+p
    else:
        p=p.strip()
        if p not in ('rfl',) and not p.startswith('by '):
            # Do not reinterpret term expressions as tactics.
            return None
    if row['dataset']!='lean-github':
        m=decl.fullmatch(s)
        if not m:return None
        s=m.group(1)
    if len(s)>700 or '\n' in s or not ':' in s or disallowed.search(s) or any(x in s for x in ('"', '`', '#', ';', ':=', '--', '/-', '-/', '\\')):
        return None
    # Reject unmatched delimiters before placing the type in a single command.
    stack=[]
    pairs={')':'(',']':'[','}':'{','⟩':'⟨'}
    for c in s:
        if c in '([{⟨':stack.append(c)
        if c in pairs and (not stack or stack.pop()!=pairs[c]):return None
    if stack:return None
    return s,p
rows=[]
counts=collections.defaultdict(collections.Counter)
for name in ('mathlib4','lean-github','lean-workbook'):
 for l in iter_lines(sources[name]):
        r=json.loads(l)
        if not r.get('proof'):counts[name]['no_proof']+=1;continue
        spec=candidate(r)
        if spec is None:counts[name]['context_or_complex_proof_unavailable']+=1;continue
        rows.append((name,r['id'],*spec))
print('Lean core candidates',len(rows),flush=True)
with gzip.open(outdir/'lean-core.jsonl.gz','wt') as results,tempfile.TemporaryDirectory(dir=outdir) as temp:
 for start in range(0,len(rows),100):
    batch=rows[start:start+100]
    f=Path(temp)/'Batch.lean'
    lines=['import Lean','set_option autoImplicit false','set_option maxHeartbeats 25000','set_option maxRecDepth 256']
    for i,(_,_,statement,proof) in enumerate(batch):
        lines.extend([f'theorem chk_{start+i} {statement} := {proof}',f'#print axioms chk_{start+i}'])
    f.write_text('\n'.join(lines)+'\n')
    try:
        proc=subprocess.run([str(lean),'--json',str(f)],capture_output=True,text=True,timeout=90)
        messages=[]
        for line in proc.stdout.splitlines():
            try:messages.append(json.loads(line))
            except json.JSONDecodeError:pass
        diagnostics=collections.defaultdict(list)
        info=collections.defaultdict(list)
        global_errors=[]
        for m in messages:
            line=m.get('pos',{}).get('line',0)
            if line<5:
                if m.get('severity') in ('warning','error'):global_errors.append(m.get('data',''))
                continue
            n=(line-5)//2
            (info if m.get('severity')=='information' else diagnostics)[n].append(m.get('data',''))
        for i,(name,id_,s,p) in enumerate(batch):
            details=diagnostics.get(i,[])+global_errors
            match=[m for m in info.get(i,[]) if f'chk_{start+i}' in m]
            if not details and match and all('sorryAx' not in m for m in match):
                status='verified_core'
                reasons=match
            else:
                status='core_check_failed'
                reasons=details or match or ['No declaration axiom report']
            counts[name][status]+=1
            print(json.dumps(dict(id=id_,dataset=name,status=status,diagnostics='\n'.join(reasons)[:500]),ensure_ascii=False),file=results)
    except subprocess.TimeoutExpired:
        for name,id_,_,_ in batch:
            counts[name]['timeout']+=1
            print(json.dumps(dict(id=id_,dataset=name,status='timeout')),file=results)
    if start%500==0:print('Lean processed',start+len(batch),flush=True)
summary={'version':subprocess.check_output([str(lean),'--version'],text=True).strip(),'sources':{k:dict(v) for k,v in counts.items()},'note':'Reconstruct only simple, context-independent declarations with exact source proof, under Lean core with autoImplicit=false. Core check errors may indicate omitted Mathlib context and are not invalid proofs in the source project.'}
(outdir/'lean-core-summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(summary,flush=True)
