"""Bind the tracked stats and Parquet inventory to all published P0 split rows."""
from __future__ import annotations
import argparse
import collections
import json
from pathlib import Path
from . import corpus_quality as q


def audit(splits, stats, inventory):
    st, hf = (json.loads(p.read_text()) for p in (stats, inventory))
    rows = collections.Counter()
    licenses = collections.defaultdict(collections.Counter)
    proofs = collections.Counter()
    provers = collections.defaultdict(collections.Counter)
    sources = {d: collections.Counter() for d in ("hol4", "hol-light")}
    split_hashes = {}
    for _, p in q.paths(splits):
        split_hashes[p.name] = q.digest(p)
        for r in q.rows(p):
            d = r["dataset"]
            rows[d] += 1
            licenses[d][r.get("license") or "unknown"] += 1
            proofs[d] += bool(r.get("proof"))
            provers[d][r["prover"]] += 1
            if d in sources:
                s = r["source"]
                sources[d][(s["source_url"], s["commit"])] += 1
    if set(rows) != set(st["datasets"]) or set(rows) != set(hf["splits"]):
        raise ValueError("source sets differ")
    if sum(rows.values()) != st["total_records"] or sum(rows.values()) != hf["total_num_rows"]:
        raise ValueError("archive total mismatch")
    for d, n in rows.items():
        s, h = st["datasets"][d], hf["splits"][d]
        if n != s["records"] or n != h["num_examples"] or dict(licenses[d]) != s["license"] or proofs[d] != s["with_proof"]:
            raise ValueError("archive metadata mismatch: " + d)
        if h.get("parts") and sum(p["num_examples"] for p in h["parts"]) != n:
            raise ValueError("Parquet part count mismatch: " + d)
    result = {"policy": "archive_metadata_binding_v1", "total": sum(rows.values()),
              "stats_sha256": q.digest(stats), "parquet_inventory_sha256": q.digest(inventory),
              "split_sha256": split_hashes, "dataset_counts": dict(rows),
              "prover_counts_by_source": {d: dict(v) for d, v in provers.items()},
              "hol_source_commits": {d: [{"repo": repo, "commit": commit, "records": n}
                                         for (repo, commit), n in sorted(v.items())] for d, v in sources.items()},
              "note": "Matches archive row counts, proof presence, declared license labels and inventory part counts; does not certify external main's data, raw mirror version or license clearance."}
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits", type=Path, default=Path("data/splits"))
    p.add_argument("--stats", type=Path, default=Path("data/stats.json"))
    p.add_argument("--inventory", type=Path, default=Path("data/hf/dataset_info.json"))
    p.add_argument("--receipt", type=Path, default=Path("data/provenance/archive-metadata.json"))
    p.add_argument("--write", action="store_true")
    a = p.parse_args()
    r = audit(a.splits, a.stats, a.inventory)
    if a.write:
        a.receipt.parent.mkdir(parents=True, exist_ok=True)
        a.receipt.write_text(json.dumps(r, indent=2, sort_keys=True) + "\n")
    elif r != json.loads(a.receipt.read_text()):
        raise ValueError("archive metadata receipt changed")
    print(f"Archive metadata bound to {r['total']} P0 rows", flush=True)
