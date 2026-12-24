"""Reconcile local historical JSONL archives against downloaded Actions artifacts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .audit_rebuild_delta import NAMES, compare, rows, scan, suspicious_proof
from .reclean_all import sha, write_json


def audit(baseline, candidate_root, manifest_path, receipt_path):
    manifest = json.loads(manifest_path.read_text())
    receipt = json.loads(receipt_path.read_text())
    report = {"prior_run_id": receipt["workflow_run"],
              "baseline_source": "local historical JSONL archive, not HF main",
              "native_verified": False, "publication_ready": False, "datasets": {}}
    for name in NAMES:
        historical = baseline / f"{name}.jsonl.gz"
        candidate = candidate_root / name / f"{name}.jsonl.gz"
        hs, cs = sha(historical), sha(candidate)
        if hs != manifest[name]["archive_sha256"] or cs != receipt["sources"][name]["artifacts"][candidate.name]["sha256"]:
            raise ValueError(f"archive or artifact hash mismatch: {name}")
        old, new = scan([historical], name), scan([candidate], name)
        if old[0]["identity_digest"] != manifest[name]["identity_digest"]:
            raise ValueError(f"historical identity fingerprint mismatch: {name}")
        if new[0]["rows"] != receipt["sources"][name]["rows"]:
            raise ValueError(f"candidate count mismatch: {name}")
        content = compare(old, new)
        of, nf = old[1], new[1]
        content["records_in_old_only_files"] = sum(of[k] for k in of.keys()-nf.keys())
        content["records_in_new_only_files"] = sum(nf[k] for k in nf.keys()-of.keys())
        content["net_change_common_files"] = sum(nf[k]-of[k] for k in nf.keys()&of.keys())
        delta = content["records_in_new_only_files"]-content["records_in_old_only_files"]+content["net_change_common_files"]
        if delta != new[0]["rows"]-old[0]["rows"]:
            raise ValueError("unreconciled row count")
        content["count_delta_reconciled"] = delta
        if name.startswith("mathlib") and new[0]["suspect_proof_boundary"]:
            content["suspect_candidates"] = [{"id": r["id"], "theorem_name": r["theorem_name"],
                                              "source": r.get("source")}
                                             for r in rows(candidate) if suspicious_proof(r.get("proof"))]
        report["datasets"][name] = {
            "dataset": name, "baseline_archive_sha256": hs, "candidate_artifact_sha256": cs,
            "baseline": old[0], "candidate": new[0], "comparison": content}
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--candidate-root", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    write_json(a.out, audit(a.baseline, a.candidate_root, a.manifest, a.receipt))
