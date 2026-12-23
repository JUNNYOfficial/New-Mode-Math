"""Verify cleaned Metamath proofs in their original database context.

Replaces the proof tokens of matched $p declarations, preserving all original
statements, hypotheses, disjoint-variable conditions, labels and dependencies.
Requires the native Metamath executable and the exact upstream .mm database.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .processed import collect, iter_lines


def git_blob_sha(path: Path) -> str:
    digest = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def prepare(source: Path, paths: list[Path], output: Path, plain: Path) -> dict[str, str]:
    """Return one ID-to-status entry per corpus row."""
    index = {}
    ids = {}
    seen_ids = set()
    with plain.open("wb") as out:
        for line in iter_lines(paths):
            row = json.loads(line)
            label = row["theorem_name"]
            if row.get("prover") != "metamath" or label in index or row["id"] in seen_ids:
                raise ValueError(f"Unexpected prover or duplicate Metamath label/ID: {label}")
            index[label] = out.tell()
            ids[label] = row["id"]
            seen_ids.add(row["id"])
            out.write((line + "\n").encode())
    source_text = source.read_text(encoding="utf-8")
    tokens = (m for m in re.finditer(r"\$\([\s\S]*?\$\)|\S+", source_text)
              if not m[0].startswith("$("))
    result = {}
    last = 0
    prev = None
    with plain.open("rb") as data, output.open("w", encoding="utf-8") as out:
        for token in tokens:
            if token[0] != "$p":
                prev = token[0]
                continue
            label = prev
            statement = []
            marker = next(tokens)
            while marker[0] != "$=":
                statement.append(marker[0])
                marker = next(tokens)
            theorem_end = next(tokens)
            while theorem_end[0] != "$.":
                theorem_end = next(tokens)
            if label not in index:
                continue
            data.seek(index.pop(label))
            row = json.loads(data.readline())
            if row["statement"].split() != statement:
                result[ids[label]] = "statement_mismatch"
                continue
            proof = (row.get("proof") or "").split()
            if not proof or any("$" in x or x == "?" for x in proof):
                result[ids[label]] = "invalid_or_empty_proof"
                continue
            out.write(source_text[last:marker.end()] + "\n")
            for i in range(0, len(proof), 20):
                out.write("    " + " ".join(proof[i:i+20]) + "\n")
            last = theorem_end.start()
            result[ids[label]] = "included"
        out.write(source_text[last:])
        for label in index:
            result[ids[label]] = "source_label_not_found"
    return result


def verify(source: Path, paths: list[Path], out: Path, executable: str = "metamath",
           source_blob: str | None = None, timeout: int = 1800) -> dict:
    exe = shutil.which(executable)
    if exe is None:
        raise FileNotFoundError(executable)
    exe = str(Path(exe).resolve())
    actual = git_blob_sha(source)
    if source_blob and source_blob != actual:
        raise ValueError("Source Git blob SHA does not match the expected database")
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        root = Path(tmp)
        status = prepare(source, paths, root / "corpus.mm", root / "records.jsonl")
        try:
            run = subprocess.run([exe, "read corpus.mm", "verify proof *", "exit"],
                                 cwd=root, capture_output=True, text=True,
                                 timeout=timeout)
            log = run.stdout + run.stderr
            success = (run.returncode == 0
                       and "All proofs in the database were verified" in log
                       and "?Error" not in log)
            failure = "database_verification_failed"
        except subprocess.TimeoutExpired as exc:
            log = str(exc)
            success = False
            failure = "timeout"
    (out / "metamath.log").write_text(log, encoding="utf-8")
    status = {key: ("verified" if success else failure) if value == "included" else value
              for key, value in status.items()}
    with gzip.open(out / "records.jsonl.gz", "wt", encoding="utf-8") as f:
        for key, value in status.items():
            f.write(json.dumps({"id": key, "status": value}) + "\n")
    summary = {"source_blob_sha": actual, "verification": "native Metamath",
               "verifier_version": log.splitlines()[0] if log else None,
               "database_verified": success, "total": len(status),
               "status_counts": dict(collections.Counter(status.values()))}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=["setmm", "isetmm"], required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--processed", type=Path, default=Path("data/processed"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--source-blob-sha")
    parser.add_argument("--metamath", default="metamath")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    summary = verify(args.source, collect(args.processed)[args.dataset], args.out,
                     args.metamath, args.source_blob_sha, args.timeout)
    print(json.dumps(summary, indent=2))
    return int(summary["status_counts"].get("verified", 0) != summary["total"]
               or not summary["database_verified"] or summary["total"] == 0)


if __name__ == "__main__":
    raise SystemExit(main())
