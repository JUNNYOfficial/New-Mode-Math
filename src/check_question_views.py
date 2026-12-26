"""Verify published question shard checksums and row counts."""
import argparse
import gzip
import json
from pathlib import Path

from .corpus_quality import digest, license_state
from .refine_questions import fingerprint, named_declaration


def check(root: Path, refined: bool):
    manifest = json.loads((root / "manifest.json").read_text())
    total = 0
    fingerprints = set()
    for name, info in manifest["shards"].items():
        path = root / name
        if digest(path) != info["sha256"]:
            raise ValueError(f"checksum mismatch: {name}")
        count = 0
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                count += 1
                if refined:
                    if named_declaration(row["statement"]) is None or license_state(row) != "declared":
                        raise ValueError(f"invalid refined question: {row['id']}")
                    key = fingerprint(row)
                    if not key or key in fingerprints:
                        raise ValueError(f"duplicate or empty fingerprint: {row['id']}")
                    fingerprints.add(key)
        if count != info["rows"]:
            raise ValueError(f"row count mismatch: {name}")
        total += count
    expected = manifest.get("rows", manifest.get("counts", {}).get("output"))
    if total != expected:
        raise ValueError("total count mismatch")
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--refined", action="store_true")
    args = parser.parse_args()
    print(check(args.root, args.refined))
