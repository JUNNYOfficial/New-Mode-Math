"""Publish only the explicitly versioned release. Verify all files at one commit."""
import os, json, hashlib
from pathlib import Path
from huggingface_hub import HfApi, CommitOperationAdd, hf_hub_download
import pyarrow.parquet as pq

repo="AperLumen/theorem-proving-corpus"
branch="lean-audit-52008058647"
root=Path("release")
token=os.environ["HF_TOKEN"]
if not token:
    raise SystemExit("HF_TOKEN unavailable")
api=HfApi(token=token)
params=dict(repo_id=repo,repo_type="dataset")
def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def head(ref):
    return api.repo_info(**params,revision=ref).sha
def download(path,ref):
    return Path(hf_hub_download(**params,filename=path,revision=ref,token=token,force_download=True))
main=head("main")
paths={p.relative_to(root).as_posix():p for p in root.rglob("*") if p.is_file()}
manifest=json.loads((root/branch/"manifest.json").read_text())
if set(paths)!={"README.md",branch+"/manifest.json"}|{branch+"/"+k for k in manifest["files"]}:
    raise ValueError("unexpected release files")
api.create_branch(**params,branch=branch,revision=main,exist_ok=True)
prev=head(branch)
existing=set(api.list_repo_files(**params,revision=prev))
ops=[]
for name,path in sorted(paths.items()):
    if name in existing:
        old=checksum(download(name,prev))
        if old==checksum(path):
            continue
        if name!="README.md" or prev!=main:
            raise ValueError("conflicting existing file "+name)
    ops.append(CommitOperationAdd(path_in_repo=name,path_or_fileobj=path))
rev=api.create_commit(**params,revision=branch,parent_commit=prev,operations=ops,
       commit_message="Publish Lean questions, PutnamBench evaluation and partial native alignment evidence").oid if ops else prev
print("HF commit pending readback",rev,flush=True)
rows={}
for name,path in sorted(paths.items()):
    p=download(name,rev)
    if checksum(p)!=checksum(path):
        raise ValueError("remote checksum mismatch "+name)
    if name.endswith(".parquet"):
        rows[path.stem]=pq.ParquetFile(p).metadata.num_rows
if rows!=manifest["rows"] or head(branch)!=rev:
    raise ValueError("remote revision or row mismatch")
print("HF_VERIFIED",json.dumps(dict(repo=repo,branch=branch,commit=rev,rows=rows,verified_files=len(paths),main_unchanged=head("main")==main)),flush=True)
