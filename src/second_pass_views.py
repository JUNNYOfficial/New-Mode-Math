"""Materialize structural views and training questions from a bound audit."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
import hashlib
import json
import re
from pathlib import Path
import sqlite3

from .adapters.lean import mask
from .benchmark import benchmark_key
from .corpus_quality import digest, rows
from .second_pass import write_line


def key(row):
    return hashlib.sha256(json.dumps(benchmark_key(row), ensure_ascii=False).encode()).hexdigest()


def paired(source, audit):
    from itertools import zip_longest
    for row, decision in zip_longest(rows(source), rows(audit)):
        if row is None or decision is None or row["id"] != decision["id"]:
            raise ValueError("audit does not match source order")
        yield row, decision


def materialize(splits: Path, audit: Path, putnam: Path, out: Path):
    manifest = json.loads((audit / "summary.json").read_text())
    out.mkdir(parents=True, exist_ok=False)
    sources = manifest["sources"]
    counts = Counter()
    db_path = out / "index.sqlite"
    db = sqlite3.connect(db_path)
    db.execute("CREATE TABLE blocked (key TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE emitted (key TEXT PRIMARY KEY)")
    try:
        for row in rows(putnam):
            db.execute("INSERT OR IGNORE INTO blocked VALUES (?)", (key(row),))
        for name, info in sources.items():
            source = splits / name
            sidecar = audit / (name + ".audit.jsonl.gz")
            if digest(source) != info["source_sha256"] or digest(sidecar) != info["audit_sha256"]:
                raise ValueError("source or audit checksum mismatch")
            if info["partition"] != "train":
                for row in rows(source):
                    db.execute("INSERT OR IGNORE INTO blocked VALUES (?)", (key(row),))
        db.commit()
        writers = {}
        with ExitStack() as stack:
            questions = stack.enter_context(gzip.open(out / "train-questions.jsonl.gz", "wt", encoding="utf-8"))
            for name, info in sorted(sources.items()):
                source = splits / name
                sidecar = audit / (name + ".audit.jsonl.gz")
                partition = info["partition"]
                for row, decision in paired(source, sidecar):
                    state = decision["statement_status"]
                    # Keep all original records in their original partition and structural class.
                    destination = out / (partition + "-" + state + ".jsonl.gz")
                    if destination not in writers:
                        writers[destination] = stack.enter_context(gzip.open(destination, "wt", encoding="utf-8"))
                    write_line(writers[destination], row)
                    counts[partition + ":" + state] += 1
                    if partition != "train" or state != "complete_structure":
                        continue
                    if row["prover"] not in ("lean3", "lean4") or decision["proof_status"] != "present_unverified":
                        continue
                    if re.search(r"\b(?:sorry|admit)\b", mask(row["proof"], strings=True)):
                        counts["questions:placeholder"] += 1
                        continue
                    fingerprint = key(row)
                    if db.execute("SELECT 1 FROM blocked WHERE key=?", (fingerprint,)).fetchone():
                        counts["questions:blocked_overlap"] += 1
                        continue
                    inserted = db.execute("INSERT OR IGNORE INTO emitted VALUES (?)", (fingerprint,)).rowcount
                    if not inserted:
                        counts["questions:duplicate"] += 1
                        continue
                    write_line(questions, {"id": row["id"], "statement": row["statement"],
                               "prover": row["prover"], "imports": row.get("imports", []),
                               "dataset": row["dataset"], "source": row.get("source"),
                               "license": row.get("license"), "proof_status": "present_unverified"})
                    counts["questions:train"] += 1
                db.commit()
    finally:
        db.close()
        db_path.unlink(missing_ok=True)
    (out / "summary.json").write_text(json.dumps(dict(counts), indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("splits", "audit", "putnam", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    materialize(args.splits, args.audit, args.putnam, args.out)
