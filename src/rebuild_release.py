"""Run the P1–P4 release process against immutable, hash-checked new records."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import shutil

from . import audit_splits, benchmark, corpus_quality as q, split, stats
from . import dependency_split, metamath_graph, audit_p4, audit_quality
from .processed import collect, iter_lines
from .reclean_all import BASELINE, download, sha, write_json
from .verify_metamath import verify

ROOT = Path(__file__).resolve().parents[1]
REBUILD = "data/provenance/reclean-all-51464476308.json"
CORRECTION = "data/provenance/rebuild-delta-audit-51529810034.json"
MM_PIN = "e2dd60be005e44d7f2cd549e22eaf711c4c32b04"
TOTAL = 1254297


def assemble(previous, corrected, out):
    archive = json.loads((ROOT / REBUILD).read_text())
    repair = json.loads((ROOT / CORRECTION).read_text())
    receipts = dict(archive["sources"])
    receipts["mizar-mml"] = repair["datasets"]["mizar-mml"]["corrected_receipt"]
    processed = out / "processed"
    processed.mkdir(parents=True, exist_ok=False)
    manifest = {}
    for name in sorted(BASELINE):
        root = corrected if name == "mizar-mml" else previous / f"reclean-{name}-attempt-1"
        expected = receipts[name]
        if expected["status"] != "success":
            raise ValueError(f"missing successful receipt: {name}")
        actual = json.loads((root / "receipt.json").read_text())
        if actual != expected:
            raise ValueError(f"receipt mismatch for {name}")
        for file, details in expected["artifacts"].items():
            path = root / file
            if sha(path) != details["sha256"] or path.stat().st_size != details["bytes"]:
                raise ValueError(f"artifact integrity mismatch: {name}/{file}")
        target = processed / f"{name}.jsonl.gz"
        shutil.copyfile(root / target.name, target)
        manifest[name] = expected
    if set(manifest) != set(BASELINE) or sum(x["rows"] for x in manifest.values()) != TOTAL:
        raise ValueError("full corrected corpus count mismatch")
    write_json(out / "input-manifest.json", {"archive_run":51464476308, "correction_run":51529810034,
        "total":TOTAL, "sources":manifest})
    return processed, manifest


def run_pipeline(previous, corrected, out, helper):
    # Every phase starts with verified inputs in a new candidate directory.
    out.mkdir(parents=True, exist_ok=True)
    receipts = out / "receipts"
    receipts.mkdir(exist_ok=False)
    processed, source_manifest = assemble(previous, corrected, out)
    shutil.copyfile(out / "input-manifest.json", receipts / "input-manifest.json")
    partitions = out / "splits"
    partitions.mkdir()
    split._write(collect(processed), partitions)
    audit = audit_splits.audit(processed, partitions)
    if audit["total"] != TOTAL:
        raise ValueError("split coverage mismatch")
    meta = json.loads((partitions / "meta.json").read_text())
    # Explicitly check P0's confirmed cross-declaration record stays isolated.
    target = "mathlib-lean3-v2-658e463820d25788517b1ffd"
    hits = []
    for part, path in q.paths(partitions):
        for row in q.rows(path):
            if row["id"] == target:
                hits.append((q.PARTS[part], row.get("quarantine_reason")))
    if hits != [("quarantine", "suspected_lean_declaration_boundary")]:
        raise ValueError("known contaminated Lean record was not isolated")
    audit["confirmed_lean_boundary_quarantined"] = target
    write_json(receipts / "p1-split-audit.json", audit)
    shutil.copyfile(partitions / "meta.json", receipts / "p1-split-meta.json")
    # Fresh proof verification, never reusing old corpus IDs.
    verification = out / "verification"
    verification.mkdir()
    raw = out / "raw"
    raw.mkdir()
    paths = {}
    native = {"scope":"native Metamath verification of exact candidate proof strings",
              "datasets":{}, "other_provers":"not verified by this corpus-level run"}
    dl = {"downloads":[]}
    for name, filename in (("setmm", "set.mm"), ("isetmm", "iset.mm")):
        source = raw / filename
        download(f"https://raw.githubusercontent.com/metamath/set.mm/{MM_PIN}/{filename}", source, dl)
        original = source_manifest[name]["downloads"][0]["sha256"]
        if sha(source) != original:
            raise ValueError(f"Metamath source differs from original rebuild: {name}")
        paths[name] = source
        summary = verify(source, collect(processed)[name], verification / name, timeout=3600)
        if not summary["database_verified"] or summary["status_counts"].get("verified",0) != source_manifest[name]["rows"]:
            raise ValueError(f"native verification failed {name}")
        native["datasets"][name] = summary
        native["datasets"][name]["records_sha256"] = sha(verification / name / "records.jsonl.gz")
    native["raw_downloads"] = dl["downloads"]
    # Empty Lean verification index is intentional: old IDs are not transferable.
    with gzip.open(verification / "lean-core.jsonl.gz", "wt"):
        pass
    write_json(receipts / "p2-native-metamath.json", native)
    # Detect exact and near overlap; near peer flags are diagnostic, NOT archive deletion.
    quality = out / "quality"
    q.build(partitions, verification, quality, helper, .95, 64)
    audit_quality.audit(partitions, quality)
    shutil.copyfile(quality / "summary.json", receipts / "p1-quality-summary.json")
    # New dependency graph and stricter dependency-ordered CC0 subset.
    graph = out / "graph"
    metamath_graph.build(partitions, quality, verification, paths, graph)
    shutil.copyfile(graph / "summary.json", receipts / "p3-graph-summary.json")
    p4 = out / "p4"
    dependency_split.build(partitions, graph, paths, p4, helper, threshold=.95, cap=64)
    result = audit_p4.audit(partitions, graph, p4, paths)
    write_json(p4 / "audit.json", result)
    shutil.copyfile(p4 / "summary.json", receipts / "p4-summary.json")
    shutil.copyfile(p4 / "audit.json", receipts / "p4-audit.json")
    # Candidate metadata is separate from the historical published manifest.
    stats.PROCESSED = processed
    stats.OUT = receipts / "candidate-stats.json"
    stats.main()
    license_counts = Counter()
    for entry in source_manifest.values():
        license_counts.update(entry["licenses"])
    if sum(license_counts.values()) != TOTAL:
        raise ValueError("license count mismatch")
    write_json(receipts / "candidate-dataset-info.json", {
        "corpus_kind":"corrected_candidate_archive", "total_num_rows":TOTAL,
        "publication_scope":"native_verified_CC0_Metamath_only",
        "source_files":{name:entry["artifacts"] for name,entry in source_manifest.items()},
        "license_label_counts":dict(license_counts), "license_labels_are_not_legal_clearance":True,
        "train_candidate_counts":meta["counts"], "p4_published_counts":result["published_counts"],
        "proof_compilation_coverage":"only fresh native Metamath rows verified here; separate upstream builds are not row verification",
    })
    summary = json.loads((p4 / "summary.json").read_text())
    markdown = """---
