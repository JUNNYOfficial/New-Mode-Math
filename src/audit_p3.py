"""Recheck P3 graph structure, held-out ancestry, curriculum masks and step data."""
from __future__ import annotations
import argparse
import collections
import gzip
import hashlib
import json
from pathlib import Path
from . import corpus_quality as q
from . import curriculum as c
from .metamath_graph import HOLDOUT
from .metamath_steps import replay


def require(ok,msg):
    if not ok:raise ValueError(msg)


def audit(splits,quality,verification,graph,course,hf,extra):
    qm=json.loads((quality/"summary.json").read_text())
    gm=json.loads((graph/"summary.json").read_text())
    cm=json.loads((course/"summary.json").read_text())
    hm=json.loads((hf/"dataset_info.json").read_text())
    sm=json.loads((hf/"summary.json").read_text())
    require(q.digest(quality/"summary.json")==gm["quality_sha256"]==cm["quality_sha256"],"quality binding")
    require(q.digest(graph/"summary.json")==cm["graph_sha256"]==hm["graph_summary_sha256"]==sm["graph_summary_sha256"],"graph binding")
    require(q.digest(hf/"summary.json")==hm["steps_summary_sha256"],"steps summary binding")
    require(q.digest(extra/"lean-core-extra-summary.json")==cm["extra_verification_sha256"],"extra verification binding")
    extra_meta=json.loads((extra/"lean-core-extra-summary.json").read_text())
    extra_file=extra/"lean-core-extra.jsonl.gz"
    require(q.digest(extra_file)==extra_meta["results_sha256"],"extra verification hash")
    extra_ids={r["id"] for r in q.rows(extra_file) if r["status"]=="verified_core"}
    graphs={};closed=set();graph_count=collections.Counter()
    for dataset,v in gm["datasets"].items():
        np=graph/(dataset+"-nodes.jsonl.gz");gp=graph/(dataset+"-graph.jsonl.gz")
        require(q.digest(np)==v["nodes_sha256"] and q.digest(gp)==v["graph_sha256"],"graph file hashes")
        verify=json.loads((verification/dataset/"summary.json").read_text())
        require(verify["database_verified"] and verify["source_blob_sha"]==v["source_blob_sha"],"native source binding")
        vp=verification/dataset/"records.jsonl.gz"
        require(q.digest(vp)==v["verification_sha256"],"native verification hash")
        verified={r["id"] for r in q.rows(vp) if r["status"]=="verified"}
        nodes=list(q.rows(np));labels={}
        for i,n in enumerate(nodes):
            require(n["node"]==i and n["label"] not in labels,"node order")
            require(all(0<=h<i and nodes[h]["kind"] in ("$f","$e") for h in n["mandatory"]),"mandatory hypothesis references")
            labels[n["label"]]=i;n["tokens"]=tuple(n["statement"].split())
        require(len(nodes)==v["nodes"],"node count")
        rows={r["node"]:r for r in q.rows(gp)}
        require(len(rows)==len(verified) and {r["id"] for r in rows.values()}==verified,"native ID coverage")
        risk=set();incomplete=set();depth={};counts=collections.Counter()
        for i,n in enumerate(nodes):
            if n["kind"]=="$a":depth[i]=0
            if n["kind"]!="$p":continue
            if i not in rows:incomplete.add(i);continue
            r=rows[i];a=r["assertions"];h=r["hypotheses"];refs=[x for x,_ in a]
            require(all(0<=x<i and nodes[x]["kind"] in ("$a","$p") and count>0 for x,count in a),"assertion edges")
            require(all(0<=x<i and nodes[x]["kind"] in ("$f","$e") and count>0 for x,count in h),"hypothesis edges")
            require(len(set(refs))==len(refs) and len({x for x,_ in h})==len(h),"duplicate edges")
            require(sum(y for _,y in a+h)==r["steps"],"step totals")
            direct=any(x in rows and rows[x]["partition"] in HOLDOUT for x in refs)
            transitive=direct or any(x in risk for x in refs)
            missing=any(x in incomplete for x in refs)
            require((direct,transitive,missing)==(r["direct_heldout"],r["transitive_heldout"],r["incomplete_ancestry"]),"ancestry")
            if transitive:risk.add(i)
            if missing:incomplete.add(i)
            else:depth[i]=1+max((depth[x] for x in refs),default=0)
            require(depth.get(i)==r["dependency_depth"],"depth")
            require(r["closed_train"]==(r["p1_verified_train"] and not transitive and not missing),"closed flag")
            if r["closed_train"]:closed.add(r["id"])
            counts["records"]+=1;counts["proof_steps"]+=r["steps"];counts["assertion_edges"]+=len(a);counts["hypothesis_edges"]+=len(h)
        for k,val in counts.items():require(val==v["counts"][k],"graph count "+k)
        graph_count.update(counts);graphs[dataset]=(nodes,labels,{r["id"]:r for r in rows.values()})
    index_path=course/"course-index.bin.gz";align_path=course/"alignment-candidates.jsonl.gz"
    require(q.digest(index_path)==cm["index_sha256"] and q.digest(align_path)==cm["alignment_sha256"],"course checksums")
    index=gzip.decompress(index_path.read_bytes());require(len(index)==cm["index_bytes"],"index bytes")
    candidates=list(q.rows(align_path));needs={r["id_a"] for r in candidates}|{r["id_b"] for r in candidates}
    keys={};totals=collections.Counter();seen=set()
    for part,p in q.paths(splits):
        sha=q.digest(p);require(sha==gm["split_sha256"][p.name],"split binding")
        masks=gzip.decompress((quality/(p.name+".mask.gz")).read_bytes())
        require(q.digest(quality/(p.name+".mask.gz"))==qm["sources"][p.name]["mask_sha256"],"mask checksum")
        n=0
        for n,row in enumerate(q.rows(p),1):
            id_=row["id"];mask=masks[n-1]
            if row["dataset"] in graphs:
                nodes,labels,rs=graphs[row["dataset"]]
                r=rs[id_];require(r["partition"]==q.PARTS[part] and nodes[r["node"]]["label"]==row["theorem_name"],"graph source partition")
                require(nodes[r["node"]]["tokens"]==tuple(row["statement"].split()) and hashlib.sha256(row["proof"].encode()).hexdigest()==r["proof_sha256"],"graph proof binding")
                require(r["p1_verified_train"]==(part==0 and q.included("verified",mask)),"graph quality")
                seen.add(id_)
            if part:continue
            info=cm["sources"][p.name];flag=index[info["offset"]+n-1];tier=flag&3
            clean=q.included("clean",mask)
            require(bool(tier)==clean,"course selection")
            if clean:
                expected=c.tier_for(row,cm["thresholds"])
                if q.included("near_dedup",mask):expected|=c.NEAR
                if q.included("verified",mask|(q.VERIFIED if id_ in extra_ids else 0)):expected|=c.VERIFIED
                if id_ in closed:expected|=c.CLOSED
                require(flag==expected,"course flag")
                totals["records"]+=1;totals[c.TIER[tier]]+=1;totals["near_dedup"]+=bool(flag&c.NEAR);totals["verified_p2"]+=bool(flag&c.VERIFIED);totals["closed"]+=bool(flag&c.CLOSED)
            else:require(flag==0,"excluded course flags")
            if id_ in needs:
                keys[id_]=({(method,hashlib.sha256(value.encode()).hexdigest()) for method,value in c.alignment_keys(row,mask)},(id_,row["prover"],row["dataset"],clean))
        require(n==len(masks),"mask length")
    require(len(seen)==graph_count["records"] and dict(totals)==cm["counts"],"graph/course total coverage")
    alignment=collections.Counter()
    for r in candidates:
        a,b=keys[r["id_a"]],keys[r["id_b"]];key=(r["method"],r["fingerprint"])
        require(key in a[0] and key in b[0] and c.valid_pair(r["method"],a[1],b[1]),"alignment evidence")
        require((r["prover_a"],r["dataset_a"],r["p1_clean_a"])==a[1][1:] and (r["prover_b"],r["dataset_b"],r["p1_clean_b"])==b[1][1:],"alignment metadata")
        alignment[r["method"]]+=1
    require(dict(alignment)==cm["alignment_counts"],"alignment totals")
    proofs=hf/hm["configs"]["proofs"]["file"];trans=hf/hm["configs"]["steps"]["file"]
    require(q.digest(proofs)==hm["configs"]["proofs"]["sha256"]==sm["data_sha256"] and q.digest(trans)==hm["configs"]["steps"]["sha256"],"HF checksums")
    ids=set();steps=0;transition_iter=iter(q.rows(trans))
    for r in q.rows(proofs):
        require(r["id"] in closed and r["id"] not in ids and r["partition"]=="train","step selection")
        nodes,labels,rs=graphs[r["dataset"]]
        require(hashlib.sha256(r["proof"].encode()).hexdigest()==rs[r["id"]]["proof_sha256"],"step proof")
        trace=list(replay(r["proof"],nodes,labels,r["statement"]))
        require(trace==r["proof_steps"],"proof replay")
        for i,s in enumerate(trace):
            t=next(transition_iter)
            require(t["theorem_id"]==r["id"] and t["step"]==i and t["target_expression"]==s["expression"] and t["target_label"]==s["label"] and t["premise_expressions"]==[trace[j]["expression"] for j in s["premise_steps"]],"transition")
        ids.add(r["id"]);steps+=len(trace)
    require(next(transition_iter,None) is None and len(ids)==hm["configs"]["proofs"]["rows"]==sm["records"] and steps==hm["configs"]["steps"]["rows"]==sm["steps"],"HF totals")
    print("P3 audit passed",dict(graph_count),dict(totals),dict(alignment),len(ids),steps,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","quality","verification","graph","course","hf","extra"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();audit(a.splits,a.quality,a.verification,a.graph,a.course,a.hf,a.extra)
