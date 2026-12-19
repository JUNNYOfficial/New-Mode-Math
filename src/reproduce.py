"""One-command reproduction: download -> clean -> gzip -> stats -> export-hf -> split.

Run: python3 -m src reproduce
"""

from __future__ import annotations

import gzip
from pathlib import Path

from . import download as download_mod
from . import pipeline
from .registry import load_datasets

RAW_ROOT = Path("data/raw")
PROCESSED = Path("data/processed")


def _gzip_jsonl() -> None:
    for p in sorted(PROCESSED.glob("*.jsonl")):
        with open(p, "rb") as fin, gzip.open(f"{p}.gz", "wb") as fout:
            fout.write(fin.read())
    print("gzip done")


def _near_dedup_all(processed: Path = PROCESSED, threshold: float = 0.8) -> None:
    from .near_dedup import dedup_near

    inputs = [p for p in sorted(processed.glob("*.jsonl.gz")) if p.name != "near_dedup.jsonl.gz"]
    result = dedup_near(inputs, processed / "near_dedup.jsonl.gz", threshold)
    print(f"  near-dedup: {result}")


def main(argv: list[str] | None = None, near_dedup: bool = False) -> None:
    targets = [d for d in load_datasets() if d.get("raw_path")]

    for d in targets:
        name = d["name"]
        print(f"=== {name} ===")
        result = download_mod.download([name], RAW_ROOT)[name]
        print(f"  download: {result['status']} {result['detail']}")

        raw = RAW_ROOT / name / d["raw_path"]
        out = PROCESSED / f"{name}.jsonl"
        options = {"require_proof": not d.get("no_require_proof", False)}
        stats = pipeline.clean(d, raw, out, options=options)
        invalid = stats.get("validate.invalid", "n/a")
        print(f"  clean: records={stats['output.records']} invalid={invalid}")

    _gzip_jsonl()

    if near_dedup:
        print("=== near-dedup ===")
        _near_dedup_all()

    from . import export_hf as export_mod
    from . import split as split_mod
    from . import stats as stats_mod

    print("=== stats ===")
    stats_mod.main()
    print("=== export-hf ===")
    export_mod.main()
    print("=== split ===")
    split_mod.main()


if __name__ == "__main__":
    main()