license: cc0-1.0
task_categories:
- text-generation
---
# Rebuilt dependency-ordered Metamath corpus

Code & reproducibility: https://github.com/JUNNYOfficial/New-Mode-Math

This independent release uses only native-verified CC0 set.mm and iset.mm rows
from the corrected 16-source corpus. The historic HF main and p4 remain unchanged.
The full candidate archive has 1,254,297 rows; no mixed/unknown-license source
is redistributed in this release. Proof checking is not claimed for other provers.

## Verified partitions

| Partition | Rows |
|---|---:|
"""
    for part,count in summary["published_counts"].items():
        markdown += f"| {part} | {count:,} |\n"
    markdown += "\n| Dataset | Rows | License |\n|---|---:|---|\n"
    for name,counts in summary["dataset_counts"].items():
        markdown += f"| {name} | {sum(counts.values()):,} | CC0-1.0 |\n"
    markdown += """
Dependency-order audit: zero train/validation edges into later partitions,
zero exact normalized token groups across partitions. Approximate LSH at
Jaccard ≥0.95 screens detected train-to-holdout matches, not semantic equivalence;
it does not delete distinct theorem statements from the candidate archive.
Read `summary.json`, `audit.json`, and `release-manifest.json` for counts,
provenance and hashes. Load individual partition Parquet files via datasets.
"""
    (p4 / "README.md").write_text(markdown, encoding="utf-8")
    print("REBUILD_P1_P4_READY " + json.dumps({"candidate_total":TOTAL,
           "splits":audit["counts"], "native_verified":sum(v["status_counts"]["verified"] for v in native["datasets"].values()),
           "release_counts":result["published_counts"]}), flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("previous","corrected","out","helper"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    run_pipeline(a.previous,a.corrected,a.out,a.helper)
