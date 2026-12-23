"""Split cleaned data into train/valid/test (deterministic hash-based).

Run: python3 -m src.split

Splits by hashing each prover/statement group into a bucket: 0-89 train, 90-94 valid,
95-99 test (90/5/5). Writes data/splits/{train,valid,test}.jsonl.gz.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

from .processed import collect, iter_lines

PROCESSED = Path("data/processed")
SPLITS = Path("data/splits")

RATIOS = {"train": 90, "valid": 5, "test": 5}


def _bucket(group_key: str) -> int:
    return int(hashlib.md5(group_key.encode("utf-8")).hexdigest(), 16) % 100


def main(argv: list[str] | None = None) -> None:
    sources = collect(PROCESSED)
    SPLITS.mkdir(parents=True, exist_ok=True)
    writers = {s: gzip.open(SPLITS / f"{s}.jsonl.gz", "wt", encoding="utf-8") for s in RATIOS}
    counts = {s: 0 for s in RATIOS}

    try:
        for name, paths in sorted(sources.items()):
            for line in iter_lines(paths):
                record = json.loads(line)
                prover = record.get("prover")
                statement = record.get("statement")
                if not all(isinstance(v, str) and v.strip() for v in (prover, statement)):
                    raise ValueError(f"{name}: missing prover or statement")
                group_key = json.dumps([prover.strip(), " ".join(statement.split())])
                b = _bucket(group_key)
                split = "train" if b < 90 else ("valid" if b < 95 else "test")
                writers[split].write(line + "\n")
                counts[split] += 1
    finally:
        for w in writers.values():
            w.close()

    meta = {"group_by": "prover_statement_v1", "ratios": RATIOS, "counts": counts, "total": sum(counts.values())}
    (SPLITS / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    for s, c in counts.items():
        print(f"{s}: {c}")
    print(f"total: {sum(counts.values())} -> {SPLITS}/")


if __name__ == "__main__":
    main()
