"""Training-only course length tiers and alignment review candidates for P3."""
from __future__ import annotations
import argparse
import collections
import gzip
import hashlib
import itertools
import json
import re
import unicodedata
from pathlib import Path
from . import corpus_quality as q
from .complexity import quantiles
from .metamath_graph import write_jsonl

TIER = ("excluded","short","medium","long")
NEAR, VERIFIED, CLOSED = 4,8,16
CAP=12

def train_rows(splits,quality,meta):
    for name,info in sorted(meta["sources"].items()):
        if info["partition"]!="train":continue
        path=splits/name;side=quality/(name+".mask.gz")
        if q.digest(path)!=info["sha256"] or q.digest(side)!=info["mask_sha256"]:raise ValueError("source hash")
        masks=gzip.decompress(side.read_bytes())
        if len(masks)!=info["count"]:raise ValueError("mask length")
        n=0
        for n,row in enumerate(q.rows(path),1):yield name,n-1,row,masks[n-1]
        if n!=len(masks):raise ValueError("source count")

def bucket(value,thresholds):
    if value<=thresholds["p25"]:return 1
    if value<=thresholds["p75"]:return 2
    return 3

def tier_for(row,thresholds):
    t=thresholds[row["prover"]]
    tier=bucket(len(row["proof"]),t["chars"])
    steps=row.get("num_steps")
    if type(steps) is int and steps>=0 and t["steps"]:
        tier=max(tier,bucket(steps,t["steps"]))
    return tier

def alignment_keys(row,mask):
    # Strictly train-only; no P1-detected evaluation overlap or placeholders.
    if mask&(q.EVAL|q.PLACEHOLDER):return
    prover=row["prover"]; dataset=row["dataset"]
    if prover in ("lean3","lean4"):
        tokens=q.tokens(row)
        if len(tokens)>=8:
            yield "lean_token_identity",json.dumps(tokens,ensure_ascii=False,separators=(",",":"))
    if dataset in ("setmm","isetmm"):
        yield "metamath_label_and_statement",row.get("theorem_name","")+"\x1f"+" ".join(row["statement"].split())
    nl=row.get("statement_nl")
    if isinstance(nl,str):
        nl=unicodedata.normalize("NFC"," ".join(nl.split()))
        if len(nl)>=40 and len(nl.split())>=8:yield "natural_language_identity",nl
    # Weak cross-formal-system review cue: identical terminal identifier only.
    if q.included("clean",mask) and prover!="other":
        name=unicodedata.normalize("NFC",row.get("theorem_name") or "").rsplit(".",1)[-1]
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_'-]{7,100}",name):
            yield "terminal_identifier_identity",name

def valid_pair(method,a,b):
    if a[0]==b[0]:return False
    if method=="metamath_label_and_statement":return {a[2],b[2]}=={"setmm","isetmm"}
    if method=="lean_token_identity":return {a[1],b[1]}=={"lean3","lean4"}
    if method=="natural_language_identity":return a[1]!=b[1]
    return a[1]!=b[1] and {a[1],b[1]}!={"lean3","lean4"} and "other" not in (a[1],b[1])

def pairs_from(groups,skipped):
    for (method,key),items in sorted(groups.items()):
        if len(items)>CAP:continue
        for a,b in itertools.combinations(sorted(items),2):
            if valid_pair(method,a,b):
                yield {"method":method,"fingerprint":key,"id_a":a[0],"id_b":b[0],"prover_a":a[1],"prover_b":b[1],
                       "dataset_a":a[2],"dataset_b":b[2],"p1_clean_a":a[3],"p1_clean_b":b[3],"status":"unverified_alignment_candidate"}

