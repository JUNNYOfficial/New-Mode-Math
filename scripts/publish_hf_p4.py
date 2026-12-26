"""Publish the checked CC0-only P4 release to the approved existing HF dataset.

No tokens in arguments, files or logs; reads HF_TOKEN only from environment.
No root-card or main-branch edits, no deleting files, no conflicting overwrite.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path
from src import corpus_quality as q

REPO="AperLumen/theorem-proving-corpus"
BRANCH="p4"
FOLDER="p4"

def convert_shard(source, target):
    # Python's line-by-line decoder avoids the Arrow JSON document capacity
    # limit without dropping, truncating or splitting long proof strings.
    import hashlib
    import pyarrow as pa
    import pyarrow.parquet as pq
    schema=pa.schema([
        ("id",pa.string()),("dataset",pa.string()),("prover",pa.string()),
        ("theorem_name",pa.string()),("statement",pa.string()),("proof",pa.string()),
        ("license",pa.string()),("source",pa.struct([("file",pa.string())])),
        ("field",pa.string()),("num_steps",pa.int64()),("p4_partition",pa.string()),
        ("verification",pa.string()),
    ])
    def update(h,row):
        h.update((json.dumps(row,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode())
    expected=hashlib.sha256(); count=0; batch=[]; bytes_=0
    with pq.ParquetWriter(target,schema,compression="zstd") as writer:
        for row in q.rows(source):
            if set(row)!=set(schema.names) or set(row["source"])!={"file"}:
                raise ValueError("unexpected P4 row schema")
            update(expected,row);count+=1;batch.append(row)
            bytes_+=len(row["statement"].encode())+len(row["proof"].encode())
            if len(batch)>=1024 or bytes_>=12_000_000:
                writer.write_table(pa.Table.from_pylist(batch,schema=schema));batch=[];bytes_=0
        if batch:writer.write_table(pa.Table.from_pylist(batch,schema=schema))
    actual=hashlib.sha256(); read=0
    parquet=pq.ParquetFile(target)
    for batch in parquet.iter_batches(batch_size=512):
        for row in batch.to_pylist():update(actual,row);read+=1
    if read!=count or actual.hexdigest()!=expected.hexdigest():
        raise ValueError("Parquet conversion changed source rows")
    return {"rows":count,"source_sha256":q.digest(source),"parquet_sha256":q.digest(target),"content_sha256":expected.hexdigest()}

def prepare(p4, dest):
    summary=json.loads((p4/"summary.json").read_text())
    audit=json.loads((p4/"audit.json").read_text())
    if (summary["version"]!="p4.0.0" or summary["published_counts"]!=audit["published_counts"]
        or audit["train_or_validation_to_later_partition_edges"] or audit["cross_partition_exact_token_groups"]
        or not audit["all_ids_accounted"] or not audit["source_context_checked_against_raw"]):
        raise ValueError("P4 release audit is missing or unsuccessful")
    files={}; manifest={}
    for part,entries in summary["files"].items():
        files[part]=[]
        for e in entries:
            name=e["file"]
            if Path(name).name!=name or not name.startswith(part+"-") or not name.endswith(".jsonl.gz"):
                raise ValueError("unsafe release file")
            if q.digest(p4/name)!=e["sha256"]:raise ValueError("release shard hash mismatch")
            target=dest/name.replace(".jsonl.gz",".parquet")
            info=convert_shard(p4/name,target)
            manifest[target.name]=dict(info,source=name,split=part)
            files[part].append(str(target))
    for part in files:
        if sum(v["rows"] for v in manifest.values() if v["split"]==part)!=summary["published_counts"][part]:
            raise ValueError("Parquet split count mismatch")
    for name in ("README.md","summary.json","audit.json"):
        shutil.copyfile(p4/name,dest/name)
    # README differs only in loading example: GitHub retains original JSONL,
    # remote P4 contains checked Parquet, not duplicated source JSONL.
    card=dest/"README.md"
    card.write_text(card.read_text().replace('load_dataset("json", data_files=', 'load_dataset("parquet", data_files=').replace("*.jsonl.gz","*.parquet"))
    (dest/"release-manifest.json").write_text(json.dumps({"version":"p4.0.0","format":"parquet","files":manifest},indent=2,sort_keys=True)+"\n")
    return summary,files

def load_check(files,expected):
    from datasets import load_dataset
    ds=load_dataset("parquet",data_files=files)
    counts={k:len(v) for k,v in ds.items()}
    if counts!=expected:raise ValueError(f"datasets load counts mismatch: {counts}")
    for part,split in ds.items():
        if set(split.unique("license"))!={"CC0-1.0"} or set(split.unique("p4_partition"))!={part}:
            raise ValueError("unexpected license/partition")
        if set(split.unique("verification"))!={"native_metamath"}:raise ValueError("unexpected verification status")
    return counts

def progress(stage, **details):
    target = os.environ.get("HF_PUBLISH_PROGRESS")
    if not target:
        return
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"stage": stage, **details}, indent=2) + "\n")
    temporary.replace(path)


def publish(p4):
    from huggingface_hub import HfApi,hf_hub_download
    token=os.environ.get("HF_TOKEN")
    if not token:raise RuntimeError("Set HF_TOKEN in GitHub Actions Secrets (never in chat)")
    api=HfApi(token=token)
    # Requires an existing repository; intentionally no create_repo call.
    main=api.repo_info(REPO,repo_type="dataset",revision="main").sha
    with tempfile.TemporaryDirectory() as tmp:
        dest=Path(tmp)/"release";dest.mkdir()
        summary,files=prepare(p4,dest)
        counts=load_check(files,summary["published_counts"])
        print("Pre-upload datasets load verified:",counts,flush=True)
        api.create_branch(REPO,branch=BRANCH,revision=main,repo_type="dataset",exist_ok=True)
        previous=api.repo_info(REPO,repo_type="dataset",revision=BRANCH).sha
        existing=set(api.list_repo_files(REPO,repo_type="dataset",revision=previous))
        paths=sorted(p for p in dest.iterdir() if p.is_file())
        expected={FOLDER+"/"+p.name:q.digest(p) for p in paths}
        # Existing versioned paths are immutable; reruns are safe and idempotent.
        missing=[]
        for path,sha in expected.items():
            if path in existing:
                local=hf_hub_download(REPO,path,repo_type="dataset",revision=previous,token=token)
                if q.digest(Path(local))!=sha:raise RuntimeError("Existing P4 file differs; refusing to overwrite "+path)
            else:missing.append(path)
        progress("prepared", repo=REPO, branch=BRANCH, previous_commit=previous, missing_files=len(missing))
        if missing:
            commit=api.upload_folder(repo_id=REPO,repo_type="dataset",folder_path=dest,path_in_repo=FOLDER,
                revision=BRANCH,parent_commit=previous,allow_patterns=[Path(p).name for p in missing],
                commit_message="Publish dependency-ordered CC0 Metamath P4.0.0")
            revision=commit.oid
        else:revision=previous
        progress("uploaded_verify_pending", repo=REPO, branch=BRANCH, commit=revision)
        remote_files=set(api.list_repo_files(REPO,repo_type="dataset",revision=revision))
        downloaded={}
        for path,sha in expected.items():
            if path not in remote_files:raise ValueError("missing remote release file")
            local=hf_hub_download(REPO,path,repo_type="dataset",revision=revision,token=token,force_download=True)
            if q.digest(Path(local))!=sha:raise ValueError("remote hash mismatch "+path)
            downloaded[path]=local
        remote_data={part:[downloaded[FOLDER+"/"+Path(p).name] for p in values] for part,values in files.items()}
        remote_counts=load_check(remote_data,summary["published_counts"])
        after=api.repo_info(REPO,repo_type="dataset",revision="main").sha
        result={"repo":REPO,"branch":BRANCH,"commit":revision,"dataset_counts":remote_counts,"verified_files":len(expected),
                "main_unchanged":after==main,"url":f"https://huggingface.co/datasets/{REPO}/tree/{BRANCH}/{FOLDER}"}
        progress("verified", repo=REPO, branch=BRANCH, commit=revision, verified_files=len(expected))
        print("HF_P4_RELEASE_VERIFIED "+json.dumps(result,sort_keys=True),flush=True)
        job_summary=os.environ.get("GITHUB_STEP_SUMMARY")
        if job_summary:
            with open(job_summary,"a") as f:
                f.write("## Verified Hugging Face P4 release\n\n"+json.dumps(result,indent=2)+"\n")
        return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--p4",type=Path,default=Path("data/p4"))
    a=p.parse_args();publish(a.p4)
