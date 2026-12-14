"""Generate a summary statistics file (data/stats.json) from cleaned data.

Run: python3 -m src.stats
"""

from __future__ import annotations

import gzip
import json
import statistics
from pathlib import Path

PROCESSED = Path("data/processed")
OUT = Path("data/stats.json")


def _iter(path: Path):
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def _collect(processed: Path) -> dict[str, Path]:
    sources: dict[str, Path] = {}
    for p in sorted(processed.glob("*.jsonl*")):
        if not (p.suffix == ".jsonl" or p.name.endswith(".jsonl.gz")):
            continue
        name = p.name[:-len(".jsonl.gz")] if p.name.endswith(".jsonl.gz") else p.stem
        if name not in sources or p.suffix == ".jsonl":
            sources[name] = p
    return sources


def _median(values: list[int]) -> float:
    return statistics.median(values) if values else 0.0


def main(argv: list[str] | None = None) -> None:
    datasets: dict[str, dict] = {}
    total = 0

    for name, path in sorted(_collect(PROCESSED).items()):
        fields: dict[str, int] = {}
        licenses: dict[str, int] = {}
        records = 0
        with_proof = 0
        lens: list[int] = []
        steps: list[int] = []
        prover = dataset = None

        for r in _iter(path):
            records += 1
            prover = prover or r.get("prover")
            dataset = dataset or r.get("dataset")
            fields[r.get("field", "?")] = fields.get(r.get("field", "?"), 0) + 1
            licenses[r.get("license", "?")] = licenses.get(r.get("license", "?"), 0) + 1
            if r.get("proof"):
                with_proof += 1
            lens.append(r.get("proof_len", 0))
            steps.append(r.get("num_steps", 0))

        total += records
        datasets[name] = {
            "prover": prover,
            "dataset": dataset,
            "records": records,
            "with_proof": with_proof,
            "field": dict(sorted(fields.items(), key=lambda kv: -kv[1])),
            "license": dict(sorted(licenses.items(), key=lambda kv: -kv[1])),
            "proof_len": {"min": min(lens), "median": _median(lens), "max": max(lens)},
            "num_steps": {"min": min(steps), "median": _median(steps), "max": max(steps)},
        }

    result = {"total_records": total, "datasets": datasets}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {OUT} ({total} records across {len(datasets)} datasets)")


if __name__ == "__main__":
    main()