def build(splits,quality,graph,extra,out):
    out.mkdir(parents=True,exist_ok=False)
    meta=json.loads((quality/"summary.json").read_text())
    g=json.loads((graph/"summary.json").read_text())
    if g["quality_sha256"]!=q.digest(quality/"summary.json"):raise ValueError("graph quality hash")
    closed=set()
    for name,info in g["datasets"].items():
        path=graph/(name+"-graph.jsonl.gz")
        if q.digest(path)!=info["graph_sha256"]:raise ValueError("graph checksum")
        closed.update(r["id"] for r in q.rows(path) if r["closed_train"])
    extra_report=json.loads((extra/"lean-core-extra-summary.json").read_text())
    extra_file=extra/"lean-core-extra.jsonl.gz"
    if q.digest(extra_file)!=extra_report["results_sha256"] or extra_report["previous_record_sha256"]!=meta["verification_sha256"]["lean-core.jsonl.gz"]:raise ValueError("verification binding")
    for name,sha in extra_report["split_sha256"].items():
        if meta["sources"][name]["sha256"]!=sha:raise ValueError("verification split hash")
    extra_ids={r["id"] for r in q.rows(extra_file) if r["status"]=="verified_core"}
    if len(extra_ids)!=extra_report["verified_extra"]:raise ValueError("extra verification count")
    hist=collections.defaultdict(lambda:{"chars":collections.Counter(),"steps":collections.Counter()})
    groups={}; skipped=collections.Counter()
    for _,_,row,mask in train_rows(splits,quality,meta):
        clean=q.included("clean",mask)
        if clean:
            h=hist[row["prover"]];h["chars"][len(row["proof"])]+=1
            steps=row.get("num_steps")
            if type(steps) is int and steps>=0:h["steps"][steps]+=1
        for method,value in alignment_keys(row,mask):
            key=(method,hashlib.sha256(value.encode()).hexdigest())
            items=groups.setdefault(key,[])
            if len(items)<=CAP:
                items.append((row["id"],row["prover"],row["dataset"],clean))
                if len(items)>CAP:skipped[method]+=1
    thresholds={p:{k:quantiles(v) for k,v in h.items()} for p,h in hist.items()}
    pair_counts=collections.Counter()
    def pair_rows():
        for pair in pairs_from(groups,skipped):
            pair_counts[pair["method"]]+=1
            yield pair
    pair_path=out/"alignment-candidates.jsonl.gz";write_jsonl(pair_path,pair_rows())
    del groups
    print("alignment candidates",dict(pair_counts),flush=True)
    counts=collections.Counter();by_prover=collections.defaultdict(collections.Counter)
    by_field=collections.defaultdict(collections.Counter);sources={};index=bytearray()
    for name,offset,row,mask in train_rows(splits,quality,meta):
        if name not in sources:
            sources[name]={"offset":len(index),"count":meta["sources"][name]["count"],"source_sha256":meta["sources"][name]["sha256"],"mask_sha256":meta["sources"][name]["mask_sha256"]}
        if len(index)!=sources[name]["offset"]+offset:raise ValueError("index offset")
        flag=0
        if q.included("clean",mask):
            tier=tier_for(row,thresholds);flag=tier
            if q.included("near_dedup",mask):flag|=NEAR
            if q.included("verified",mask|(q.VERIFIED if row["id"] in extra_ids else 0)):flag|=VERIFIED
            if row["id"] in closed:flag|=CLOSED
            for c in (counts,by_prover[row["prover"]],by_field[row.get("field") or "unlabeled"]):
                c["records"]+=1;c[TIER[tier]]+=1
                c["near_dedup"]+=bool(flag&NEAR);c["verified_p2"]+=bool(flag&VERIFIED);c["closed"]+=bool(flag&CLOSED)
        index.append(flag)
    if counts["records"]!=meta["counts"]["total"]["view:clean"]:raise ValueError("clean count mismatch")
    if counts["closed"]!=len(closed):raise ValueError("closed count mismatch")
    path=out/"course-index.bin.gz"
    with path.open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as f:f.write(index)
    report={"policy":"train_only_curriculum_v1","quality_sha256":q.digest(quality/"summary.json"),"graph_sha256":q.digest(graph/"summary.json"),
        "extra_verification_sha256":q.digest(extra/"lean-core-extra-summary.json"),"index_sha256":q.digest(path),"sources":sources,
        "index_bytes":len(index),"counts":dict(counts),"by_prover":{k:dict(v) for k,v in by_prover.items()},"by_field":{k:dict(v) for k,v in by_field.items()},
        "thresholds":thresholds,"alignment_sha256":q.digest(pair_path),"alignment_counts":dict(pair_counts),"oversized_alignment_groups":dict(skipped),"alignment_bucket_cap":CAP,
        "note":"Courses cover P1 clean train only. Tiers max of within-prover proof character and step-length percentile buckets (p25,p75); not mathematical difficulty. Verified_p2 is the intersection with clean; closed is the strict Metamath dependency view. Alignment candidates train-only, not semantic equivalents or approved pairs."}
    (out/"summary.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"counts":report["counts"],"alignment_counts":report["alignment_counts"]},indent=2),flush=True)

def export(splits,course,out,tier,prover,field,verified,near,closed):
    meta=json.loads((course/"summary.json").read_text());p=course/"course-index.bin.gz"
    if q.digest(p)!=meta["index_sha256"]:raise ValueError("index checksum")
    index=gzip.decompress(p.read_bytes())
    if len(index)!=meta["index_bytes"]:raise ValueError("index length")
    out.mkdir(parents=True,exist_ok=False)
    count=0
    with (out/"train.jsonl.gz").open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
        for name,info in sorted(meta["sources"].items()):
            path=splits/name
            if q.digest(path)!=info["source_sha256"]:raise ValueError("source hash")
            masks=index[info["offset"]:info["offset"]+info["count"]]
            n=0
            for n,row in enumerate(q.rows(path),1):
                mask=masks[n-1];t=mask&3
                if not t or (tier!="all" and TIER[t]!=tier) or (prover and row["prover"]!=prover) or (field and (row.get("field") or "unlabeled")!=field):continue
                if (verified and not mask&VERIFIED) or (near and not mask&NEAR) or (closed and not mask&CLOSED):continue
                row["course_tier"]=TIER[t]
                gz.write((json.dumps(row,ensure_ascii=False)+"\n").encode());count+=1
            if n!=len(masks):raise ValueError("source count")
    print("exported",count,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="cmd",required=True)
    b=sub.add_parser("build")
    for name in ("splits","quality","graph","extra","out"):b.add_argument("--"+name,type=Path,required=True)
    e=sub.add_parser("export")
    for name in ("splits","course","out"):e.add_argument("--"+name,type=Path,required=True)
    e.add_argument("--tier",choices=("all","short","medium","long"),default="all")
    e.add_argument("--prover");e.add_argument("--field");e.add_argument("--verified",action="store_true");e.add_argument("--near-dedup",action="store_true");e.add_argument("--closed",action="store_true")
    a=p.parse_args()
    if a.cmd=="build":build(a.splits,a.quality,a.graph,a.extra,a.out)
    else:export(a.splits,a.course,a.out,a.tier,a.prover,a.field,a.verified,a.near_dedup,a.closed)
