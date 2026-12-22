"""Split cleaned data into train/valid/test (deterministic hash-based).

Run: python3 -m src.split

Splits by hashing each record id into a bucket: 0-89 train, 90-94 valid,
95-99 test (90/5/5). Writes data/splits/{train,valid,test}.jsonl.gz.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from contextlib import ExitStack
from tempfile import TemporaryDirectory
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
        for number, line in enumerate(f, 1):
            line = line.strip()
            if line:
                yield number, line


def _bucket(record_id: str) -> int:
    return int(hashlib.md5(record_id.encode("utf-8")).hexdigest(), 16) % 100


def main(argv: list[str] | None = None) -> None:
    sources = _collect(PROCESSED)
    if not sources:
        raise ValueError(f"No JSONL sources in {PROCESSED}")

    SPLITS.mkdir(parents=True, exist_ok=True)
    counts = dict.fromkeys(RATIOS, 0)
    # Finish reading and closing all streams before replacing previous results.
    with TemporaryDirectory(dir=SPLITS) as tmp:
        stage = Path(tmp)
        with ExitStack() as stack:
            writers = {}
            for split in RATIOS:
                raw = stack.enter_context((stage / f"{split}.jsonl.gz").open("wb"))
                writers[split] = stack.enter_context(
                    gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0)
                )

            for path in sources.values():
                for number, line in _iter_lines(path):
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"{path}:{number}: {exc.msg}") from exc
                    record_id = record.get("id") if isinstance(record, dict) else None
                    if not isinstance(record_id, str) or not record_id.strip():
                        raise ValueError(f"{path}:{number}: expected a non-empty string id")
                    b = _bucket(record_id)
                    split = "train" if b < 90 else ("valid" if b < 95 else "test")
                    writers[split].write((line + "\n").encode("utf-8"))
                    counts[split] += 1

        total = sum(counts.values())
        if not total:
            raise ValueError(f"No records in {PROCESSED}")
        meta = {"ratios": RATIOS, "counts": counts, "total": total}
        (stage / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        for filename in [*(f"{s}.jsonl.gz" for s in RATIOS), "meta.json"]:
            (stage / filename).replace(SPLITS / filename)

    for s, c in counts.items():
        print(f"{s}: {c}")
    print(f"total: {total} -> {SPLITS}/")


if __name__ == "__main__":
    main()
