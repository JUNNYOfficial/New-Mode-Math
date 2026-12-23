"""Independent coverage, source binding, graph order and P4 publish validation."""
from __future__ import annotations
import argparse
import collections
import hashlib
import json
from pathlib import Path
from . import corpus_quality as q
from .dependency_split import PARTS,missing_context
from .verify_metamath import git_blob_sha

def require(ok,msg):
    if not ok:raise ValueError(msg)

def canonical(row):
    return hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def audit(splits,graph,p4,sources=None):
    gm=json.loads((graph/"summary.json").read_text());m=json.loads((p4/"summary.json").read_text())
    require(m["graph_summary_sha256"]==q.digest(graph/"summary.json"),"graph summary binding")
    require(m["split_sha256"]==gm["split_sha256"],"P0 split manifest")
    for name,sha in m["audit_files"].items():require(q.digest(p4/name)==sha,"audit file hash")
    assignment={};by_node={};groups={};comps={};counts=collections.Counter()
    for a in q.rows(p4/"assignments.jsonl.gz"):
        id_=a["id"];key=(a["dataset"],a["node"])
        require(id_ not in assignment and key not in by_node,"duplicate assignment")
        require(a["partition"] in PARTS and a["old_partition"] in ("train","valid","test"),"partition")
        require(groups.setdefault(a["group"],a["partition"])==a["partition"] and comps.setdefault(a["component"],a["partition"])==a["partition"],"group/component crosses partition")
        by_node[key]=a;assignment[id_]=a;counts[a["partition"]]+=1
    require(len(assignment)==m["archive_records"],"assignment coverage")
    require([counts[p] for p in PARTS]==m["component_statistics"]["actual_records"],"nominal counts")
    ctx=collections.defaultdict(dict)
    for a in q.rows(p4/"source-context.jsonl.gz"):
        key=(a["dataset"],a["node"])
        require(key not in by_node and a["role"]=="source_context_only" and a["partition"] in PARTS,"context assignment")
        require(groups.setdefault(a["group"],a["partition"])==a["partition"] and comps.setdefault(a["component"],a["partition"])==a["partition"],"context crosses group")
        by_node[key]=a;ctx[a["dataset"]][a["node"]]=a
    require(sum(map(len,ctx.values()))==m["source_context_records"],"context count")
    require(len(groups)==m["groups"] and len(comps)==m["component_statistics"]["components"],"group/component count")
    token_groups={};node_check={};edges=0;total_nodes=0
    for dataset,v in gm["datasets"].items():
        np=graph/(dataset+"-nodes.jsonl.gz");gp=graph/(dataset+"-graph.jsonl.gz")
        require(q.digest(np)==v["nodes_sha256"] and q.digest(gp)==v["graph_sha256"],"graph hash")
        nodes=list(q.rows(np));labels={r["label"]:r["node"] for r in nodes}
        rs={r["node"]:r for r in q.rows(gp)}
        missing={r["node"] for r in nodes if r["kind"]=="$p"}-rs.keys()
        require(missing==ctx[dataset].keys(),"source context coverage")
        if sources:
            require(git_blob_sha(sources[dataset])==v["source_blob_sha"],"source blob")
            native=missing_context(sources[dataset],nodes,labels,missing)
            for i,r in native.items():
                require(all(ctx[dataset][i][k]==val for k,val in r.items()),"source context proof evidence")
        for i,n in enumerate(nodes):
            if n["kind"]!="$p":continue
            a=by_node[dataset,i];total_nodes+=1
            tokens=tuple(q.tokens({"prover":"metamath","statement":n["statement"]}))
            require(token_groups.setdefault(tokens,a["group"])==a["group"],"token group mismatch")
            if i in rs:
                r=rs[i]
                require(a["id"]==r["id"] and a["old_partition"]==r["partition"] and a["proof_sha256"]==r["proof_sha256"],"P3 binding")
                refs=[j for j,_ in r["assertions"] if nodes[j]["kind"]=="$p"]
                node_check[a["id"]]=n["statement"]
            else:refs=ctx[dataset][i]["dependencies"]
            for j in refs:
                require(j<i and nodes[j]["kind"]=="$p" and PARTS.index(by_node[dataset,j]["partition"])<=PARTS.index(a["partition"]),"dependency into later split")
                edges+=1
    require(total_nodes==len(by_node) and len(token_groups)==len(groups),"source theorem groups")
    # Check near-hit evidence against exact normalized token shingles.
    near={}
    for hit in q.rows(p4/"near-holdout.jsonl.gz"):
        a,b=assignment[hit["id"]],assignment[hit["matched_id"]]
        require(a["partition"]=="train" and b["partition"] in ("validation","test") and hit["method"]=="near","near hit partition")
        x=q.tokens({"prover":"metamath","statement":node_check[a["id"]]})
        y=q.tokens({"prover":"metamath","statement":node_check[b["id"]]})
        xs=set(zip(x,x[1:],x[2:]));ys=set(zip(y,y[1:],y[2:]))
        score=len(xs&ys)/len(xs|ys)
        require(score>=m["threshold"] and abs(score-hit["jaccard"])<1e-5,"near hit Jaccard")
        require(a["id"] not in near,"duplicate hit")
        near[a["id"]]=b["id"]
    require(len(near)==m["near_holdout_context_only"],"near hit count")
    originals={};non_mm=0;all_count=0
    for _,p in q.paths(splits):
        require(q.digest(p)==m["split_sha256"][p.name],"P0 file hash")
        for row in q.rows(p):
            all_count+=1
            if row["dataset"] not in gm["datasets"]:
                non_mm+=1;require(row["id"] not in assignment,"non-Metamath assignment");continue
            a=assignment[row["id"]]
            require(row["id"] not in originals and row["license"]=="CC0-1.0" and row["prover"]=="metamath","source coverage/license")
            require(row["statement"].split()==node_check[row["id"]].split() and hashlib.sha256(row["proof"].encode()).hexdigest()==a["proof_sha256"],"proof/statement binding")
            require(a["published"]==(row["id"] not in near),"publication flag")
            expected={k:row.get(k) for k in ("id","dataset","prover","theorem_name","statement","proof","license","source","field","num_steps")}
            expected.update(p4_partition=a["partition"],verification="native_metamath")
            originals[row["id"]]=canonical(expected)
    require(len(originals)==len(assignment),"original coverage")
    published=collections.Counter();seen=set();by_dataset=collections.defaultdict(collections.Counter)
    for part,files in m["files"].items():
        for f in files:
            path=p4/f["file"];require(q.digest(path)==f["sha256"],"published shard hash")
            for r in q.rows(path):
                id_=r["id"];a=assignment[id_]
                require(id_ not in seen and a["partition"]==part and a["published"] and canonical(r)==originals[id_],"published content/partition")
                seen.add(id_);published[part]+=1;by_dataset[r["dataset"]][part]+=1
    require(set(assignment)-seen==set(near),"published ID coverage")
    require(dict(published)==m["published_counts"] and {k:dict(v) for k,v in by_dataset.items()}==m["dataset_counts"],"published totals")
    result={"audit":"p4_dependency_and_publication_v1","source_rows_checked":all_count,"non_metamath_rows_unchanged":non_mm,"metamath_rows":len(assignment),"source_context":m["source_context_records"],
            "dependency_edges_checked":edges,"train_or_validation_to_later_partition_edges":0,"cross_partition_exact_token_groups":0,
            "excluded_near_matches":len(near),"published_counts":dict(published),"source_context_checked_against_raw":bool(sources),"all_ids_accounted":True}
    print(json.dumps(result,indent=2),flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","graph","p4"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--setmm",type=Path);p.add_argument("--isetmm",type=Path);p.add_argument("--report",type=Path)
    a=p.parse_args()
    if bool(a.setmm)!=bool(a.isetmm):p.error("both source databases required")
    result=audit(a.splits,a.graph,a.p4,{"setmm":a.setmm,"isetmm":a.isetmm} if a.setmm else None)
    if a.report:a.report.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
