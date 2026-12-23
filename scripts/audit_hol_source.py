"""Replay the historical HOL adapter/dedup/filter against a pinned mirror snapshot.

A pinned snapshot is accepted only if every archived row matches after applying
the documented historical statement whitespace normalization; exact verbatim
comparison is also reported independently.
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
# These are observed candidate mirror commits from the first replay, not a
# claim that they are the original historical downloads.
CANDIDATE_REVISIONS = {"hol4": "14c9a6bfe42ce57fdb7190ce41e7c171925b1780",
                       "hol-light": "0130160f71456413fd6caf320055721cafbd6682"}


def canonical(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def field_signatures(row):
    return {k: hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False,
                                         separators=(",", ":")).encode()).hexdigest()
            for k, v in row.items()}


def replay_rows(raw_rows, entry, observe=None):
    adapter = HolAdapter(dict(entry, include_deps=False))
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
        if observe:
            observe(row)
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
    expected_fields = {d: {} for d in MIRRORS}
    for _, p in q.paths(splits):
        for row in q.rows(p):
            d = row["dataset"]
            if d in expected:
                expected[d][canonical(row)] += 1
                if row["id"] in expected_fields[d]:
                    raise ValueError("duplicate archived ID")
                expected_fields[d][row["id"]] = field_signatures(row)
                source_commits[d][row["source"]["commit"]] += 1
    reports = {}
    for d, repo in MIRRORS.items():
        revision = CANDIDATE_REVISIONS[d]
        if api.repo_info(repo, repo_type="dataset", revision=revision).sha != revision:
            raise ValueError("candidate revision mismatch")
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
        observed_ids = set()
        differences = collections.Counter()
        field_examples = {}
        archived_replay = collections.Counter()
        def observe(row):
            # The original historical cleaner folded whitespace in statements
            # before enrichment. Reproduce this transformation explicitly for
            # HOL only, not for future v2 cleaning.
            legacy = dict(row, statement=stages._norm(row["statement"]))
            legacy = next(stages.enrich(iter([legacy]), {}))
            archived_replay[canonical(legacy)] += 1
            id_ = row["id"]
            if id_ in observed_ids:
                raise ValueError("duplicate replay ID")
            observed_ids.add(id_)
            if id_ not in expected_fields[d]:
                return
            a, b = expected_fields[d][id_], field_signatures(row)
            for k in a.keys() | b.keys():
                if a.get(k) != b.get(k):
                    differences[k] += 1
                    field_examples.setdefault(k, id_)
        actual, counts = replay_rows(raw(), get_dataset(d), observe)
        reports[d] = {"mirror": repo, "mirror_revision": revision, "files": downloaded,
                      "archived_source_commits": dict(source_commits[d]), "counts": counts,
                      "archived_rows": sum(expected[d].values()),
                      "archive_rows_missing": sum((expected[d] - actual).values()),
                      "unexpected_replay_rows": sum((actual - expected[d]).values()),
                      "exact_archive_match": actual == expected[d],
                      "historical_statement_normalization": "collapse whitespace to single space and strip",
                      "historical_archive_match": archived_replay == expected[d],
                      "historical_archive_rows_missing": sum((expected[d] - archived_replay).values()),
                      "historical_unexpected_replay_rows": sum((archived_replay - expected[d]).values()),
                      "missing_ids": len(expected_fields[d].keys() - observed_ids),
                      "unexpected_ids": len(observed_ids - expected_fields[d].keys()),
                      "field_differences_on_matching_ids": dict(differences),
                      "example_id_by_differing_field": field_examples}
    result = {"policy": "historical_hol_archive_replay_v2", "datasets": reports,
              "note": "Candidate mirror commits pinned before download. Raw adapter output and historical whitespace-normalized archive replay are compared independently. A full archive match demonstrates reproduction, not proof of original download date, semantic equivalence or native proof compilation."}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("HOL_SOURCE_REPLAY " + json.dumps(result, sort_keys=True), flush=True)
    if not all(r["historical_archive_match"] for r in reports.values()):
        raise RuntimeError("mirror replay does not exactly reproduce archive; do not claim historical version")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits", default=Path("data/splits"), type=Path)
    p.add_argument("--out", default=Path("/tmp/hol-source-replay.json"), type=Path)
    a = p.parse_args()
    audit(a.splits, a.out)
