"""Materialize a P1 quality view as checked Parquet, optionally adding P2 verified IDs."""
from __future__ import annotations
import argparse
import gzip
import json
import subprocess
import tempfile
from pathlib import Path
from . import corpus_quality as q

def export(splits,quality,out,view,extra=None,node="node"):
    meta_path=quality/"summary.json"
    meta=json.loads(meta_path.read_text())
    name=view
    extra_ids=set(); extra_hash=None
    if extra:
        if view!="verified": raise ValueError("supplementary verification only applies to verified view")
        name="verified_p2"
        report=extra/"lean-core-extra-summary.json"; info=json.loads(report.read_text())
        records=extra/"lean-core-extra.jsonl.gz"
        if q.digest(records)!=info["results_sha256"]: raise ValueError("verification result checksum mismatch")
        if info["previous_record_sha256"]!=meta["verification_sha256"]["lean-core.jsonl.gz"]: raise ValueError("prior verification mismatch")
        for file,sha in info["split_sha256"].items():
            if meta["sources"][file]["sha256"]!=sha: raise ValueError("verification split mismatch")
        extra_ids={r["id"] for r in q.rows(records) if r["status"]=="verified_core"}
        if len(extra_ids)!=info["verified_extra"]: raise ValueError("verification IDs not unique")
        extra_hash=q.digest(report)
    exporter=Path(__file__).resolve().parents[1]/"scripts/export_parquet.mjs"
    if out.exists(): raise FileExistsError(out)
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        count=base_count=added=0
        with (tmp/(name+".jsonl.gz")).open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as f:
            for file,info in sorted(meta["sources"].items()):
                if info["partition"]!="train": continue
                p=splits/file; mask_path=quality/(file+".mask.gz")
                if q.digest(p)!=info["sha256"] or q.digest(mask_path)!=info["mask_sha256"]: raise ValueError(f"source checksum mismatch {file}")
                masks=gzip.decompress(mask_path.read_bytes())
                if len(masks)!=info["count"]: raise ValueError("mask length mismatch")
                n=0
                for n,row in enumerate(q.rows(p),1):
                    mask=masks[n-1]
                    original=q.included(view,mask)
                    base_count+=original
                    if row["id"] in extra_ids: mask|=q.VERIFIED
                    if q.included(view,mask):
                        f.write((json.dumps(row,ensure_ascii=False)+"\n").encode())
                        count+=1; added+=not original
                if n!=len(masks): raise ValueError("input length mismatch")
        if base_count!=meta["counts"]["total"]["view:"+view]: raise ValueError("P1 selection count mismatch")
        subprocess.run([node,str(exporter),str(tmp),str(out)],check=True)
    info_file=out/"dataset_info.json"
    info=json.loads(info_file.read_text())
    if info["total_num_rows"]!=count or info["splits"][name]["num_examples"]!=count: raise ValueError("Parquet count mismatch")
    info.update(corpus_kind="training_quality_view",training_partitions="P0 train only",
                usage_note="Filtered training view; no benchmark, validation, test or quarantine rows. Load only splits file_names, not combined alongside shards.",
                description=f"New-Mode-Math training quality view: {name}",quality_view=name,quality_sha256=q.digest(meta_path),
                additional_verification_summary_sha256=extra_hash,base_view_records=base_count,additional_verified_records=added)
    for p in info["splits"][name]["parts"]:
        p["file_sha256"]=q.digest(out/p["file_name"])
    info_file.write_text(json.dumps(info,indent=2,sort_keys=True)+"\n")
    print(name,count,added,flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits",type=Path,required=True)
    p.add_argument("--quality",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--view",choices=q.VIEWS,required=True)
    p.add_argument("--extra-verification",type=Path)
    p.add_argument("--node",default="node")
    a=p.parse_args();export(a.splits,a.quality,a.out,a.view,a.extra_verification,a.node)
if __name__=="__main__":main()
