"""Replay exact archived Lean proofs in their pinned original module context."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from .adapters.lean import _segments, _split_signature, mask
from .corpus_quality import digest
from .native_lean_trace import PIN

ARCHIVE_SHA256 = "67948da62ff6b2bfdf2245f04a8b69c1354e0cb1bee053d38a2d425dd3986d9b"
MODULE = re.compile(r"Mathlib/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.lean")
NAME = re.compile(r"[\w][\w'.]*", re.UNICODE)
ID = re.compile(r"mathlib4-lean4-[A-Za-z0-9-]+")
STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
PILOT_NAMESPACES = {
    "Mathlib/Data/Nat/Basic.lean": "Nat",
    "Mathlib/Data/Bool/Basic.lean": "Bool",
    "Mathlib/Data/Int/Basic.lean": "Int",
    "Mathlib/Data/Fin/Basic.lean": "Fin",
    "Mathlib/Data/List/Basic.lean": "List",
    "Mathlib/Data/Option/Basic.lean": "Option",
}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def git(project, *args):
    return subprocess.check_output(["git", "-C", str(project), *args])


def check_environment(project):
    if git(project, "status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("modified Mathlib checkout")
    manifest = json.loads((project / "lake-manifest.json").read_text())
    for package in manifest["packages"]:
        if package["type"] != "git":
            raise ValueError("unsupported dependency type")
        checkout = project / ".lake/packages" / package["name"]
        if (git(checkout, "rev-parse", "HEAD").decode().strip() != package["rev"] or
            git(checkout, "status", "--porcelain", "--untracked-files=no").strip()):
            raise ValueError("modified dependency: " + package["name"])
    return digest(project / "lake-manifest.json")


def question_ids(root):
    manifest = json.loads((root / "manifest.json").read_text())
    result = {}
    for name, info in manifest["shards"].items():
        path = root / name
        if digest(path) != info["sha256"]:
            raise ValueError("question shard checksum mismatch: " + name)
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["id"] in result:
                    raise ValueError("duplicate question id")
                result[row["id"]] = row["statement"]
    return result


def inject(source, candidates, namespace):
    """Return a module with exact matching archived proofs substituted."""
    by_text = defaultdict(list)
    for row in candidates:
        by_text[(row["statement"], row["proof"])].append(row)
    spans = defaultdict(list)
    for start, end in _segments(source, False):
        clean = mask(source[start:end])
        statement, proof = _split_signature(clean.strip())
        if proof is None:
            continue
        matches = by_text.get((statement, proof), [])
        if len(matches) == 1:
            row = matches[0]
            if (not NAME.fullmatch(row.get("theorem_name") or "") or
                not ID.fullmatch(row["id"]) or re.search(r"\b(?:sorry|admit)\b", mask(proof, strings=True))):
                continue
            offset = len(clean) - len(clean.lstrip()) + len(statement)
            separator = clean.find(":=", offset)
            if separator < 0:
                continue
            proof_end = len(clean.rstrip())
            spans[row["id"]].append((start + separator + 2, start + proof_end, row))
    edits = []
    accepted = {}
    for id_, occurrences in spans.items():
        if len(occurrences) != 1:
            continue
        start, end, row = occurrences[0]
        name = row["theorem_name"]
        if not name.startswith("_root_."):
            name = "_root_." + namespace + "." + name
        replacement = (f" {row['proof']}\n"
                       f'#eval IO.println "REPLAY_START:{id_}"\n'
                       f"#print axioms {name}\n"
                       f'#eval IO.println "REPLAY_END:{id_}"\n')
        edits.append((start, end, replacement))
        accepted[id_] = row
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source, accepted


def axioms_from_log(log, id_):
    start = "REPLAY_START:" + id_
    end = "REPLAY_END:" + id_
    if log.count(start) != 1 or log.count(end) != 1:
        return None
    section = log.split(start, 1)[1].split(end, 1)[0]
    if "does not depend on any axioms" in section:
        return []
    match = re.search(r"depends on axioms:\s*\[([^\]]*)\]", section, re.S)
    if not match:
        return None
    return [x.strip() for x in match.group(1).split(",") if x.strip()]


def run(project, archive, questions, modules, out, timeout):
    if digest(archive) != ARCHIVE_SHA256:
        raise ValueError("unexpected historical archive")
    if git(project, "rev-parse", "HEAD").decode().strip() != PIN:
        raise ValueError("unexpected Mathlib revision")
    lake_manifest_sha256 = check_environment(project)
    if (len(set(modules)) != len(modules) or
        not all(MODULE.fullmatch(m) and m in PILOT_NAMESPACES for m in modules)):
        raise ValueError("invalid module list")
    version = subprocess.check_output(["lake", "env", "lean", "--version"],
                                      cwd=project, text=True).strip()
    if "version 4.37.0" not in version or "8ace68f13a4e75a6379035dc8cb6366221ca8c1d" not in version:
        raise ValueError("unexpected Lean toolchain")
    ids = question_ids(questions)
    groups = defaultdict(list)
    with gzip.open(archive, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            file = (row.get("source") or {}).get("file", "").removeprefix("data/raw/mathlib4/")
            if file in modules and ids.get(row["id"]) == row["statement"] and row.get("proof"):
                groups[file].append(row)
    out.mkdir(parents=True, exist_ok=False)
    results = []
    summaries = []
    for file in modules:
        raw = (project / file).read_bytes()
        if raw != git(project, "show", f"HEAD:{file}"):
            raise ValueError("modified source: " + file)
        rewritten, accepted = inject(raw.decode("utf-8"), groups[file], PILOT_NAMESPACES[file])
        entry = {"module": file, "source_sha256": hashlib.sha256(raw).hexdigest(),
                 "candidate_rows": len(groups[file]), "exact_matches": len(accepted)}
        for row in groups[file]:
            if row["id"] not in accepted:
                results.append({"id": row["id"], "module": file, "status": "no_unique_exact_match"})
        log = ""
        code = None
        if accepted:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                target = root / file
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(rewritten, encoding="utf-8")
                try:
                    proc = subprocess.run(["lake", "env", "lean", "-R", str(root), str(target)],
                                          cwd=project, text=True, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, timeout=timeout)
                    code, log = proc.returncode, proc.stdout
                except subprocess.TimeoutExpired:
                    log = "module replay timed out"
        entry["exit_code"] = code
        for id_, row in accepted.items():
            axioms = axioms_from_log(log, id_)
            if code != 0:
                status = "module_replay_failed"
            elif axioms is None:
                status = "axiom_audit_missing"
            elif set(axioms) - STANDARD_AXIOMS:
                status = "nonstandard_axioms"
            else:
                status = "replayed_standard_axioms"
            results.append({"id": id_, "module": file, "status": status, "axioms": axioms,
                            "statement_sha256": sha(row["statement"]),
                            "proof_sha256": sha(row["proof"])})
        summaries.append(entry)
        print(file, entry, flush=True)
        if code not in (None, 0):
            (out / (file.replace("/", "_") + ".log")).write_text(log, encoding="utf-8")
    with (out / "results.jsonl").open("w", encoding="utf-8") as stream:
        for row in results:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {"policy": "exact_archive_context_replay_v1", "mathlib_commit": PIN,
               "lean_version": version, "archive_sha256": ARCHIVE_SHA256,
               "lake_manifest_sha256": lake_manifest_sha256,
               "runner_sha256": digest(Path(__file__)),
               "results_sha256": digest(out / "results.jsonl"),
               "question_manifest_sha256": digest(questions / "manifest.json"),
               "modules": summaries, "counts": dict(Counter(r["status"] for r in results)),
               "scope": "archived proof substituted into original module; imports and preceding declarations retained"}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("project", "archive", "questions", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--module", action="append", required=True)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    print(json.dumps(run(args.project, args.archive, args.questions, args.module, args.out, args.timeout)))
