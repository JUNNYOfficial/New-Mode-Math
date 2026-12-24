"""Bind native Lean4 theorem command spans to exact rebuilt archive content.

The result is audit-only: a proof expression came from elaborating the original
source command and direct syntactic constants are native evidence. It is not
an independent replay of a standalone extracted script, nor axiom auditing.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import subprocess

from .adapters.lean import _split_signature, mask
from .native_lean_trace import PIN, sha, text_at
from .reclean_all import write_json, sha as file_sha

ROOT = Path(__file__).resolve().parents[1]


def bind(source, rows, events):
    index = defaultdict(list)
    for r in rows:
        index[(r["statement"], r["proof"])].append(r)
    evidence = defaultdict(list)
    for event in events:
        evidence[event["full_name"]].append(event)
    results = []
    reasons = Counter()
    seen = set()
    for name, group in sorted(evidence.items()):
        candidates = {}
        for event in group:
            start, end = event["start_byte"], event["end_byte"]
            for a, b in event["command_spans"]:
                if not (a <= start < end <= b):
                    continue
                command = text_at(source, a, b)
                stmt, proof = _split_signature(mask(command).strip())
                if proof is None:
                    continue
                for row in index.get((stmt, proof), ()):
                    # Match full text AND source location; short name alone is never evidence.
                    line = source[:a].count(b"\n") + 1
                    if (row["source"]["start_line"] != line or
                        not row.get("theorem_name") or not (name == row["theorem_name"] or name.endswith("." + row["theorem_name"]))):
                        continue
                    candidates[row["id"], a, b] = row
        if len(candidates) != 1:
            reasons["no_unique_exact_command_match"] += 1
            continue
        (id_, a, b), row = next(iter(candidates.items()))
        if id_ in seen or not all(a <= e["start_byte"] < e["end_byte"] <= b for e in group):
            reasons["ambiguous_or_outside_command"] += 1
            continue
        proof_sets = {tuple(sorted(set(e["proof_constants"]))) for e in group}
        type_sets = {tuple(sorted(set(e["type_constants"]))) for e in group}
        if len(proof_sets) != 1 or len(type_sets) != 1:
            raise ValueError("inconsistent kernel expression references")
        seen.add(id_)
        results.append({
            "id": id_, "full_name":name, "source_file": row["source"]["file"],
            "command_start_byte":a, "command_end_byte":b, "source_sha256": sha(source),
            "command_sha256": sha(source[a:b]), "statement_sha256":sha(row["statement"].encode()),
            "proof_sha256":sha(row["proof"].encode()), "native_events":len(group),
            "proof_constants":list(next(iter(proof_sets))),
            "type_constants":list(next(iter(type_sets))),
            "evidence":"native_elaborated_exact_source_command",
            "standalone_script_replayed":False,
        })
        reasons["bound"] += 1
    return results, dict(reasons)


def run(project, archive, manifest, out):
    project = project.resolve(); out = out.resolve(); out.mkdir(parents=True,exist_ok=False)
    def git(*args): return subprocess.check_output(["git",*args],cwd=project)
    if git("rev-parse","HEAD").decode().strip()!=PIN:
        raise ValueError("unexpected Mathlib commit")
    receipt=json.loads((ROOT/"data/provenance/reclean-all-51464476308.json").read_text())
    if file_sha(archive)!=receipt["sources"]["mathlib4"]["artifacts"]["mathlib4.jsonl.gz"]["sha256"]:
        raise ValueError("wrong candidate archive bytes")
    config=json.loads(manifest.read_text())
    if config["commit"] != PIN:
        raise ValueError("manifest commit mismatch")
    tools = {}
    for rel in ("lean-toolchain", "lake-manifest.json"):
        raw = (project/rel).read_bytes()
        if raw != git("show", f"HEAD:{rel}"):
            raise ValueError("modified pinned environment: " + rel)
        tools[rel] = sha(raw)
    modules=config["modules"]
    files={m["file"] for m in modules}
    selected=defaultdict(list)
    with gzip.open(archive,"rt",encoding="utf-8") as f:
        for line in f:
            r=json.loads(line); path=r.get("source",{}).get("file","")
            prefix="data/raw/mathlib4/"
            if path.startswith(prefix) and path[len(prefix):] in files:
                selected[path[len(prefix):]].append(r)
    version=subprocess.check_output(["lake","env","lean","--version"],cwd=project,text=True).strip()
    if "version 4.37.0" not in version:
        raise ValueError("wrong Lean toolchain")
    summary={"commit":PIN,"toolchain":version,"archive_sha256":file_sha(archive),
             "scope":"exact source command alignment; not standalone replay or complete dependency closure",
             "pinned_environment_sha256":tools,"modules":[],"archive_rows_in_modules":0,"bound_rows":0,
             "proof_constant_edges":0,"type_constant_edges":0}
    with (out/"bindings.jsonl").open("w",encoding="utf-8") as target:
        for m in modules:
            rel=m["file"]; raw=(project/rel).read_bytes()
            if raw!=git("show",f"HEAD:{rel}"):
                raise ValueError("modified pinned source")
            events_path=out/(m["module"]+".events.jsonl")
            subprocess.run(["lake","env","lean","--run",str(ROOT/"scripts/lean_native/Boundaries.lean"),
                            rel,m["module"],str(events_path)],cwd=project,check=True,timeout=300)
            events=[json.loads(line) for line in events_path.read_text().splitlines()]
            bindings,reasons=bind(raw,selected[rel],events)
            for row in bindings: target.write(json.dumps(row,ensure_ascii=False,sort_keys=True)+"\n")
            summary["modules"].append({"file":rel,"git_blob_sha":git("rev-parse",f"HEAD:{rel}").decode().strip(),"source_sha256":sha(raw),"candidate_rows":len(selected[rel]),
                                        "native_events":len(events),"native_theorems":len({e["full_name"] for e in events}),
                                        "classification":reasons,"events_sha256":file_sha(events_path)})
            summary["archive_rows_in_modules"]+=len(selected[rel])
            summary["bound_rows"]+=len(bindings)
            summary["proof_constant_edges"]+=sum(len(r["proof_constants"]) for r in bindings)
            summary["type_constant_edges"]+=sum(len(r["type_constants"]) for r in bindings)
    summary["bindings_sha256"]=file_sha(out/"bindings.jsonl")
    write_json(out/"summary.json",summary)
    print("NATIVE_BINDING_SUMMARY "+json.dumps(summary),flush=True)
    if not summary["bound_rows"]: raise ValueError("no native source command matches")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("project","archive","manifest","out"): p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();run(a.project,a.archive,a.manifest,a.out)
