"""Split cleaned data into train/valid/test (deterministic hash-based).

Run: python3 -m src.split

Splits by hashing each record id into a bucket: 0-89 train, 90-94 valid,
95-99 test (90/5/5). Writes data/splits/{train,valid,test}.jsonl.gz.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

PROCESSED = Path("data/processed")
SPLITS = Path("data/splits")

RATIOS = {"train": 90, "valid": 5, "test": 5}


def _collect(processed: Path) -> dict[str, Path]:
    sources: dict[str, Path] = {}
    for p in sorted(processed.glob("*.jsonl*")):
        if not (p.suffix == ".jsonl" or p.name.endswith(".jsonl.gz")):
            continue
        name = p.name[:-len(".jsonl.gz")] if p.name.endswith(".jsonl.gz") else p.stem
        if name not in sources or p.suffix == ".jsonl":
            sources[name] = p
    return sources


def _iter_lines(path: Path):
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield line


def _bucket(record_id: str) -> int:
    return int(hashlib.md5(record_id.encode("utf-8")).hexdigest(), 16) % 100


def main(argv: list[str] | None = None) -> None:
    SPLITS.mkdir(parents=True, exist_ok=True)
    writers = {s: gzip.open(SPLITS / f"{s}.jsonl.gz", "wt", encoding="utf-8") for s in RATIOS}
    counts = {s: 0 for s in RATIOS}

    try:
        for name, path in sorted(_collect(PROCESSED).items()):
            for line in _iter_lines(path):
                record_id = json.loads(line).get("id") or ""
                b = _bucket(record_id)
                split = "train" if b < 90 else ("valid" if b < 95 else "test")
                writers[split].write(line + "\n")
                counts[split] += 1
    finally:
        for w in writers.values():
            w.close()

    meta = {"ratios": RATIOS, "counts": counts, "total": sum(counts.values())}
    (SPLITS / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    for s, c in counts.items():
        print(f"{s}: {c}")
    print(f"total: {sum(counts.values())} -> {SPLITS}/")


if __name__ == "__main__":
    main()
