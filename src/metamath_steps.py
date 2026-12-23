"""Materialize intermediate expressions and premise indices from verified proofs.

Checks substitutions and essential hypotheses, but does not recheck disjoint
variable constraints; those are covered by the original native verification.
"""
from __future__ import annotations
import argparse
import collections
import gzip
import hashlib
import json
from pathlib import Path
from . import corpus_quality as q


def substitute(tokens,substitution):
    return tuple(t for tok in tokens for t in substitution.get(tok,(tok,)))


def replay(proof,nodes,labels,expected):
    stack=[]
    for i,label in enumerate(proof.split()):
        ref=labels[label]; node=nodes[ref]
        if node["kind"] in ("$f","$e"):
            expression=node["tokens"];args=[]
        else:
            hyps=node["mandatory"]; arity=len(hyps)
            if len(stack)<arity:raise ValueError("stack underflow")
            args=stack[-arity:] if arity else []
            if arity:del stack[-arity:]
            sub={}
            for h,(_,expression) in zip(hyps,args):
                hyp=nodes[h]
                if hyp["kind"]=="$f":
                    typ,var=hyp["tokens"]
                    if not expression or expression[0]!=typ:raise ValueError(f"type mismatch at {label}")
                    if var in sub and sub[var]!=expression[1:]:raise ValueError("inconsistent substitution")
                    sub[var]=expression[1:]
            for h,(_,expression) in zip(hyps,args):
                hyp=nodes[h]
                if hyp["kind"]=="$e" and substitute(hyp["tokens"],sub)!=expression:
                    raise ValueError(f"essential hypothesis mismatch at {label}")
            expression=substitute(node["tokens"],sub)
        stack.append((i,expression))
        yield {"step":i,"label":label,"kind":node["kind"],"premise_steps":[j for j,_ in args],"expression":" ".join(expression)}
    if len(stack)!=1 or stack[0][1]!=tuple(expected.split()):
        raise ValueError("final expression differs from theorem statement")


def export(splits,graph,out,selection,max_steps,max_theorems):
    report=json.loads((graph/"summary.json").read_text())
    if max_steps<=0 or max_theorems<=0:raise ValueError("limits must be positive")
    maps={}
    for name,v in report["datasets"].items():
        node_path=graph/(name+"-nodes.jsonl.gz");graph_path=graph/(name+"-graph.jsonl.gz")
        if q.digest(node_path)!=v["nodes_sha256"] or q.digest(graph_path)!=v["graph_sha256"]:raise ValueError("graph hash")
        nodes=list(q.rows(node_path));labels={r["label"]:i for i,r in enumerate(nodes)}
        for i,node in enumerate(nodes):
            if node["node"]!=i:raise ValueError("node order")
            node["tokens"]=tuple(node["statement"].split())
        selected={r["id"]:r for r in q.rows(graph_path) if r[selection] and r["steps"]<=max_steps}
        maps[name]=(nodes,labels,selected)
    out.mkdir(parents=True,exist_ok=False);counts=collections.Counter();count=steps=0
    with (out/"proof-steps.jsonl.gz").open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
        for part,p in q.paths(splits):
            if part!=0:continue
            if q.digest(p)!=report["split_sha256"][p.name]:raise ValueError("split hash")
            for row in q.rows(p):
                if row["dataset"] not in maps:continue
                nodes,labels,selected=maps[row["dataset"]]
                r=selected.get(row["id"])
                if not r or count>=max_theorems:continue
                if hashlib.sha256(row["proof"].encode()).hexdigest()!=r["proof_sha256"]:raise ValueError("proof hash")
                trace=list(replay(row["proof"],nodes,labels,row["statement"]))
                if len(trace)!=r["steps"]:raise ValueError("step count")
                record={k:row.get(k) for k in ("id","dataset","prover","theorem_name","statement","proof","license","source","field")}
                record.update(partition="train",verification="native_metamath",step_semantics="substitution_and_stack_replay",proof_steps=trace)
                gz.write((json.dumps(record,ensure_ascii=False,separators=(",",":"))+"\n").encode())
                counts[row["dataset"]]+=1;count+=1;steps+=len(trace)
    result={"selection":selection,"max_steps":max_steps,"max_theorems":max_theorems,"records":count,"steps":steps,"dataset_counts":dict(counts),
            "graph_summary_sha256":q.digest(graph/"summary.json"),"data_sha256":q.digest(out/"proof-steps.jsonl.gz"),
            "note":"No generated natural-language chain of thought. Intermediate expressions are deterministic actual Metamath substitutions; disjoint-variable checks rely on native proof verification."}
    (out/"summary.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(result,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","graph","out"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--selection",choices=("closed_train","p1_verified_train"),default="closed_train")
    p.add_argument("--max-steps",type=int,default=256)
    p.add_argument("--max-theorems",type=int,default=1000)
    a=p.parse_args();export(a.splits,a.graph,a.out,a.selection,a.max_steps,a.max_theorems)
