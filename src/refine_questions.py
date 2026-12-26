"""Build a conservative named-declaration question view without changing v1."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata

from .adapters.lean import mask
from .benchmark import MANIFEST
from .corpus_quality import PARTS, digest, license_state, paths, rows
from .second_pass import write_line

HEADER = re.compile(
    r"^(?:(?:private|protected|nonrec|noncomputable)\s+)*"
    r"(?:theorem|lemma)\s+(?:«[^»]+»|[^\s:(){}\[\]]+)")
TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|[\w\']+|[^\s]')
OPEN = "([{⦃"
CLOSE = ")]}⦄"


def named_declaration(statement: str) -> str | None:
    """Return the declaration name's end offset for a conservative header."""
    code = mask(statement, strings=True).strip()
    match = HEADER.match(code)
    if not match or "⊢" in code or ":=" in code:
        return None
    if re.search(r"\b(?:sorry|admit)\b", code):
        return None
    stack = []
    for index in range(match.end(), len(code)):
        char = code[index]
        if char in OPEN:
            stack.append(char)
        elif char in CLOSE:
            if not stack or OPEN.index(stack.pop()) != CLOSE.index(char):
                return None
        elif char == ":" and not stack:
            if code[index + 1:].strip():
                return match.end()
            return None
    return None


def fingerprint(row: dict) -> str | None:
    if row.get("prover") not in ("lean3", "lean4"):
        return None
    statement = row.get("statement")
    if not isinstance(statement, str):
        return None
    # Preserve string contents while removing comments and declaration names.
    code = unicodedata.normalize("NFC", mask(statement).strip())
    header = HEADER.match(code)
    if header:
        code = code[header.end():].lstrip()
        if code.startswith(":") and not code.startswith(":="):
            code = code[1:]
    elif code.startswith("⊢"):
        code = code[1:]
    else:
        # Contextual goals may contain a turnstile after local hypotheses.
        if "⊢" in code:
            code = code.split("⊢", 1)[1]
    tokens = TOKENS.findall(code)
    if not tokens:
        return None
    return hashlib.sha256(json.dumps(tokens, ensure_ascii=False).encode()).hexdigest()


def build(splits: Path, first_pass: Path, putnam: Path, out: Path, shard_size: int):
    if shard_size < 1 or out.exists():
        raise ValueError("positive shard size and new output directory required")
    manifest = json.loads((first_pass / "manifest.json").read_text())
    source_paths = paths(splits)
    if {part for part, _ in source_paths} != set(range(len(PARTS))):
        raise ValueError("all source partitions are required")
    inputs = {"first_pass_manifest": digest(first_pass / "manifest.json"),
              "putnam": digest(putnam),
              "splits": {path.name: digest(path) for _, path in source_paths}}
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    shards = {}
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        root = Path(temp)
        db = sqlite3.connect(root / "index.sqlite")
        try:
            db.execute("CREATE TABLE blocked (key TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE emitted (key TEXT PRIMARY KEY)")
            def block(row):
                key = fingerprint(row)
                if key:
                    db.execute("INSERT OR IGNORE INTO blocked VALUES (?)", (key,))
            for part, path in source_paths:
                if part != 0:
                    for row in rows(path):
                        block(row)
            for row in rows(putnam):
                block(row)
            for row in json.loads(MANIFEST.read_text()).get("missing_from_cleaned_corpus", []):
                block(row)
            db.commit()
            writer = raw = None
            try:
                for name, info in sorted(manifest["shards"].items()):
                    path = first_pass / name
                    if digest(path) != info["sha256"]:
                        raise ValueError(f"input checksum mismatch: {name}")
                    seen = 0
                    for row in rows(path):
                        seen += 1
                        counts["input"] += 1
                        if named_declaration(row.get("statement") or "") is None:
                            counts["not_named_or_ambiguous"] += 1
                            continue
                        if license_state(row) != "declared":
                            counts["license_needs_review"] += 1
                            continue
                        key = fingerprint(row)
                        if not key:
                            counts["unfingerprintable"] += 1
                            continue
                        if db.execute("SELECT 1 FROM blocked WHERE key=?", (key,)).fetchone():
                            counts["evaluation_overlap"] += 1
                            continue
                        if not db.execute("INSERT OR IGNORE INTO emitted VALUES (?)", (key,)).rowcount:
                            counts["duplicate"] += 1
                            continue
                        if counts["output"] % shard_size == 0:
                            if writer:
                                writer.close()
                                raw.close()
                            name_out = f"train-{len(shards):03}.jsonl.gz"
                            raw = (root / name_out).open("wb")
                            zipped = gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0)
                            writer = io.TextIOWrapper(zipped, encoding="utf-8")
                            shards[name_out] = {"rows": 0}
                        write_line(writer, row)
                        shards[name_out]["rows"] += 1
                        counts["output"] += 1
                    if seen != info["rows"]:
                        raise ValueError(f"input row count mismatch: {name}")
            finally:
                if writer:
                    writer.close()
                    raw.close()
            db.commit()
        finally:
            db.close()
            (root / "index.sqlite").unlink(missing_ok=True)
        for name in shards:
            shards[name]["sha256"] = digest(root / name)
        report = {"policy": "named_lean_declared_license_v2", "partition": "train",
                  "inputs": inputs, "counts": dict(counts), "shards": shards,
                  "limitations": ["Declared license labels require source review",
                                  "Named declarations may require local imports and context",
                                  "No native proof replay or semantic leakage guarantee"]}
        (root / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
        root.rename(out)
        # TemporaryDirectory tolerates the moved directory on cleanup.
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("splits", "first-pass", "putnam", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--shard-size", type=int, default=10000)
    args = parser.parse_args()
    build(args.splits, args.first_pass, args.putnam, args.out, args.shard_size)
