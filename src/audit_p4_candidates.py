"""Validate lexical review evidence and separately-proven Metamath pair artifacts."""
from __future__ import annotations
import argparse
import collections
import json
from pathlib import Path
from . import corpus_quality as q
from .dependency_candidates import PROVERS,IDENT,STRIP,TACTICS,file_key,name_of

def require(ok,msg):
    if not ok:raise ValueError(msg)

def audit(splits,quality,p4,graph,candidates):
    m=json.loads((candidates/"summary.json").read_text());meta=json.loads((quality/"summary.json").read_text())
    require(m["p4_summary_sha256"]==q.digest(p4/"summary.json") and m["quality_sha256"]==q.digest(quality/"summary.json"),"manifest binding")
    for name,sha in m["files"].items():require(q.digest(candidates/name)==sha,"file hash")
    rows={}
    for r in q.rows(candidates/"same-file-candidates.jsonl.gz"):
        require(r["id"] not in rows and r["status"]=="unverified_same_file_identifier_mention","duplicate/status")
        rows[r["id"]]=r
    dest={x["id"] for r in rows.values() for x in r["references"]}
    targets={};names={};ambiguous=set()
    def eligible():
        for part,p in q.paths(splits):
            if part>=3:continue
            require(q.digest(p)==meta["sources"][p.name]["sha256"],"split hash")
            for row in q.rows(p):
                if row["prover"] not in PROVERS or not row.get("proof") or row["dataset"] in ("proofnet","naturalproofs") or q.HOLE.search(row["proof"]):continue
                key=file_key(row);name=name_of(row)
                if key and name:yield part,row,key,name
    for part,row,key,name in eligible():
        k=key+(name,)
        if k in names:ambiguous.add(k)
        else:names[k]=row["id"]
        if row["id"] in dest:targets[row["id"]]=(k,q.PARTS[part])
    require(len(ambiguous)==m["ambiguous_names"] and len(targets)==len(dest),"target/ambiguous coverage")
    counts=collections.Counter();edges=collections.Counter();seen=set()
    for part,row,key,name in eligible():
        r=rows.get(row["id"])
        if not r:continue
        require(r["prover"]==row["prover"] and r["dataset"]==row["dataset"] and r["partition"]==q.PARTS[part],"source metadata")
        mentions=set(IDENT.findall(STRIP.sub(" ",row["proof"])))-TACTICS
        referenced=set()
        for ref in r["references"]:
            k=key+(ref["label"],)
            require(ref["label"] in mentions and k not in ambiguous and names[k]==ref["id"] and targets[ref["id"]]==(k,ref["partition"]),"lexical evidence")
            require(ref["id"]!=row["id"] and ref["id"] not in referenced,"self/duplicate")
            referenced.add(ref["id"])
        counts[row["prover"]]+=1;edges[row["prover"]]+=len(referenced);seen.add(row["id"])
    require(len(seen)==len(rows) and dict(counts)==m["candidate_records"] and dict(edges)==m["candidate_edges"],"candidate counts")
    mm={}
    for dataset in ("setmm","isetmm"):
        nodes=list(q.rows(graph/(dataset+"-nodes.jsonl.gz")))
        mm[dataset]={r["id"]:(nodes[r["node"]]["label"],nodes[r["node"]]["statement"]) for r in q.rows(graph/(dataset+"-graph.jsonl.gz"))}
    assn={a["id"]:a for a in q.rows(p4/"assignments.jsonl.gz")}
    pair_counts=collections.Counter();seen_pairs=set()
    for row in q.rows(candidates/"native-metamath-pairs.jsonl.gz"):
        a,b=row["setmm_id"],row["isetmm_id"];x,y=assn[a],assn[b]
        require((a,b) not in seen_pairs and mm["setmm"][a]==mm["isetmm"][b] and mm["setmm"][a][0]==row["label"],"native pair statement")
        require(row["both_native_verified"] and row["partition"]==x["partition"]==y["partition"] and row["both_published"]==(x["published"] and y["published"]),"native pair partition")
        pair_counts[row["partition"]]+=1;seen_pairs.add((a,b))
    require(dict(pair_counts)==m["native_metamath_pair_counts"],"pair counts")
    result={"candidate_records":sum(counts.values()),"candidate_edges":sum(edges.values()),"native_pairs":sum(pair_counts.values()),"all_artifacts_validated":True,
            "note":"Lexical checks do not prove dependency or mathematical equivalence."}
    print(json.dumps(result,indent=2),flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","quality","p4","graph","candidates"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--report",type=Path)
    a=p.parse_args();r=audit(a.splits,a.quality,a.p4,a.graph,a.candidates)
    if a.report:a.report.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
