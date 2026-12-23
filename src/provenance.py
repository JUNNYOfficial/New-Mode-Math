"""P2: index source groups and license evidence without rewriting record licenses."""
from __future__ import annotations
import argparse
import collections
import gzip
import json
import re
from pathlib import Path
from . import corpus_quality as q

def source_group(row):
    src=row.get("source") or {}
    name=row["dataset"]
    path=src.get("file") or ""
    if name=="afp":
        m=re.search(r"(?:^|/)thys/([^/]+)/",path)
        return (name,m.group(1) if m else "unresolved-entry","2026-12-12")
    if name=="lean-github":
        return (name, src.get("repo") or "unresolved-repo",src.get("commit") or "unresolved-revision")
    if name=="coq-facts-props-proofs":
        return (name,src.get("symbolic_name") or "unresolved-project","unrecorded-source-revision")
    if name=="leandojo":
        if path.startswith("src/"): group="mathlib-src"
        elif path.startswith("_target/deps/lean/"): group="lean-dependency"
        else: group="other-or-unresolved"
        return (name,group,"unrecorded-source-revision")
    return (name,src.get("repo") or src.get("source_url") or name,src.get("commit") or "unrecorded-source-revision")

def build(splits,evidence_path,out):
    evidence=json.loads(evidence_path.read_text())
    observed={}
    for v in evidence["lean_github"]:
        key=("lean-github",v["repo"],v["commit"])
        if key in observed: raise ValueError(f"duplicate evidence {key}")
        observed[key]=v
    afp={v["entry"]:v for v in evidence["afp_entry_pages"]}
    groups={}
    hashes={}
    for part,p in q.paths(splits):
        hashes[p.name]=q.digest(p)
        for row in q.rows(p):
            key=source_group(row)
            g=groups.setdefault(key,{"labels":collections.Counter(),"partitions":collections.Counter(),"files":set(),"total":0})
            g["total"]+=1;g["labels"][row.get("license") or "unknown"]+=1;g["partitions"][q.PARTS[part]]+=1
            path=(row.get("source") or {}).get("file")
            if path:g["files"].add(path)
    result=[]; counts=collections.Counter()
    for (dataset,group,revision),v in sorted(groups.items()):
        e=observed.get((dataset,group,revision))
        if dataset=="lean-github":
            status=e["status"] if e else "not_checked"
        elif dataset=="afp":
            e=afp.get(group)
            status="current_entry_page_observed_not_release_bound" if e else "entry_metadata_needed"
        elif dataset=="coq-facts-props-proofs":
            status="conflicting_row_labels" if len(v["labels"])>1 else "consistent_dataset_row_label_not_source_verified"
        elif dataset=="lean-workbook":
            status="upstream_dataset_card_observed_archive_hash_unmatched"
            e=evidence["lean_workbook"]
        elif dataset=="leandojo":
            status="dependency_path_classified_source_revision_unresolved"
        else:
            status="existing_corpus_label_only"
        counts[status]+=v["total"]
        record={"dataset":dataset,"group":group,"revision":revision,"records":v["total"],"files":len(v["files"]),"license_labels":dict(v["labels"]),"splits":dict(v["partitions"]),"evidence_status":status}
        if e:
            if dataset=="lean-github" and e["count"]!=v["total"]: raise ValueError(f"evidence count mismatch: {group}")
            record["evidence"]=e
        result.append(record)
    summary={"policy":"source_group_provenance_v1","total_records":sum(counts.values()),"source_groups":len(result),"evidence_status_records":dict(counts),"evidence_sha256":q.digest(evidence_path),"split_sha256":hashes,
             "note":"Evidence is scoped: repository root licenses do not establish every file's licensing; current entry pages not release-bound; no retrieval does not mean no license. No source licenses or prior quality masks were changed."}
    out.parent.mkdir(parents=True,exist_ok=True)
    group_path=out.parent/"groups.jsonl.gz"
    with group_path.open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as f:
        for group in result:
            f.write((json.dumps(group,ensure_ascii=False,sort_keys=True)+"\n").encode())
    summary["groups_file"]=group_path.name
    summary["groups_sha256"]=q.digest(group_path)
    out.write_text(json.dumps(summary,indent=2,ensure_ascii=False,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k not in ("groups","split_sha256")},indent=2,ensure_ascii=False))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits",type=Path,required=True)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();build(a.splits,a.evidence,a.out)

if __name__=="__main__":main()
