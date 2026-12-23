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

def prepare(p4, dest):
    summary=json.loads((p4/"summary.json").read_text())
    audit=json.loads((p4/"audit.json").read_text())
    if (summary["version"]!="p4.0.0" or summary["published_counts"]!=audit["published_counts"]
        or audit["train_or_validation_to_later_partition_edges"] or audit["cross_partition_exact_token_groups"]
        or not audit["all_ids_accounted"] or not audit["source_context_checked_against_raw"]):
        raise ValueError("P4 release audit is missing or unsuccessful")
    files={}
    for part,entries in summary["files"].items():
        files[part]=[]
        for e in entries:
            name=e["file"]
            if Path(name).name!=name or not name.startswith(part+"-") or not name.endswith(".jsonl.gz"):
                raise ValueError("unsafe release file")
            if q.digest(p4/name)!=e["sha256"]:raise ValueError("release shard hash mismatch")
            shutil.copyfile(p4/name,dest/name)
            files[part].append(str(dest/name))
    for name in ("README.md","summary.json","audit.json"):
        shutil.copyfile(p4/name,dest/name)
    return summary,files

def load_check(files,expected):
    from datasets import load_dataset
    ds=load_dataset("json",data_files=files)
    counts={k:len(v) for k,v in ds.items()}
    if counts!=expected:raise ValueError(f"datasets load counts mismatch: {counts}")
    for part,split in ds.items():
        if set(split.unique("license"))!={"CC0-1.0"} or set(split.unique("p4_partition"))!={part}:
            raise ValueError("unexpected license/partition")
        if set(split.unique("verification"))!={"native_metamath"}:raise ValueError("unexpected verification status")
    return counts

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
        if missing:
            commit=api.upload_folder(repo_id=REPO,repo_type="dataset",folder_path=dest,path_in_repo=FOLDER,
                revision=BRANCH,parent_commit=previous,allow_patterns=[Path(p).name for p in missing],
                commit_message="Publish dependency-ordered CC0 Metamath P4.0.0")
            revision=commit.oid
        else:revision=previous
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
        print("HF_P4_RELEASE_VERIFIED "+json.dumps(result,sort_keys=True),flush=True)
        job_summary=os.environ.get("GITHUB_STEP_SUMMARY")
        if job_summary:
            with open(job_summary,"a") as f:
                f.write("## Verified Hugging Face P4 release\n\n"+json.dumps(result,indent=2)+"\n")
        return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--p4",type=Path,default=Path("data/p4"))
    a=p.parse_args();publish(a.p4)
