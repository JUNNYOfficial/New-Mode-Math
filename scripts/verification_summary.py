"""Account for each record using verification results, without assuming success."""
from __future__ import annotations

import argparse
import collections
import gzip
import json
from pathlib import Path

from src.processed import collect, iter_lines


def summarize(processed: Path, verification: Path) -> dict:
    results = {}
    native_summary = {}
    for name in ("setmm", "isetmm"):
        native_summary[name] = json.loads((verification / name / "summary.json").read_text())
        with gzip.open(verification / name / "records.jsonl.gz", "rt") as f:
            for line in f:
                row = json.loads(line)
                if row["id"] in results:
                    raise ValueError(f"Duplicate verification result {row['id']}")
                results[row["id"]] = row["status"]
    with gzip.open(verification / "lean-core.jsonl.gz", "rt") as f:
        for line in f:
            row = json.loads(line)
            if row["id"] in results:
                raise ValueError(f"Duplicate verification result {row['id']}")
            results[row["id"]] = row["status"]
    sources = {}
    totals = collections.Counter()
    for name, paths in sorted(collect(processed).items()):
        counts = collections.Counter()
        for line in iter_lines(paths):
            row = json.loads(line)
            id_ = row["id"]
            if id_ in results:
                status = results.pop(id_)
            elif not row.get("proof"):
                status = "no_proof"
            elif name in ("naturalproofs", "proofnet"):
                status = "informal_proof"
            else:
                status = "not_compiled_missing_environment_or_context"
            counts[status] += 1
        sources[name] = {"records": sum(counts.values()), "statuses": dict(sorted(counts.items()))}
        totals.update(counts)
    if results:
        raise ValueError("Verification results contain IDs absent from corpus")
    return {
        "total_records": sum(totals.values()),
        "verified_records": totals["verified"] + totals["verified_core"],
        "statuses": dict(sorted(totals.items())),
        "datasets": sources,
        "metamath": native_summary,
        "lean_core": json.loads((verification / "lean-core-summary.json").read_text()),
        "note": "Only records actually accepted by the native verifier or Lean core count as verified. Core check failures do not imply invalidity in the source project. Informal and missing proofs cannot be compiled as formal proofs."
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed", type=Path, default=Path("data/processed"))
    parser.add_argument("--verification", type=Path, default=Path("data/verification"))
    args = parser.parse_args()
    summary = summarize(args.processed, args.verification)
    (args.verification / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k:summary[k] for k in ("total_records","verified_records","statuses")}, indent=2))


if __name__ == "__main__":
    main()
