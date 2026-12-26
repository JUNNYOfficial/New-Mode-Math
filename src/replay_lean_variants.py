"""Diagnose unmatched pilot rows and replay exact-statement boundary repairs."""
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

from .adapters.lean import _HEADER, _segments, _split_signature, mask
from .corpus_quality import digest
from .native_lean_trace import PIN
from .replay_lean_archive import (
    ARCHIVE_SHA256, PILOT_NAMESPACES, STANDARD_AXIOMS, axioms_from_log,
    check_environment, git, question_ids, sha,
)

LEAN_NAME = re.compile(r"[\w][\w'.!?]*", re.UNICODE)
RECORD_ID = re.compile(r"mathlib4-lean4-[A-Za-z0-9-]+")


def inject_variants(source, candidates, namespace):
    by_text = defaultdict(list)
    for row in candidates:
        by_text[(row["theorem_name"], row["statement"], row["proof"])].append(row)
    edits = defaultdict(list)
    for start, end in _segments(source, False):
        clean = mask(source[start:end])
        header = _HEADER.match(clean.strip())
        if not header:
            continue
        statement, proof = _split_signature(clean.strip())
        matches = by_text.get((header.group(2), statement, proof), [])
        if len(matches) != 1:
            continue
        row = matches[0]
        name = row["theorem_name"]
        if (not LEAN_NAME.fullmatch(name) or not RECORD_ID.fullmatch(row["id"]) or
            re.search(r"\b(?:sorry|admit)\b", mask(proof, strings=True))):
            continue
        offset = len(clean) - len(clean.lstrip()) + len(statement)
        separator = clean.find(":=", offset)
        if separator >= 0:
            edits[row["id"]].append((start + separator + 2, start + len(clean.rstrip()), row))
    accepted = {}
    replacements = []
    for id_, occurrences in edits.items():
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
        replacements.append((start, end, replacement))
        accepted[id_] = row
    for start, end, replacement in sorted(replacements, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source, accepted


def declarations(source):
    index = defaultdict(list)
    for start, end in _segments(source, False):
        code = mask(source[start:end]).strip()
        header = _HEADER.match(code)
        if header:
            statement, proof = _split_signature(code)
            index[header.group(2)].append((statement, proof))
    return index


def diagnose(row, index):
    entries = index.get(row.get("theorem_name"), [])
    exact = [(s, p) for s, p in entries if s == row["statement"] and p]
    if len(exact) == 1:
        _, proof = exact[0]
        if proof == row["proof"]:
            return "exact_source_proof", None
        if row["proof"].startswith(proof):
            suffix = row["proof"][len(proof):]
            if re.match(r"\s*\n\s*(?:end|attribute|variable|variables|section|namespace|open|local|set_option)\b", suffix):
                return "boundary_prefix_repair", proof
        return "different_proof", None
    if len(exact) > 1:
        return "ambiguous_exact_statement", None
    normalized = [(s, p) for s, p in entries
                  if " ".join(s.split()) == " ".join(row["statement"].split()) and p]
    if len(normalized) == 1:
        return "normalized_statement_only", None
    if not entries:
        return "name_missing", None
    return "statement_mismatch_or_ambiguous", None


def run(project, archive, questions, prior, out, timeout):
    if digest(archive) != ARCHIVE_SHA256 or git(project, "rev-parse", "HEAD").decode().strip() != PIN:
        raise ValueError("unexpected archive or Mathlib revision")
    environment_hash = check_environment(project)
    version = subprocess.check_output(["lake", "env", "lean", "--version"],
                                      cwd=project, text=True).strip()
    if "8ace68f13a4e75a6379035dc8cb6366221ca8c1d" not in version:
        raise ValueError("unexpected Lean version")
    previous = json.loads((prior / "summary.json").read_text())
    if digest(prior / "results.jsonl") != previous["results_sha256"]:
        raise ValueError("prior result checksum mismatch")
    if digest(questions / "manifest.json") != previous["question_manifest_sha256"]:
        raise ValueError("prior question manifest mismatch")
    prior_rows = [json.loads(line) for line in (prior / "results.jsonl").read_text().splitlines()]
    pending = {r["id"] for r in prior_rows if r["status"] == "no_unique_exact_match"}
    modules = [m["module"] for m in previous["modules"]]
    if not all(m in PILOT_NAMESPACES for m in modules):
        raise ValueError("unsupported prior module")
    ids = question_ids(questions)
    groups = defaultdict(list)
    with gzip.open(archive, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["id"] in pending:
                file = row["source"]["file"].removeprefix("data/raw/mathlib4/")
                if file not in modules or ids.get(row["id"]) != row["statement"]:
                    raise ValueError("prior row identity mismatch")
                groups[file].append(row)
    if sum(map(len, groups.values())) != len(pending):
        raise ValueError("missing prior rows")
    out.mkdir(parents=True, exist_ok=False)
    results = []
    repairs = []
    for file in modules:
        raw = (project / file).read_bytes()
        if raw != git(project, "show", f"HEAD:{file}"):
            raise ValueError("modified source")
        source = raw.decode()
        index = declarations(source)
        prepared = []
        repaired_rows = {}
        records = {}
        for row in groups[file]:
            reason, proof = diagnose(row, index)
            result = {"id": row["id"], "module": file, "diagnosis": reason,
                      "statement_sha256": sha(row["statement"]),
                      "original_proof_sha256": sha(row["proof"])}
            results.append(result)
            records[row["id"]] = result
            if proof is not None:
                repaired = dict(row, proof=proof)
                prepared.append(repaired)
                repaired_rows[row["id"]] = repaired
                result["repaired_proof_sha256"] = sha(proof)
            elif reason == "exact_source_proof":
                prepared.append(row)
        rewritten, accepted = inject_variants(source, prepared, PILOT_NAMESPACES[file])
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
            if code != 0:
                (out / (file.replace("/", "_") + ".log")).write_text(log)
        for id_, result in records.items():
            if result["diagnosis"] not in {"boundary_prefix_repair", "exact_source_proof"}:
                result["status"] = "unverified"
            elif id_ not in accepted:
                result["status"] = "repair_not_injected"
            else:
                axioms = axioms_from_log(log, id_)
                result["axioms"] = axioms
                if code != 0 or axioms is None or set(axioms) - STANDARD_AXIOMS:
                    result["status"] = "repair_replay_failed"
                else:
                    result["status"] = ("repaired_prefix_replayed" if result["diagnosis"] ==
                                        "boundary_prefix_repair" else "exact_name_replayed")
                    if id_ in repaired_rows:
                        row = repaired_rows[id_]
                        repairs.append({
                            "id": "lean4-repair-" + sha(id_ + ":" + row["proof"])[:24],
                            "parent_id": id_, "statement": row["statement"], "proof": row["proof"],
                            "prover": "lean4", "module": file, "mathlib_commit": PIN,
                            "theorem_name": row["theorem_name"], "license": row.get("license"),
                            "source": row.get("source"), "imports": row.get("imports", []),
                            "verification": "original_context_standard_axioms",
                            "axioms": axioms,
                            "original_proof_sha256": result["original_proof_sha256"],
                        })
        print(file, "pending", len(groups[file]), "replayed_candidates", len(accepted),
              "exit", code, flush=True)
    path = out / "results.jsonl"
    with path.open("w", encoding="utf-8") as stream:
        for row in results:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    repair_path = out / "repairs.jsonl"
    with repair_path.open("w", encoding="utf-8") as stream:
        for row in repairs:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    report = {"policy": "exact_statement_source_prefix_repair_v1", "mathlib_commit": PIN,
              "lean_version": version, "archive_sha256": ARCHIVE_SHA256,
              "lake_manifest_sha256": environment_hash, "runner_sha256": digest(Path(__file__)),
              "replay_runner_sha256": digest(Path(__file__).with_name("replay_lean_archive.py")),
              "prior_results_sha256": digest(prior / "results.jsonl"),
              "question_manifest_sha256": digest(questions / "manifest.json"),
              "results_sha256": digest(path), "rows": len(results),
              "repairs_sha256": digest(repair_path), "repair_rows": len(repairs),
              "diagnoses": dict(Counter(r["diagnosis"] for r in results)),
              "statuses": dict(Counter(r["status"] for r in results)),
              "scope": "exact-name replay and derived proof prefixes in original module context"}
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("project", "archive", "questions", "prior", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    print(json.dumps(run(args.project, args.archive, args.questions, args.prior, args.out, args.timeout)))
