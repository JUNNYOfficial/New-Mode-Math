"""Describe proof-length/step proxies within provers; not mathematical difficulty."""
from __future__ import annotations
import argparse
import collections
import json
from pathlib import Path
from . import corpus_quality as q

def quantiles(hist):
    if not hist: return None
    n=sum(hist.values()); targets=[max(1,(n*p+99)//100) for p in (25,50,75,90,99)]
    out=[]; total=0
    for value,count in sorted(hist.items()):
        total+=count
        while len(out)<len(targets) and total>=targets[len(out)]: out.append(value)
    return dict(zip(("p25","p50","p75","p90","p99"),out))

def build(splits,out):
    groups={}
    for part,path in q.paths(splits):
        for row in q.rows(path):
            key=row["prover"]
            g=groups.setdefault(key,{"records":0,"fields":collections.Counter(),"proof_chars":collections.Counter(),"steps":collections.Counter(),"formal_proofs":0,"missing_steps":0})
            g["records"]+=1;g["fields"][row.get("field") or "unlabeled"]+=1
            if row["dataset"] in ("proofnet","naturalproofs") or not row.get("proof"):continue
            g["formal_proofs"]+=1;g["proof_chars"][len(row["proof"])]+=1
            n=row.get("num_steps")
            if type(n) is int and n>=0:g["steps"][n]+=1
            else:g["missing_steps"]+=1
    for g in groups.values():
        for k in ("proof_chars","steps"):
            g[k]={"quantiles":quantiles(g[k]),"records":sum(g[k].values())}
        g["fields"]=dict(g["fields"])
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps({"policy":"proof_size_proxies_v1","note":"Within-prover descriptive quantiles, not calibrated difficulty. num_steps uses existing extraction heuristics (Metamath labels, other provers lines); field tags are existing heuristic labels; all partitions included.","provers":groups},indent=2,sort_keys=True)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();build(a.splits,a.out)
