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


def main(argv: list[str] | None = None) -> None:
    targets = [d for d in load_datasets() if d.get("raw_path")]

    for d in targets:
        name = d["name"]
        print(f"=== {name} ===")
        result = download_mod.download([name], RAW_ROOT)[name]
        print(f"  download: {result['status']} {result['detail']}")

        raw = RAW_ROOT / name / d["raw_path"]
        out = PROCESSED / f"{name}.jsonl"
        options = {"require_proof": not d.get("no_require_proof", False), "identity_policy": "legacy_hol_archive" if name in ("hol4", "hol-light") else "legacy_v1"}
        stats = pipeline.clean(d, raw, out, options=options)
        if stats["output.records"] > 0:
            for shard in PROCESSED.glob(f"{name}.jsonl.part[0-9][0-9][0-9][0-9].gz"):
                shard.unlink()
        invalid = stats.get("validate.invalid", "n/a")
        print(f"  clean: records={stats['output.records']} invalid={invalid}")

    _gzip_jsonl()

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
