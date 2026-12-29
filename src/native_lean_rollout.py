"""Deterministic, incremental exact-source Lean audit; never upgrades verified rows.

A shard enumerates every candidate in its assigned source files. Each completed
module produces raw native witnesses, exact bindings, and a hash-bound receipt.
Merge independently checks row identity, counts, and artifacts against the pinned
archive. Missing/failed modules stay explicitly unaudited, never rejected proofs.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, Counter
import gzip
import json
from pathlib import Path
import subprocess
import re
import tempfile

from .native_lean_binding import bind
from .native_lean_batch import identity, git, git_blob, write
from .native_lean_trace import PIN, ROOT, sha
from .reclean_all import sha as file_sha

EXTRACTOR = ROOT / "scripts/lean_native/BoundaryWitnesses.lean"
ARCHIVE_SHA = "77ff4f32c7469ed3bf83a9f232cea12f5641f0e02d15598fbe0bf15f276f1ac3"
TOTAL = 192614
PREFIX = "data/raw/mathlib4/"
SHARD_SIZE = 16
POLICY = "mathlib4_exact_witness_rollout_v1"


def archive_rows(archive):
    if file_sha(archive) != ARCHIVE_SHA:
        raise ValueError("wrong rebuilt archive hash")
    groups = defaultdict(list)
    ids = set()
    with gzip.open(archive, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            path = r["source"]["file"]
            if not path.startswith(PREFIX) or not re.fullmatch(
                r"Mathlib/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.lean", path[len(PREFIX):]
            ):
                raise ValueError("noncanonical archive source: " + path)
            if r["id"] in ids:
                raise ValueError("duplicate candidate ID")
            ids.add(r["id"])
            groups[path[len(PREFIX):]].append(r)
    if len(ids) != TOTAL:
        raise ValueError("candidate total mismatch")
    return groups


def plan(groups, pilot):
    # Repeat the baseline modules first, then visit dense modules from each
    # domain in round-robin order. The entire ordering is deterministic.
    order = [m["file"] for m in pilot["modules"]]
    if len(set(order)) != len(order) or not set(order) <= groups.keys():
        raise ValueError("invalid pilot modules")
    domains = defaultdict(list)
    for file in groups.keys() - set(order):
        domains[file.split("/")[1]].append(file)
    for domain in domains:
        domains[domain].sort(key=lambda f: (-len(groups[f]), f))
    while domains:
        for d in sorted(domains):
            order.append(domains[d].pop(0))
            if not domains[d]:
                del domains[d]
    assert len(order) == len(groups)
    return [order[i:i+SHARD_SIZE] for i in range(0,len(order),SHARD_SIZE)]


def load_plan(archive):
    groups = archive_rows(archive)
    pilot = json.loads((ROOT/"configs/mathlib4-native-binding.json").read_text())
    shards = plan(groups,pilot)
    digest = sha(json.dumps(shards, separators=(",",":")).encode())
    return groups, shards, digest


def select(shards, start, count):
    if not 0 <= start < len(shards) or not 1 <= count <= 48:
        raise ValueError("invalid shard range (max 48 per run)")
    return list(range(start,min(start+count,len(shards))))


def rows_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row,sort_keys=True,ensure_ascii=False)+"\n")


def read_rows(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def module_name(file):
    return file[:-5].replace("/",".")


def expected_identity(digest):
    return {"policy": POLICY, "upstream_commit": PIN, "archive_sha256": ARCHIVE_SHA,
            "plan_sha256": digest, "extractor_sha256": file_sha(EXTRACTOR),
            "binding_sha256": file_sha(ROOT/"src/native_lean_binding.py"),
            "runner_sha256": file_sha(Path(__file__))}


def validate(folder, file, candidates, expected):
    r = json.loads((folder/"receipt.json").read_text())
    if any(r.get(k)!=v for k,v in expected.items()) or r.get("file")!=file:
        raise ValueError("receipt identity mismatch")
    by_id = {c["id"]: c for c in candidates}
    if r["candidate_rows"] != len(by_id):
        raise ValueError("receipt candidate total mismatch")
    if any(file_sha(folder/name)!=r["sha256"][name] for name in ("events.jsonl","bindings.jsonl")):
        raise ValueError("artifact hash mismatch")
    events = read_rows(folder/"events.jsonl")
    bindings = read_rows(folder/"bindings.jsonl")
    if r["status"] != "completed":
        raise ValueError("module did not complete")
    seen = set()
    for b in bindings:
        c = by_id[b["id"]]
        if (b["id"] in seen or b["source_file"] != PREFIX+file or
            b["statement_sha256"] != sha(c["statement"].encode()) or
            b["proof_sha256"] != sha(c["proof"].encode()) or
            b["source_sha256"] != r["source_sha256"] or
            b["standalone_script_replayed"] is not False):
            raise ValueError("invalid candidate binding")
        seen.add(b["id"])
    # The raw source is part of the checkpoint: verify exact native span binding
    # independently instead of trusting the counts emitted by a shard.
    raw = (folder/"source.lean").read_bytes()
    if sha(raw)!=r["source_sha256"] or git_blob(raw)!=r["git_blob_sha"]:
        raise ValueError("source bytes mismatch")
    rebuilt, _ = bind(raw, candidates, events)
    if rebuilt != bindings:
        raise ValueError("binding cannot be reproduced from native events")
    return r, bindings


def run(project, archive, shard, out, resume=None):
    project=project.resolve(); out=out.resolve()
    groups, shards, digest=load_plan(archive)
    select(shards, shard, 1)
    env=identity(project)
    expected=expected_identity(digest)
    expected["lean_version"]=env["lean_version"]
    expected["lake_manifest_sha256"]=env["lake_manifest_sha256"]
    out.mkdir(parents=True,exist_ok=True)
    for file in shards[shard]:
        folder = out/module_name(file)
        try:
            if folder.exists():
                validate(folder,file,groups[file],expected)
                continue
            raw=(project/file).read_bytes()
            blob=git(project,"rev-parse",f"HEAD:{file}").decode().strip()
            if raw != git(project,"show",f"HEAD:{file}") or git_blob(raw)!=blob:
                raise ValueError("pinned source mismatch")
            if resume and (resume/module_name(file)).is_dir():
                import shutil
                old=resume/module_name(file)
                try:
                    r,_=validate(old,file,groups[file],expected)
                    if r["git_blob_sha"] != blob:
                        raise ValueError("checkpoint source does not match upstream")
                    shutil.copytree(old,folder)
                    continue
                except Exception as exc:
                    if folder.exists():
                        shutil.rmtree(folder)
                    print("discarded invalid checkpoint",file,str(exc),flush=True)
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                d=Path(tmp)
                (d/"source.lean").write_bytes(raw)
                events=d/"events.jsonl"
                with (d/"native.log").open("w") as log:
                    proc=subprocess.run(["lake","env","lean","--run",str(EXTRACTOR),file,
                                    module_name(file),str(events)],cwd=project,
                                   stdout=log,stderr=subprocess.STDOUT,check=False,timeout=1200)
                if proc.returncode:
                    raise RuntimeError(f"Lean exit {proc.returncode}: "+(d/"native.log").read_text(errors="replace")[-1600:])
                native=read_rows(events)
                bindings, reasons=bind(raw, groups[file], native)
                rows_jsonl(d/"bindings.jsonl",bindings)
                write(d/"receipt.json",{**expected,"file":file,"status":"completed",
                    "git_blob_sha":blob,"source_sha256":sha(raw),"candidate_rows":len(groups[file]),
                    "witness_count":len(native),"native_name_classification":reasons,
                    "sha256":{n:file_sha(d/n) for n in ("events.jsonl","bindings.jsonl")}})
                validate(d,file,groups[file],expected)
                d.rename(folder)
            print("completed",file,len(bindings),"/",len(groups[file]),flush=True)
        except Exception as exc:
            write(out/(module_name(file)+".failed.json"),
                  {**expected,"file":file,"status":"failed","candidate_rows":len(groups[file]),
                   "error":str(exc)[:2000]})
            print("failed",file,str(exc),flush=True)


def merge(archive, start, count, checkpoints, out, project):
    if git(project,"rev-parse","HEAD").decode().strip()!=PIN:
        raise ValueError("merge needs pinned source checkout")
    groups, shards, digest=load_plan(archive)
    indices=select(shards,start,count)
    expected=expected_identity(digest)
    expected["lake_manifest_sha256"]=sha(git(project,"show","HEAD:lake-manifest.json"))
    out.mkdir(parents=True,exist_ok=False)
    results=[]; bindings=[]; ids=set(); status=Counter()
    for i in indices:
        for file in shards[i]:
            folder=checkpoints/f"lean-rollout-shard-{i}"/module_name(file)
            total=len(groups[file])
            try:
                r, rows=validate(folder,file,groups[file],expected)
                if ids.intersection(b["id"] for b in rows):
                    raise ValueError("duplicate ID across modules")
                if "version 4.37.0" not in r.get("lean_version",""):
                    raise ValueError("invalid native toolchain version")
                if r["git_blob_sha"] != git(project,"rev-parse",f"HEAD:{file}").decode().strip():
                    raise ValueError("module receipt does not match pinned Git tree")
                result={"file":file,"status":"completed","candidate_rows":total,"bound":len(rows),
                        "unbound":total-len(rows),"source_sha256":r["source_sha256"],
                        "lean_version":r["lean_version"],"witness_count":r["witness_count"],"native_name_classification":r["native_name_classification"],
                        "sha256":r["sha256"],"git_blob_sha":r["git_blob_sha"]}
                # count named theorem witnesses by tactic-vs-term after reading once
                kinds=defaultdict(set)
                for e in read_rows(folder/"events.jsonl"):
                    kinds[e["full_name"]].add(e["event_kind"])
                result["term_only_bound"]=sum(kinds[b["full_name"]]=={"term"} for b in rows)
                ids.update(b["id"] for b in rows)
                bindings.extend(rows)
            except Exception as exc:
                failure=folder.with_name(folder.name+".failed.json")
                result={"file":file,"status":"failed_or_missing","candidate_rows":total,"bound":0,
                        "unbound":0,"unaudited":total,"error":str(exc)[:1000]}
                if failure.is_file():
                    result["module_failure"]=json.loads(failure.read_text()).get("error")
            results.append(result); status[result["status"]]+=1
    rows_jsonl(out/"bindings.jsonl",bindings)
    report={**expected,"total_archive_rows":TOTAL,"total_archive_modules":len(groups),
            "total_shards":len(shards),"shards":indices,"modules":results,"module_status_counts":dict(status),
            "candidate_rows_selected":sum(r["candidate_rows"] for r in results),
            "bound_rows":len(bindings),"unbound_rows":sum(r["unbound"] for r in results),
            "unaudited_rows":sum(r.get("unaudited",0) for r in results),
            "term_only_bound":sum(r.get("term_only_bound",0) for r in results),
            "proof_constant_edges":sum(len(b["proof_constants"]) for b in bindings),
            "type_constant_edges":sum(len(b["type_constants"]) for b in bindings),
            "bindings_sha256":file_sha(out/"bindings.jsonl"),
            "complete_selected_shards":status["failed_or_missing"]==0,
            "standalone_replay":False}
    assert report["candidate_rows_selected"]==report["bound_rows"]+report["unbound_rows"]+report["unaudited_rows"]
    write(out/"summary.json",report)
    print("ROLLOUT_SUMMARY "+json.dumps({k:v for k,v in report.items() if k!="modules"}),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["matrix","files","run","merge"])
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--start",type=int,default=0); p.add_argument("--count",type=int,default=6)
    p.add_argument("--shard",type=int); p.add_argument("--project",type=Path)
    p.add_argument("--out",type=Path); p.add_argument("--checkpoints",type=Path)
    p.add_argument("--resume",type=Path)
    a=p.parse_args()
    if a.action in ("matrix","files"):
        groups, shards, digest=load_plan(a.archive)
        if a.action=="matrix": print(json.dumps(select(shards,a.start,a.count)))
        else:
            select(shards,a.shard,1)
            print("\n".join(map(module_name,shards[a.shard])))
    elif a.action=="run": run(a.project,a.archive,a.shard,a.out,a.resume)
    else: merge(a.archive,a.start,a.count,a.checkpoints,a.out,a.project)


if __name__=="__main__":
    main()
