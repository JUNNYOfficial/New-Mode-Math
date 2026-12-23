"""P3 Metamath graph from pinned native-verified proof sequences.

The graph archive includes held-out labels; do not use it unfiltered as a
training dataset. A graph edge points from a theorem to a referenced assertion.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import json
import re
from pathlib import Path

from . import corpus_quality as q
from .verify_metamath import git_blob_sha

TOKENS = re.compile(r"\$\([\s\S]*?\$\)|\S+")
HOLDOUT = set(q.PARTS[1:])


def parse_database(path):
    """Read label declarations in source order, retaining mandatory hypotheses."""
    text=path.read_text(encoding="utf-8")
    stream=(m[0] for m in TOKENS.finditer(text) if not m[0].startswith("$("))
    nodes=[]; labels={}; scopes=[{"vars":set(),"hyps":[]}]
    def until(marker):
        values=[]
        for x in stream:
            if x==marker:return values
            values.append(x)
        raise ValueError(f"unterminated {marker}")
    for token in stream:
        if token=="${": scopes.append({"vars":set(),"hyps":[]})
        elif token=="$}":
            if len(scopes)<=1:raise ValueError("unbalanced scope")
            scopes.pop()
        elif token=="$v":scopes[-1]["vars"].update(until("$."))
        elif token in ("$c","$d"):until("$.")
        elif token=="$[":raise ValueError("included files must be flattened before graph construction")
        elif token.startswith("$"):raise ValueError(f"unexpected command {token}")
        else:
            label=token; kind=next(stream)
            if kind not in ("$f","$e","$a","$p") or label in labels:raise ValueError(f"invalid label {label}")
            statement=until("$=" if kind=="$p" else "$.")
            if kind=="$p":
                # Consume proof without retaining the upstream compressed body.
                until("$.")
            index=len(nodes);labels[label]=index
            mandatory=[]
            if kind in ("$f","$e"):
                scopes[-1]["hyps"].append(index)
            else:
                active=[h for scope in scopes for h in scope["hyps"]]
                variables=set().union(*(scope["vars"] for scope in scopes))
                used=set(statement)&variables
                for h in active:
                    if nodes[h]["kind"]=="$e":used.update(set(nodes[h]["tokens"])&variables)
                mandatory=[h for h in active if nodes[h]["kind"]=="$e" or nodes[h]["tokens"][1] in used]
            nodes.append({"label":label,"kind":kind,"tokens":tuple(statement),"mandatory":mandatory})
    if len(scopes)!=1:raise ValueError("unclosed Metamath scope")
    return nodes,labels


def analyze_proof(proof,labels,nodes,index):
    """Check stack arities/source ordering; native verification is separate."""
    counts=collections.Counter(); height=peak=steps=0
    for token in proof.split():
        ref=labels.get(token)
        if ref is None or ref>=index:raise ValueError(f"missing/forward reference {token}")
        arity=len(nodes[ref]["mandatory"])
        if height<arity:raise ValueError(f"proof stack underflow for {token}")
        height=height-arity+1;peak=max(peak,height)
        counts[ref]+=1;steps+=1
    if height!=1:raise ValueError(f"invalid final stack height {height}")
    return counts,peak,steps


def write_jsonl(path,rows):
    with path.open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as f:
        for row in rows:
            f.write((json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n").encode())


def build(splits,quality,verification,sources,out):
    out.mkdir(parents=True,exist_ok=False)
    meta=json.loads((quality/"summary.json").read_text())
    data={}; hashes={}
    for name,source in sources.items():
        v=verification/name
        verify=json.loads((v/"summary.json").read_text())
        actual=git_blob_sha(source)
        if actual!=verify["source_blob_sha"] or not verify["database_verified"]:raise ValueError(f"unverified or mismatched source {name}")
        verified={r["id"] for r in q.rows(v/"records.jsonl.gz") if r["status"]=="verified"}
        if len(verified)!=verify["status_counts"]["verified"]:raise ValueError("verification count")
        nodes,labels=parse_database(source)
        data[name]={"nodes":nodes,"labels":labels,"verified":verified,"rows":{},"source_blob_sha":actual,"verification_sha256":q.digest(v/"records.jsonl.gz")}
        print("parsed",name,len(nodes),flush=True)
    for part,path in q.paths(splits):
        info=meta["sources"][path.name]
        hashes[path.name]=q.digest(path)
        if hashes[path.name]!=info["sha256"]:raise ValueError("split hash")
        side=quality/(path.name+".mask.gz")
        if q.digest(side)!=info["mask_sha256"]:raise ValueError("quality hash")
        masks=gzip.decompress(side.read_bytes())
        n=0
        for n,row in enumerate(q.rows(path),1):
            if row["dataset"] not in data:continue
            d=data[row["dataset"]];nodes=d["nodes"];labels=d["labels"]
            id_=row["id"]
            if id_ not in d["verified"]:raise ValueError(f"unverified record {id_}")
            index=labels[row["theorem_name"]]
            if index in d["rows"] or nodes[index]["kind"]!="$p" or nodes[index]["tokens"]!=tuple(row["statement"].split()):
                raise ValueError(f"statement or label mismatch {id_}")
            refs,peak,steps=analyze_proof(row["proof"],labels,nodes,index)
            assertion_refs=sorted((r,c) for r,c in refs.items() if nodes[r]["kind"] in ("$a","$p"))
            hypothesis_refs=sorted((r,c) for r,c in refs.items() if nodes[r]["kind"] in ("$f","$e"))
            d["rows"][index]={"node":index,"id":id_,"partition":q.PARTS[part],"steps":steps,"max_stack":peak,
                "assertions":assertion_refs,"hypotheses":hypothesis_refs,"proof_sha256":hashlib.sha256(row["proof"].encode()).hexdigest(),
                "p1_verified_train":part==0 and q.included("verified",masks[n-1])}
        if n!=len(masks):raise ValueError("mask length")
        print("scanned",path.name,n,flush=True)
    summary={}
    for name,d in data.items():
        nodes=d["nodes"]; rows=d["rows"]
        if {r["id"] for r in rows.values()}!=d["verified"]:raise ValueError("missing verified rows")
        counts=collections.Counter(); incomplete=set(); exposed=set(); depths={}
        for i,node in enumerate(nodes):
            if node["kind"]=="$a":depths[i]=0
            if node["kind"]!="$p":continue
            if i not in rows:
                incomplete.add(i);continue
            row=rows[i]; refs=[r for r,c in row["assertions"]]
            direct=any(r in rows and rows[r]["partition"] in HOLDOUT for r in refs)
            transitive=direct or any(r in exposed for r in refs)
            missing=any(r in incomplete for r in refs)
            if transitive:exposed.add(i)
            if missing:incomplete.add(i)
            depth=None if missing else 1+max((depths[r] for r in refs),default=0)
            if depth is not None:depths[i]=depth
            row.update(direct_heldout=direct,transitive_heldout=transitive,incomplete_ancestry=missing,dependency_depth=depth,
                       closed_train=row["p1_verified_train"] and not transitive and not missing)
            counts["records"]+=1;counts["proof_steps"]+=row["steps"]
            counts["assertion_edges"]+=len(refs);counts["hypothesis_edges"]+=len(row["hypotheses"])
            if row["partition"]=="train":
                counts["train"]+=1;counts["train_direct_heldout"]+=direct;counts["train_transitive_heldout"]+=transitive
                counts["train_incomplete_ancestry"]+=missing
                counts["p1_verified_train"]+=row["p1_verified_train"]
                counts["closed_train"]+=row["closed_train"]
            counts["max_stack"]=max(counts["max_stack"],row["max_stack"])
            counts["max_dependency_depth"]=max(counts["max_dependency_depth"],depth or 0)
        node_path=out/(name+"-nodes.jsonl.gz");graph_path=out/(name+"-graph.jsonl.gz")
        write_jsonl(node_path,({"node":i,"label":v["label"],"kind":v["kind"],"statement":" ".join(v["tokens"]),"mandatory":v["mandatory"]} for i,v in enumerate(nodes)))
        write_jsonl(graph_path,(rows[i] for i in sorted(rows)))
        summary[name]={"source_blob_sha":d["source_blob_sha"],"verification_sha256":d["verification_sha256"],"nodes":len(nodes),
            "node_kinds":dict(collections.Counter(x["kind"] for x in nodes)),"untracked_source_theorems":sum(x["kind"]=="$p" for x in nodes)-len(rows),
            "counts":dict(counts),"nodes_sha256":q.digest(node_path),"graph_sha256":q.digest(graph_path)}
    report={"policy":"native_verified_metamath_graph_v1","quality_sha256":q.digest(quality/"summary.json"),"split_sha256":hashes,"datasets":summary,
        "note":"Graph archive includes holdout; every numeric label ID is local to its database. Edges count unique labels per proof, not full semantic entailment. Source theorem absent from archive makes ancestry incomplete. closed_train is P1 verified train without detected direct/transitive reference to held-out recorded theorem or incomplete ancestry. Stack arity checked; native verification is original P2 evidence."}
    (out/"summary.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report["datasets"],indent=2),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","quality","verification","setmm","isetmm","out"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();build(a.splits,a.quality,a.verification,{"setmm":a.setmm,"isetmm":a.isetmm},a.out)

if __name__=="__main__":main()
