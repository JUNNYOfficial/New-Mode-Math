"""Audit the complete split policy against the processed corpus."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from . import benchmark, split
from .processed import collect, iter_lines


def _hash(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def audit(processed: Path, splits: Path) -> dict:
    sources = collect(processed)
    index = benchmark.benchmark_index(sources)
    original = set()
    for paths in sources.values():
        for line in iter_lines(paths):
            key = _hash(json.loads(line)["id"])
            if key in original:
                raise ValueError("Duplicate corpus ID")
            original.add(key)
    groups = {}
    counts = Counter()
    meta = json.loads((splits / "meta.json").read_text())
    for path in sorted(splits.glob("*.jsonl.gz")):
        name = path.name.split(".")[0].split("-")[0]
        for line in iter_lines([path]):
            row = json.loads(line)
            expected, reason = split.partition(row, index)
            if expected != name or (reason and row.get("quarantine_reason") != reason):
                raise ValueError(f"Unexpected partition for {row['id']}: {name} != {expected}")
            key = _hash(row["id"])
            if key not in original:
                raise ValueError(f"Unexpected or duplicate ID: {row['id']}")
            original.remove(key)
            if name in split.RATIOS:
                group = _hash(benchmark.group_key(row))
                if groups.setdefault(group, name) != name:
                    raise ValueError(f"Group overlap: {row['id']}")
            counts[name] += 1
    if original or any(counts[name] != count for name, count in meta["counts"].items()):
        raise ValueError("Incomplete coverage or counts mismatch")
    return {"total": sum(counts.values()), "counts": dict(counts),
            "cross_train_valid_test_exact_group_overlap": 0,
            "benchmark_text_overlap_in_train_valid_test": 0,
            "all_rows_accounted_for": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed", type=Path, default=split.PROCESSED)
    parser.add_argument("--splits", type=Path, default=split.SPLITS)
    args = parser.parse_args()
    print(json.dumps(audit(args.processed, args.splits), indent=2))


if __name__ == "__main__":
    main()
