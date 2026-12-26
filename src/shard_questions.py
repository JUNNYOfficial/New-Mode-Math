"""Shard a generated training question view with a checksum manifest."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path


def shard(source: Path, out: Path, size: int):
    if size < 1:
        raise ValueError("shard size must be positive")
    out.mkdir(parents=True, exist_ok=False)
    counts = {}
    with gzip.open(source, "rt", encoding="utf-8") as stream:
        from itertools import islice
        while True:
            lines = list(islice(stream, size))
            if not lines:
                break
            path = out / f"train-{len(counts):03}.jsonl.gz"
            with path.open("wb") as raw:
                with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
                    with io.TextIOWrapper(zipped, encoding="utf-8") as writer:
                        writer.writelines(lines)
            counts[path.name] = {"rows": len(lines),
                                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    manifest = {"partition": "train", "rows": sum(x["rows"] for x in counts.values()),
                "shards": counts, "proof_verification": "unverified",
                "source": "structural second pass; exact normalized overlap excluded"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--size", type=int, default=10000)
    args = parser.parse_args()
    shard(args.source, args.out, args.size)
