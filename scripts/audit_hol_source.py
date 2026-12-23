"""Replay the historical HOL adapter/dedup/filter against a pinned mirror snapshot.

A current mirror snapshot is only accepted as a reproducible historical candidate
if every archived row matches, including source metadata and exact proof.
"""
from __future__ import annotations
import argparse
import collections
import hashlib
import json
from pathlib import Path

from src import corpus_quality as q, stages
from src.adapters.hol import HolAdapter
from src.registry import get_dataset

MIRRORS = {"hol4": "phanerozoic/HOL4", "hol-light": "phanerozoic/HOL-Light"}


def canonical(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def replay_rows(raw_rows, entry):
    adapter = HolAdapter(entry)
    seen = set()
    kept = collections.Counter()
    counts = collections.Counter()
    for raw in raw_rows:
        counts["raw"] += 1
        row = adapter._map(raw)
        proof = bool(row["proof"])
        counts["raw_nonblank_proof"] += proof
        row = next(stages.normalize(iter([row]), {}, {"identity_policy": "legacy_v1"}))
        row = next(stages.enrich(iter([row]), {}))
        key = stages._hash(row, ["prover", "statement", "proof"])
        if key in seen:
            counts["dedup_nonblank_proof" if proof else "dedup_no_proof"] += 1
            continue
        seen.add(key)
        if not row["statement"]:
            counts["empty_statement_nonblank_proof" if proof else "empty_statement_no_proof"] += 1
            continue
        if not proof:
            counts["no_proof"] += 1
            continue
        if stages.schema_mod.validate_record(row) + stages._check_proof_stats(row):
            counts["validation_warnings_kept"] += 1
        counts["kept"] += 1
        kept[canonical(row)] += 1
    if counts["raw"] != sum(counts[k] for k in (
            "dedup_nonblank_proof", "dedup_no_proof", "empty_statement_nonblank_proof",
            "empty_statement_no_proof", "no_proof", "kept")):
        raise ValueError("reason totals do not reconcile")
    if counts["raw_nonblank_proof"] != counts["kept"] + counts["dedup_nonblank_proof"] + counts["empty_statement_nonblank_proof"]:
        raise ValueError("proof-bearing rows do not reconcile")
    return kept, dict(counts)


def audit(splits, out):
    from huggingface_hub import HfApi, hf_hub_download
    import pyarrow.parquet as pq
    api = HfApi()
    expected = {d: collections.Counter() for d in MIRRORS}
    source_commits = {d: collections.Counter() for d in MIRRORS}
    for _, p in q.paths(splits):
        for row in q.rows(p):
            d = row["dataset"]
            if d in expected:
                expected[d][canonical(row)] += 1
                source_commits[d][row["source"]["commit"]] += 1
    reports = {}
    for d, repo in MIRRORS.items():
        revision = api.repo_info(repo, repo_type="dataset", revision="main").sha
        files = sorted(p for p in api.list_repo_files(repo, repo_type="dataset", revision=revision)
                       if p.endswith(".parquet"))
        if not files:
            raise ValueError("no source Parquet")
        downloaded = []
        def raw():
            for name in files:
                path = Path(hf_hub_download(repo, name, repo_type="dataset", revision=revision))
                downloaded.append({"file": name, "sha256": q.digest(path)})
                for batch in pq.ParquetFile(path).iter_batches(batch_size=1024):
                    yield from batch.to_pylist()
        actual, counts = replay_rows(raw(), get_dataset(d))
        reports[d] = {"mirror": repo, "mirror_revision": revision, "files": downloaded,
                      "archived_source_commits": dict(source_commits[d]), "counts": counts,
                      "archived_rows": sum(expected[d].values()),
                      "archive_rows_missing": sum((expected[d] - actual).values()),
                      "unexpected_replay_rows": sum((actual - expected[d]).values()),
                      "exact_archive_match": actual == expected[d]}
    result = {"policy": "historical_hol_legacy_v1_replay", "datasets": reports,
              "note": "Current mirror resolved to immutable commit before download. Exact row multiset match demonstrates reproduction, not proof of original download date or native proof compilation."}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("HOL_SOURCE_REPLAY " + json.dumps(result, sort_keys=True), flush=True)
    if not all(r["exact_archive_match"] for r in reports.values()):
        raise RuntimeError("mirror replay does not exactly reproduce archive; do not claim historical version")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits", default=Path("data/splits"), type=Path)
    p.add_argument("--out", default=Path("/tmp/hol-source-replay.json"), type=Path)
    a = p.parse_args()
    audit(a.splits, a.out)
