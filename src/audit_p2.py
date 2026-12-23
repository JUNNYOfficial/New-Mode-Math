"""Check P2 provenance, supplemental verification and published Parquet artifacts."""
from __future__ import annotations
import argparse
import collections
import json
from pathlib import Path
from . import corpus_quality as q

def require(ok,message):
    if not ok:raise ValueError(message)

def audit(splits,quality,provenance,evidence,verification,prior,parquet):
    prov=json.loads((provenance/"summary.json").read_text())
    require(q.digest(evidence)==prov["evidence_sha256"],"evidence hash")
    groups=provenance/prov["groups_file"]
    require(q.digest(groups)==prov["groups_sha256"],"groups hash")
    count=collections.Counter(); seen=set()
    for row in q.rows(groups):
        key=tuple(row[k] for k in ("dataset","group","revision"))
        require(key not in seen,"duplicate source group");seen.add(key)
        require(sum(row["license_labels"].values())==row["records"],"license counts")
        require(sum(row["splits"].values())==row["records"],"split counts")
        count[row["evidence_status"]]+=row["records"]
    require(len(seen)==prov["source_groups"] and dict(count)==prov["evidence_status_records"] and sum(count.values())==prov["total_records"],"provenance totals")
    report_path=verification/"lean-core-extra-summary.json"
    report=json.loads(report_path.read_text());records=verification/"lean-core-extra.jsonl.gz"
    require(q.digest(records)==report["results_sha256"],"verification hash")
    require(q.digest(prior)==report["previous_record_sha256"],"previous verification hash")
    old={r["id"] for r in q.rows(prior)}
    extra={};statuses=collections.Counter()
    for row in q.rows(records):
        id_=row["id"];require(id_ not in old and id_ not in extra,"duplicate verification attempt")
        require(row["status"] in ("verified_core","core_check_failed"),"unknown status")
        extra[id_]=row;statuses[row["status"]]+=1
    require(len(extra)==report["candidates"] and statuses["verified_core"]==report["verified_extra"],"verification totals")
    qual=json.loads((quality/"summary.json").read_text())
    total=added=0; encountered=set()
    for part,path in q.paths(splits):
        sha=q.digest(path)
        require(sha==prov["split_sha256"][path.name],"provenance split hash")
        if part!=5:require(sha==report["split_sha256"][path.name],"verification split hash")
        masks=None
        if part==0:
            mask_path=quality/(path.name+".mask.gz")
            require(q.digest(mask_path)==qual["sources"][path.name]["mask_sha256"],"quality mask hash")
            import gzip
            masks=gzip.decompress(mask_path.read_bytes())
        for i,row in enumerate(q.rows(path)):
            total+=1
            record=extra.get(row["id"])
            if record is None:continue
            require(part!=5 and row["dataset"]==record["dataset"],"unexpected verification ID")
            encountered.add(row["id"])
            if part==0 and record["status"]=="verified_core":
                mask=masks[i]
                added+=q.included("verified",mask|q.VERIFIED) and not q.included("verified",mask)
    require(total==prov["total_records"] and len(encountered)==len(extra),"corpus coverage")
    if parquet:
        m=json.loads((parquet/"dataset_info.json").read_text())
        require(m["additional_verification_summary_sha256"]==q.digest(report_path),"Parquet verification report hash")
        require(m["quality_sha256"]==q.digest(quality/"summary.json"),"Parquet quality hash")
        require(m["additional_verified_records"]==added,"Parquet added records")
        view=m["splits"]["verified_p2"]
        require(view["num_examples"]==qual["counts"]["total"]["view:verified"]+added==m["total_num_rows"],"Parquet count")
        require(sum(p["num_examples"] for p in view["parts"])==m["total_num_rows"],"Parquet parts count")
        for p in view["parts"]:require(q.digest(parquet/p["file_name"])==p["file_sha256"],"Parquet shard hash")
    print(f"Audited {total} rows, {len(seen)} source groups, {len(extra)} supplemental checks, {added} added verified training rows")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","quality","provenance","evidence","verification","prior"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--parquet",type=Path)
    a=p.parse_args();audit(a.splits,a.quality,a.provenance,a.evidence,a.verification,a.prior,a.parquet)
