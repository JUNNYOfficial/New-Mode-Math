"""Split cleaned data into train/valid/test (deterministic hash-based).

Run: python3 -m src.split

Splits by hashing each prover/statement group into a bucket: 0-89 train, 90-94 valid,
95-99 test (90/5/5) after benchmark and quality quarantine.
Official benchmark partitions and quarantine are written separately.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections import Counter
from . import benchmark
from .adapters.lean import suspicious_proof
from tempfile import TemporaryDirectory
from pathlib import Path

from .processed import collect, iter_lines

PROCESSED = Path("data/processed")
SPLITS = Path("data/splits")

TRAIN_ROWS = 100_000
QUARANTINE_ROWS = 20_000
RATIOS = {"train": 90, "valid": 5, "test": 5}


def _bucket(group_key: str) -> int:
    return int(hashlib.md5(group_key.encode("utf-8")).hexdigest(), 16) % 100


def main(argv: list[str] | None = None) -> None:
    sources = collect(PROCESSED)
    if not sources:
        raise ValueError("No processed datasets found")
    SPLITS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=SPLITS) as tmp:
        root = Path(tmp)
        last_part, last_quarantine = _write(sources, root)
        for path in root.iterdir():
            path.replace(SPLITS / path.name)
        for path in SPLITS.glob("train-[0-9][0-9][0-9].jsonl.gz"):
            if int(path.name[6:9]) > last_part:
                path.unlink()
        for path in SPLITS.glob("quarantine-[0-9][0-9][0-9].jsonl.gz"):
            if int(path.name[11:14]) > last_quarantine:
                path.unlink()
        (SPLITS / "quarantine.jsonl.gz").unlink(missing_ok=True)
        (SPLITS / "train.jsonl.gz").unlink(missing_ok=True)


EXTRA = ("benchmark_valid", "benchmark_test", "quarantine")
LEAN_LEGACY = frozenset(("mathlib", "mathlib4", "leandojo"))


def partition(row: dict, index) -> tuple[str, str | None]:
    special, reason = benchmark.route(row, index)
    if special:
        return special, reason
    if row.get("dataset") in LEAN_LEGACY and suspicious_proof(row.get("proof")):
        return "quarantine", "suspected_lean_declaration_boundary"
    b = _bucket(benchmark.group_key(row))
    return ("train" if b < 90 else ("valid" if b < 95 else "test")), None


def _write(sources, root: Path) -> tuple[int, int]:
    index = benchmark.benchmark_index(sources)
    writers = {s: gzip.open(root / f"{s}.jsonl.gz", "wt", encoding="utf-8")
               for s in ("valid", "test", "benchmark_valid", "benchmark_test")}
    part = 0
    writers["train"] = gzip.open(root / "train-000.jsonl.gz", "wt", encoding="utf-8", compresslevel=6)
    quarantine_part = 0
    writers["quarantine"] = gzip.open(root / "quarantine-000.jsonl.gz", "wt",
                                       encoding="utf-8", compresslevel=6)
    counts = {s: 0 for s in (*RATIOS, *EXTRA)}
    reasons = Counter()
    by_source = {}

    try:
        for name, paths in sorted(sources.items()):
            for line in iter_lines(paths):
                record = json.loads(line)
                split, reason = partition(record, index)
                if reason:
                    reasons[reason] += 1
                by_source.setdefault(name, Counter())[split] += 1
                if split == "train" and counts[split] and counts[split] % TRAIN_ROWS == 0:
                    writers["train"].close()
                    part += 1
                    writers["train"] = gzip.open(root / f"train-{part:03d}.jsonl.gz", "wt",
                                                 encoding="utf-8", compresslevel=6)
                if split == "quarantine" and counts[split] and counts[split] % QUARANTINE_ROWS == 0:
                    writers["quarantine"].close()
                    quarantine_part += 1
                    writers["quarantine"] = gzip.open(root / f"quarantine-{quarantine_part:03d}.jsonl.gz", "wt",
                                                       encoding="utf-8", compresslevel=6)
                if reason:
                    record = dict(record, quarantine_reason=reason)
                    line = json.dumps(record, ensure_ascii=False)
                writers[split].write(line + "\n")
                counts[split] += 1
    finally:
        for w in writers.values():
            w.close()

    meta = {"policy": "benchmark_isolation_v2", "group_by": "prover_statement_v1",
            "ratios": RATIOS, "counts": counts, "total": sum(counts.values()),
            "training_corpus_total": sum(counts[s] for s in RATIOS),
            "quarantine_reasons": dict(reasons), "datasets": by_source,
            "overlap_method": "exact normalized statement and Lean declaration name removed; no semantic equivalence claim"}
    (root / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    for s, c in counts.items():
        print(f"{s}: {c}")
    print(f"total: {sum(counts.values())} -> {SPLITS}/")
    return part, quarantine_part


if __name__ == "__main__":
    main()
