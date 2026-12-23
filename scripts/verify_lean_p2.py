"""Supplementary Lean core checks, using only bounded allowlisted proof forms."""
from __future__ import annotations
import argparse
import collections
import gzip
import json
import re
import subprocess
import tempfile
from pathlib import Path
from src import corpus_quality as q

DECL = re.compile(r"^(?:theorem|lemma)\s+[^\s({\[:]+\s*(.*)$")
IDENT = r"[A-Za-z_][A-Za-z0-9_'.]*"
ARG = rf"(?:{IDENT}|[0-9]+|[()\[\],_.*+≤≥≠=<>→←-])"
ARGS = r"(?:[ \t]+[A-Za-z0-9_'.()\[\],*+≤≥≠=<>→← -]+)?"
TACTIC = rf"(?:(?:rfl|trivial|assumption|decide|omega|constructor|left|right)|(?:intro|intros|exact|apply|refine|cases|subst|simp|simpa|rw|dsimp){ARGS})"
TACTICS = re.compile(TACTIC)

def safe_tactics(text):
    return all(TACTICS.fullmatch(x.strip()) for x in text.split(";"))
TERM = re.compile(rf"{IDENT}(?:\s+{ARG})*")
FORBIDDEN = re.compile(r"\b(?:import|set_option|run_tac|run_meta|native_decide|sorry|admit|sorryAx|unsafe|axiom|elab|macro|syntax|command|def|theorem|lemma|instance|namespace|mutual|section|end|IO|Lean|Meta|eval|do|intrinsic|by|where|let|have|show|fun|match)\b")
ALLOWED_AXIOMS = {"propext","Classical.choice","Quot.sound"}

def candidate(row):
    s=row["statement"].strip(); p=(row.get("proof") or "").strip()
    banned=('"',chr(96),"#",":=","--","/-","-/","\\","\n","\r")
    if "p2_chk_" in s or "p2_chk_" in p: return None
    if not p or len(p)>300 or any(x in p for x in banned): return None
    dataset=row["dataset"]
    if dataset=="lean-github":
        if not s.startswith("⊢"): return None
        s=": "+s[1:].strip()
    else:
        if dataset=="lean-workbook":
            if not s.endswith(":= by sorry"): return None
            s=s[:-len(":= by sorry")].rstrip()
        m=DECL.fullmatch(s)
        if not m: return None
        s=m.group(1)
    if len(s)>700 or ":" not in s or FORBIDDEN.search(s) or any(x in s for x in banned+(";",)): return None
    stack=[]; pairs={')':'(',']':'[','}':'{','⟩':'⟨'}
    for c in s:
        if c in '([{⟨': stack.append(c)
        if c in pairs and (not stack or stack.pop()!=pairs[c]): return None
    if stack: return None
    if p.startswith("by "):
        body=p[3:].strip()
        if FORBIDDEN.search(body) or not safe_tactics(body): return None
    elif dataset in ("lean-workbook","lean-github"):
        if FORBIDDEN.search(p) or not safe_tactics(p): return None
        p="by "+p
    elif FORBIDDEN.search(p) or not TERM.fullmatch(p): return None
    return s,p

def classify(name,messages,errors):
    if errors: return "core_check_failed",errors
    for msg in messages:
        if msg==f"'{name}' does not depend on any axioms":
            return "verified_core", [msg]
        m=re.fullmatch(rf"'{re.escape(name)}' depends on axioms: \[(.*?)\]",msg)
        if m and set(x.strip() for x in m.group(1).split(",")) <= ALLOWED_AXIOMS:
            return "verified_core",[msg]
    return "core_check_failed",messages or ["No acceptable declaration axiom report"]

def run(splits,prior,out,lean):
    old={r["id"] for r in q.rows(prior)}
    out.mkdir(parents=True,exist_ok=False)
    counts=collections.defaultdict(collections.Counter); candidates=[]
    for part,path in q.paths(splits):
        if part==5: continue
        for row in q.rows(path):
            if row["dataset"] not in ("mathlib4","lean-github","lean-workbook"): continue
            if row["id"] in old:
                counts[row["dataset"]]["previously_checked"]+=1;continue
            spec=candidate(row)
            if spec is None:
                counts[row["dataset"]]["outside_safe_subset"]+=1;continue
            candidates.append((row["dataset"],row["id"],*spec))
    print("candidates",len(candidates),flush=True)
    version=subprocess.check_output([lean,"--version"],text=True).strip()
    with tempfile.TemporaryDirectory() as temp, (out/"lean-core-extra.jsonl.gz").open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as f:
        path=Path(temp)/"Batch.lean"
        for start in range(0,len(candidates),64):
            batch=candidates[start:start+64]
            lines=["import Lean","set_option autoImplicit false","set_option maxHeartbeats 25000","set_option maxRecDepth 256"]
            for i,(_,_,s,p) in enumerate(batch):
                name=f"p2_chk_{start+i}"
                lines.extend([f"theorem {name} {s} := {p}",f"#print axioms {name}"])
            path.write_text("\n".join(lines)+"\n")
            diags=collections.defaultdict(list); infos=collections.defaultdict(list); global_errors=[]
            try:
                proc=subprocess.run([lean,"--json",str(path)],capture_output=True,text=True,timeout=90)
                for line in proc.stdout.splitlines():
                    try: m=json.loads(line)
                    except json.JSONDecodeError:
                        global_errors.append("Unparseable Lean diagnostic");continue
                    pos=m.get("pos",{}).get("line",0)
                    data=m.get("data","").strip();sev=m.get("severity")
                    if pos<5 or pos>len(lines):
                        if sev in ("warning","error"):global_errors.append(data)
                    else:
                        (infos if sev=="information" else diags)[(pos-5)//2].append(data)
                if proc.returncode and not diags and not global_errors: global_errors.append("Lean failed without attributable diagnostics")
            except subprocess.TimeoutExpired:
                global_errors.append("Batch timeout")
            for i,(dataset,id_,_,_) in enumerate(batch):
                status,details=classify(f"p2_chk_{start+i}",infos[i],diags[i]+global_errors)
                counts[dataset][status]+=1
                f.write((json.dumps({"id":id_,"dataset":dataset,"status":status,"diagnostics":"\n".join(details)[:500]},ensure_ascii=False)+"\n").encode())
            if start%512==0: print("checked",start+len(batch),flush=True)
    result={"scope":"supplementary Lean core; non-quarantine; prior attempted IDs excluded","version":version,"previous_record_sha256":q.digest(prior),"split_sha256":{p.name:q.digest(p) for i,p in q.paths(splits) if i!=5},"results_sha256":q.digest(out/"lean-core-extra.jsonl.gz"),"candidates":len(candidates),"datasets":{k:dict(v) for k,v in sorted(counts.items())},"verified_extra":sum(v["verified_core"] for v in counts.values())}
    (out/"lean-core-extra-summary.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(result,flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits",type=Path,required=True)
    p.add_argument("--prior",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--lean",default="lean")
    a=p.parse_args();run(a.splits,a.prior,a.out,a.lean)

if __name__=="__main__": main()
