"""Audit the three large source deltas against an independently hashed archive.

The audit is lexical only; it never promotes a record to native-verified.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re

from .adapters.lean import mask, suspicious_proof
from .reclean_all import sha, download, write_json

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("mizar-mml", "mathlib", "mathlib4")
MIZAR_BOUNDARY = re.compile(r"(?im)^\s*(?:theorem|definition|registration|notation|scheme|reserve|environ|begin)\b")


def rows(path):
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq
        for batch in pq.ParquetFile(path).iter_batches(batch_size=512):
            yield from batch.to_pylist()
    else:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                yield json.loads(line)


def file_of(row):
    source = row.get("source") or {}
    if isinstance(source, str):
        source = json.loads(source)
    return source.get("file", "")


def digest(values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def scan(paths, name):
    counters, files, names, statements, pairs, fingerprints = Counter(), Counter(), Counter(), Counter(), Counter(), []
    for path in paths:
        for r in rows(path):
            if r.get("dataset") != name:
                raise ValueError(f"wrong dataset in {path}")
            file, theorem = file_of(r), r.get("theorem_name") or ""
            statement, proof = r.get("statement") or "", r.get("proof") or ""
            counters["rows"] += 1
            counters["kind:" + (r.get("assertion_type") or "unknown")] += 1
            files[file] += 1
            if theorem:
                names[(file, theorem)] += 1
            else:
                counters["anonymous"] += 1
            statements[digest([file, statement])] += 1
            pairs[digest([file, statement, proof])] += 1
            fingerprints.append(digest([r.get("id"), file, theorem, statement, proof]))
            if name == "mizar-mml":
                if ";" in statement or MIZAR_BOUNDARY.search(statement):
                    counters["suspect_statement_boundary"] += 1
                if MIZAR_BOUNDARY.search(proof):
                    counters["suspect_proof_boundary"] += 1
            else:
                if suspicious_proof(proof):
                    counters["suspect_proof_boundary"] += 1
                if re.search(r"\b(?:sorry|admit)\b", mask(proof, strings=True)):
                    counters["placeholder_in_proof"] += 1
    summary = dict(counters)
    for key in ("anonymous", "suspect_statement_boundary", "suspect_proof_boundary", "placeholder_in_proof"):
        summary.setdefault(key, 0)
    summary.update(files=len(files), named_declaration_keys=len(names),
                   identity_digest=hashlib.sha256("".join(sorted(fingerprints)).encode()).hexdigest())
    return summary, files, names, statements, pairs


def compare(old, new):
    def overlap(a, b):
        return {"shared": sum((a & b).values()), "old_only": sum((a-b).values()),
                "new_only": sum((b-a).values())}
    of, nf = old[1], new[1]
    delta = [(k, of[k], nf[k], nf[k]-of[k]) for k in of.keys() | nf.keys()]
    return {"file_paths": {"shared": len(of.keys() & nf.keys()), "old_only": len(of.keys()-nf.keys()),
                           "new_only": len(nf.keys()-of.keys())},
            "largest_file_count_changes": sorted(delta, key=lambda x:(-abs(x[3]), x[0]))[:20],
            "named_declaration_multiset": overlap(old[2], new[2]),
            "exact_file_statement_multiset": overlap(old[3], new[3]),
            "exact_file_statement_proof_multiset": overlap(old[4], new[4])}


def baseline(root, output):
    result = {}
    for name in NAMES:
        p = root / f"{name}.jsonl.gz"
        summary, *_ = scan([p], name)
        result[name] = {"archive_sha256": sha(p), **summary}
    write_json(output, result)


def audit(previous, fixed, baseline_manifest, out):
    import tempfile
    expected = json.loads(baseline_manifest.read_text())
    archive = json.loads((ROOT / "data/provenance/reclean-all-51464476308.json").read_text())
    info = json.loads((ROOT / "data/hf/dataset_info.json").read_text())
    report = {"prior_run_id": 51464476308, "native_verified": False,
              "historical_comparison_status": "unverified", "datasets": {},
              "publication_ready": False}
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        receipt = {"downloads": []}
        remote = None
        try:
            api = "https://huggingface.co/api/datasets/AperLumen/theorem-proving-corpus/revision/main"
            download(api, tmp / "hub.json", receipt)
            meta = json.loads((tmp / "hub.json").read_text())
            pin = meta["sha"]
            if not re.fullmatch(r"[0-9a-f]{40}", pin):
                raise ValueError("unresolved Hub revision")
            remote = (pin, [x["rfilename"] for x in meta.get("siblings", [])])
            report["historical_hf_revision"] = pin
        except Exception as e:
            report["historical_hf_error"] = str(e)
        for name in NAMES:
            p = previous / f"reclean-{name}-attempt-1" / f"{name}.jsonl.gz"
            if sha(p) != archive["sources"][name]["artifacts"][p.name]["sha256"]:
                raise ValueError(f"prior candidate hash mismatch: {name}")
            candidate = scan([p], name)
            if candidate[0]["rows"] != archive["sources"][name]["rows"]:
                raise ValueError("candidate row count mismatch")
            entry = {"baseline_local_archive": expected[name], "candidate": candidate[0]}
            report["datasets"][name] = entry
            if remote:
                try:
                    pin, siblings = remote
                    files = []
                    item = info["splits"][name]
                    for filename in item.get("file_names") or [item["file_name"]]:
                        matches = [n for n in siblings if Path(n).name == filename]
                        if len(matches) != 1:
                            raise ValueError(f"missing or ambiguous archived Parquet: {filename}")
                        target = tmp / filename
                        download(f"https://huggingface.co/datasets/AperLumen/theorem-proving-corpus/resolve/{pin}/{matches[0]}", target, receipt)
                        files.append(target)
                    historical = scan(files, name)
                    if historical[0]["identity_digest"] != expected[name]["identity_digest"]:
                        raise ValueError("HF historical records do not match local archive fingerprint")
                    entry["historical_comparison"] = compare(historical, candidate)
                    entry["historical_status"] = "matched_local_archive"
                except Exception as e:
                    entry["historical_status"] = "unverified"
                    entry["historical_error"] = str(e)
            if name == "mizar-mml":
                current = scan([fixed / f"{name}.jsonl.gz"], name)
                receipt_fixed = json.loads((fixed / "receipt.json").read_text())
                if (receipt_fixed["revision"] != archive["sources"][name]["revision"]
                    or sha(fixed / f"{name}.jsonl.gz") != receipt_fixed["artifacts"][f"{name}.jsonl.gz"]["sha256"]
                    or current[0]["rows"] != receipt_fixed["rows"]):
                    raise ValueError("corrected Mizar provenance mismatch")
                entry.update(corrected=current[0], corrected_receipt=receipt_fixed,
                             same_revision_parser_comparison=compare(candidate, current))
        if all(x.get("historical_status") == "matched_local_archive" for x in report["datasets"].values()):
            report["historical_comparison_status"] = "matched_all"
        report["historical_downloads"] = receipt["downloads"]
    write_json(out, report)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--previous", type=Path)
    p.add_argument("--fixed", type=Path)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.baseline:
        baseline(a.baseline, a.out)
    else:
        audit(a.previous, a.fixed, a.manifest, a.out)
