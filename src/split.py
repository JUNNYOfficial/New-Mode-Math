"""Split cleaned data into train/valid/test (deterministic hash-based).

Run: python3 -m src.split

Splits by hashing each prover/statement group into a bucket: 0-89 train, 90-94 valid,
95-99 test (90/5/5). Writes data/splits/{train-NNN,valid,test}.jsonl.gz.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from tempfile import TemporaryDirectory
from pathlib import Path

from .processed import collect, iter_lines

PROCESSED = Path("data/processed")
SPLITS = Path("data/splits")

TRAIN_ROWS = 100_000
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
        last_part = _write(sources, root)
        for path in root.iterdir():
            path.replace(SPLITS / path.name)
        for path in SPLITS.glob("train-[0-9][0-9][0-9].jsonl.gz"):
            if int(path.name[6:9]) > last_part:
                path.unlink()
        (SPLITS / "train.jsonl.gz").unlink(missing_ok=True)


def _write(sources, root: Path) -> int:
    writers = {s: gzip.open(root / f"{s}.jsonl.gz", "wt", encoding="utf-8")
               for s in ("valid", "test")}
    part = 0
    writers["train"] = gzip.open(root / "train-000.jsonl.gz", "wt", encoding="utf-8", compresslevel=6)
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
                if split == "train" and counts[split] and counts[split] % TRAIN_ROWS == 0:
                    writers["train"].close()
                    part += 1
                    writers["train"] = gzip.open(root / f"train-{part:03d}.jsonl.gz", "wt",
                                                 encoding="utf-8", compresslevel=6)
                writers[split].write(line + "\n")
                counts[split] += 1
    finally:
        for w in writers.values():
            w.close()

    meta = {"group_by": "prover_statement_v1", "ratios": RATIOS, "counts": counts, "total": sum(counts.values())}
    (root / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    for s, c in counts.items():
        print(f"{s}: {c}")
    print(f"total: {sum(counts.values())} -> {SPLITS}/")
    return part


if __name__ == "__main__":
    main()
