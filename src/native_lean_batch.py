"""Plan, run, resume and merge bounded native Mathlib4 trace shards.

All generated rows remain audit-only. Each module is committed atomically by the
native extractor. A successful empty trace is distinct from an execution error.
No archived corpus or Hugging Face files are modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from . import native_lean_trace as native
from .schema import validate_record

PIN = native.PIN
TOOLCHAIN = "leanprover/lean4:v4.37.0"
REPO = "https://github.com/leanprover-community/mathlib4"
POLICY = "mathlib4_native_batch_v1"
COUNT_KEYS = ("theorems", "native_events", "projected_tactics", "observed_constant_occurrences")


def canonical(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(canonical(obj))
        temp = Path(tmp.name)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def git(project, *args):
    return subprocess.check_output(["git", *args], cwd=project)


def git_blob(data: bytes):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def entry(file, blob):
    if not re.fullmatch(r"Mathlib/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.lean", file):
        raise ValueError(f"invalid canonical Mathlib module path: {file}")
    if not re.fullmatch(r"[0-9a-f]{40}", blob):
        raise ValueError("invalid Git blob SHA")
    return {"file": file, "module":file[:-5].replace("/", "."), "git_blob_sha":blob}


def validate_manifest(m):
    if (m.get("policy"),m.get("repo"),m.get("commit"),m.get("toolchain")) != (POLICY,REPO,PIN,TOOLCHAIN):
        raise ValueError("manifest does not identify the pinned Mathlib4 project")
    size = m.get("shard_size")
    if type(size) is not int or not 1 <= size <= 64:
        raise ValueError("shard_size must be in [1, 64]")
    modules = m.get("modules")
    if not isinstance(modules, list) or not modules:
        raise ValueError("empty module plan")
    for e in modules:
        if entry(e["file"],e["git_blob_sha"]) != e:
            raise ValueError("module entry is not canonical")
    files = [e["file"] for e in modules]
    if files != sorted(set(files)):
        raise ValueError("module paths must be sorted and unique")
    return m


def load(path):
    return validate_manifest(json.loads(path.read_bytes()))


def planned_shards(m):
    return math.ceil(len(m["modules"])/m["shard_size"])


def shard(m, index):
    if type(index) is not int or not 0 <= index < planned_shards(m):
        raise ValueError("shard index out of range")
    return m["modules"][index*m["shard_size"]:(index+1)*m["shard_size"]]


def plan(project, prefix, shard_size, limit=None):
    if git(project,"rev-parse","HEAD").decode().strip() != PIN:
        raise ValueError("planning requires the exact pinned checkout")
    if not (prefix == "Mathlib" or re.fullmatch(r"Mathlib/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+", prefix)):
        raise ValueError("prefix must identify a Mathlib source directory")
    entries=[]
    for line in git(project,"ls-tree","-r","-z","HEAD","--",prefix).split(b"\0"):
        if not line:
            continue
        meta,path=line.decode().split("\t",1)
        _,kind,blob=meta.split()
        if kind=="blob" and path.endswith(".lean"):
            entries.append(entry(path,blob))
    entries.sort(key=lambda e:e["file"])
    if limit is not None:
        if limit < 1:
            raise ValueError("limit must be positive")
        entries=entries[:limit]
    return validate_manifest({"policy":POLICY,"repo":REPO,"commit":PIN,"toolchain":TOOLCHAIN,
                              "shard_size":shard_size,"modules":entries})


def identity(project):
    if git(project,"rev-parse","HEAD").decode().strip()!=PIN:
        raise ValueError("checkout commit mismatch")
    toolchain=(project/"lean-toolchain").read_bytes()
    manifest=(project/"lake-manifest.json").read_bytes()
    for name, data in (("lean-toolchain",toolchain),("lake-manifest.json",manifest)):
        if data != git(project,"show",f"HEAD:{name}"):
            raise ValueError(f"modified pinned {name}")
    if toolchain.decode().strip()!=TOOLCHAIN:
        raise ValueError("toolchain mismatch")
    version=subprocess.check_output(["lake","env","lean","--version"],cwd=project,text=True).strip()
    if "version 4.37.0" not in version:
        raise ValueError("Lean version mismatch")
    return {"lean_version":version,"lake_manifest_sha256":native.sha(manifest),
            "extractor_sha256":native.sha(native.EXTRACTOR.read_bytes()),
            "projection_sha256":native.sha(Path(native.__file__).read_bytes()),
            "schema_sha256":native.sha((native.ROOT/"schema/theorem.schema.json").read_bytes()),
            "schema_validator_sha256":native.sha((native.ROOT/"src/schema.py").read_bytes()),
            "identity_code_sha256":native.sha((native.ROOT/"src/stages.py").read_bytes()),
            "runner_sha256":native.sha(Path(__file__).read_bytes())}


def source_digest(project, e):
    path=project/e["file"]
    if not path.resolve().is_relative_to(project) or path.is_symlink():
        raise ValueError("module is outside checkout or a symlink")
    content=path.read_bytes()
    if git_blob(content)!=e["git_blob_sha"] or content != git(project,"show",f"HEAD:{e['file']}"):
        raise ValueError("modified source or incorrect manifest blob")
    return native.sha(content)


def module_dir(e):
    return e["module"]


def json_rows(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def validate_module(folder, e, environment, expected_source=None):
    # Verify artifact bytes, source bindings, schema and exact counts before
    # treating an existing module as resumable work.
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("invalid module output directory")
    r=json.loads((folder/"receipt.json").read_bytes())
    wanted={"repo":REPO,"commit":PIN,"file":e["file"],"module":e["module"],
            "lean_toolchain":TOOLCHAIN,"status":"native_file_elaboration_succeeded",
            **{k:environment[k] for k in ("lean_version","lake_manifest_sha256","extractor_sha256")}}
    if any(r.get(k)!=v for k,v in wanted.items()):
        raise ValueError("module receipt provenance mismatch")
    if expected_source is not None and r.get("file_sha256")!=expected_source:
        raise ValueError("module source hash mismatch")
    if not re.fullmatch(r"[0-9a-f]{64}",r.get("file_sha256","")):
        raise ValueError("invalid module source hash")
    for name,key in (("events.jsonl","events_sha256"),("records.jsonl","records_sha256")):
        if native.sha((folder/name).read_bytes())!=r.get(key):
            raise ValueError(f"corrupt {name}")
    events=json_rows(folder/"events.jsonl");rows=json_rows(folder/"records.jsonl")
    grouped={}
    for event in events:
        grouped.setdefault(event["full_name"],[]).append(event)
    seen=set()
    theorem_names=set()
    for row in rows:
        src=row.get("source") or {}
        if (validate_record(row) or row["id"] in seen or
            row.get("dataset")!="mathlib4-native-trace" or row.get("proof") is not None or
            row.get("license")!="unknown" or src.get("trace_pilot") is not True or
            any(src.get(k)!=r[k] for k in ("repo","commit","file","module","file_sha256",
                    "lean_toolchain","lean_version","lake_manifest_sha256","extractor_sha256"))):
            raise ValueError("invalid or duplicate native module record")
        seen.add(row["id"])
        name=row["theorem_name"]
        if name in theorem_names or name not in grouped:
            raise ValueError("record theorem does not match native events")
        theorem_names.add(name)
        if [{k:v for k,v in step.items() if k!="tactic"} for step in row["proof_steps"]]!=grouped[name]:
            raise ValueError("raw trace steps diverge from native events")
    if theorem_names!=set(grouped):
        raise ValueError("native theorem event group omitted")
    counts={"theorems":len(rows),"native_events":len(events),
            "projected_tactics":sum(len(row["tactics"]) for row in rows),
            "observed_constant_occurrences":sum(len(row["premises"] or []) for row in rows)}
    if any(r.get(k)!=v for k,v in counts.items()):
        raise ValueError("module receipt counts mismatch")
    notices=r.get("license_notices")
    if not isinstance(notices,list) or not notices or len(notices)!=len(set(notices)):
        raise ValueError("invalid license notices")
    notice_hashes={}
    for name in notices:
        if name not in ("LICENSE","LICENSE.md","COPYING"):
            raise ValueError("unexpected license notice")
        notice_hashes[name]=native.sha((folder/name).read_bytes())
    return {"file":e["file"],"module":e["module"],"git_blob_sha":e["git_blob_sha"],
            "file_sha256":r["file_sha256"],"status":"complete" if counts["projected_tactics"] else "no_projected_tactics",
            "receipt_sha256":native.sha((folder/"receipt.json").read_bytes()),
            "records_sha256":r["records_sha256"],"events_sha256":r["events_sha256"],
            "license_notice_sha256":notice_hashes,**counts},rows


def totals(items):
    return {k:sum(e.get(k,0) for e in items) for k in COUNT_KEYS}


def run_shard(project, manifest, index, out, timeout=180, retry_failed=False):
    project,out=project.resolve(),out.resolve()
    if out.is_relative_to(project) or not 1<=timeout<=3600:
        raise ValueError("use an output outside checkout and a bounded timeout")
    m=load(manifest);entries=shard(m,index);env=identity(project)
    digest=native.sha(canonical(m))
    binding={"policy":POLICY,"manifest_sha256":digest,"shard_index":index,
             "shard_count":planned_shards(m),"environment":env}
    out.mkdir(parents=True,exist_ok=True)
    with (out/".lock").open("a") as lock:
        # Prevent simultaneous jobs writing the same checkpoint (Linux/macOS).
        import fcntl
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        root=out/"binding.json"
        if root.exists():
            if json.loads(root.read_bytes())!=binding or load(out/"manifest.json")!=m:
                raise ValueError("checkpoint belongs to a different plan/shard/environment")
        else:
            existing={p.name for p in out.iterdir()}- {".lock"}
            if existing and not (existing=={"manifest.json"} and load(out/"manifest.json")==m):
                raise ValueError("unbound nonempty checkpoint")
            write(out/"manifest.json",m);write(root,binding)
        modules=out/"modules";failures=out/"failures"
        modules.mkdir(exist_ok=True);failures.mkdir(exist_ok=True)
        summary=[];executed=resumed=skipped_failed=0
        for e in entries:
            folder=modules/module_dir(e)
            failed=failures/(module_dir(e)+".json")
            try:
                source=source_digest(project,e)
                if folder.exists():
                    item,_=validate_module(folder,e,env,source)
                    for name, digest_ in item["license_notice_sha256"].items():
                        if digest_!=native.sha(git(project,"show",f"HEAD:{name}")):
                            raise ValueError("license notice differs from pinned checkout")
                    resumed+=1
                elif failed.exists() and not retry_failed:
                    item={"file":e["file"],"module":e["module"],"status":"failed",
                          "failure_sha256":native.sha(failed.read_bytes())}
                    skipped_failed+=1
                else:
                    executed+=1
                    native.run(project,e["file"],e["module"],PIN,folder,allow_empty=True,timeout=timeout)
                    item,_=validate_module(folder,e,env,source)
                summary.append(item)
            except Exception as exc:
                # Preserve existing completed output (including corrupted
                # evidence) and never silently replace it. Retry only modules
                # whose atomic output directory does not exist.
                prior=json.loads(failed.read_bytes()) if failed.exists() else {"attempts":[]}
                prior["attempts"].append({"error_type":type(exc).__name__,"error":str(exc)[:4000]})
                write(failed,prior)
                summary.append({"file":e["file"],"module":e["module"],"status":"failed",
                                "failure_sha256":native.sha(failed.read_bytes())})
        report={**binding,"complete":all(x["status"]!="failed" for x in summary),
                "modules":summary,**totals(summary)}
        write(out/"summary.json",report)
        result={"complete":report["complete"],"executed":executed,"resumed":resumed,
                "skipped_failed":skipped_failed,**totals(summary)}
        print(json.dumps(result,sort_keys=True))
        return result


def merge(manifest, checkpoints, out):
    m=load(manifest);digest=native.sha(canonical(m));out=out.resolve()
    if out.exists():
        raise FileExistsError(out)
    reports={}
    for root in checkpoints:
        root=root.resolve()
        if not (root/"summary.json").is_file():
            raise ValueError("checkpoint summary missing")
        r=json.loads((root/"summary.json").read_bytes())
        j=r["shard_index"]
        if j in reports or load(root/"manifest.json")!=m or r["manifest_sha256"]!=digest:
            raise ValueError("duplicate shard or manifest mismatch")
        if not r["complete"] or r["policy"]!=POLICY or r["shard_count"]!=planned_shards(m):
            raise ValueError("incomplete or invalid shard")
        binding=json.loads((root/"binding.json").read_bytes())
        if binding!={k:r[k] for k in ("policy","manifest_sha256","shard_index","shard_count","environment")}:
            raise ValueError("checkpoint binding mismatch")
        reports[j]=(root,r)
    if set(reports)!=set(range(planned_shards(m))):
        raise ValueError("missing or unexpected shard")
    env=reports[0][1]["environment"];summary=[];ids=set();notices=None
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        root=Path(tmp);dest=root/"records.jsonl"
        with dest.open("w",encoding="utf-8") as f:
            for j,(checkpoint,r) in sorted(reports.items()):
                if r["environment"]!=env:
                    raise ValueError("shards disagree on extraction environment")
                entries=shard(m,j)
                if len(r["modules"])!=len(entries):
                    raise ValueError("shard module count mismatch")
                checked=[]
                for e, claimed in zip(entries,r["modules"]):
                    item, rows=validate_module(checkpoint/"modules"/module_dir(e),e,env)
                    if item!=claimed:
                        raise ValueError("shard summary differs from checked module")
                    if notices is None:
                        notices=item["license_notice_sha256"]
                        for name in notices:
                            (root/name).write_bytes((checkpoint/"modules"/module_dir(e)/name).read_bytes())
                    elif item["license_notice_sha256"]!=notices:
                        raise ValueError("license notices disagree between modules")
                    checked.append(item);summary.append(item)
                    for row in rows:
                        if row["id"] in ids:
                            raise ValueError("record ID collision across modules")
                        ids.add(row["id"])
                        f.write(json.dumps(row,ensure_ascii=False,sort_keys=True)+"\n")
                if any(r[k]!=v for k,v in totals(checked).items()):
                    raise ValueError("shard totals mismatch")
        result={"policy":POLICY,"manifest_sha256":digest,"environment":env,"complete":True,
                "scope":"audit-only planned modules, not full library or original proof replay",
                "modules":summary,"module_count":len(summary),"shard_count":len(reports),
                "records_sha256":native.sha(dest.read_bytes()),"license_notice_sha256":notices,**totals(summary)}
        write(root/"manifest.json",m);write(root/"summary.json",result)
        root.rename(out)
    print(json.dumps({k:v for k,v in result.items() if k!="modules"},sort_keys=True))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    pl=sub.add_parser("plan")
    pl.add_argument("--project",type=Path,required=True)
    pl.add_argument("--prefix",default="Mathlib");pl.add_argument("--shard-size",type=int,default=8)
    pl.add_argument("--limit",type=int);pl.add_argument("--out",type=Path,required=True)
    for name in ("files","run","merge"):
        a=sub.add_parser(name);a.add_argument("--manifest",type=Path,required=True)
        if name in ("files","run"):
            a.add_argument("--shard",type=int,required=True)
        if name=="run":
            a.add_argument("--project",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
            a.add_argument("--timeout",type=int,default=180);a.add_argument("--retry-failed",action="store_true")
        elif name=="merge":
            a.add_argument("--checkpoint",type=Path,action="append",required=True)
            a.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.command=="plan":
        if a.out.exists(): raise FileExistsError(a.out)
        write(a.out,plan(a.project,a.prefix,a.shard_size,a.limit))
    elif a.command=="files":
        for e in shard(load(a.manifest),a.shard): print(e["file"])
    elif a.command=="run":
        result=run_shard(a.project,a.manifest,a.shard,a.out,a.timeout,a.retry_failed)
        if not result["complete"]: raise SystemExit(1)
    else:
        merge(a.manifest,a.checkpoint,a.out)


if __name__=="__main__":
    main()
