"""MinHash + LSH near-duplicate detection (semantic-level dedup).

Tokenizes each statement, computes MinHash signatures, buckets them with LSH
bands, and drops records whose Jaccard similarity to an earlier record
exceeds `threshold`. Pure Python; run as `python3 -m src.near_dedup`.
"""

from __future__ import annotations

import gzip
import json
import random
import re
from collections import defaultdict
from pathlib import Path

NUM_HASH = 128
BANDS = 32
ROWS = NUM_HASH // BANDS

_rng = random.Random(0)
_A = [_rng.getrandbits(32) | 1 for _ in range(NUM_HASH)]
_B = [_rng.getrandbits(32) for _ in range(NUM_HASH)]


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _minhash(tokset: set[str]) -> list[int]:
    sig = [0xFFFFFFFF] * NUM_HASH
    for token in tokset:
        h = hash(token) & 0xFFFFFFFF
        for i in range(NUM_HASH):
            v = (_A[i] * h + _B[i]) & 0xFFFFFFFF
            if v < sig[i]:
                sig[i] = v
    return sig


def _estimate_jaccard(a: list[int], b: list[int]) -> float:
    return sum(1 for x, y in zip(a, b) if x == y) / NUM_HASH


def _iter_records(path: Path):
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def dedup_near(paths: list[Path], out_path: Path, threshold: float = 0.8) -> dict:
    records: list[dict] = []
    for p in paths:
        records.extend(_iter_records(p))

    signatures = [_minhash(_tokens(r.get("statement", ""))) for r in records]

    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for idx, sig in enumerate(signatures):
        for band in range(BANDS):
            key = (band, hash(tuple(sig[band * ROWS:(band + 1) * ROWS])))
            buckets[key].append(idx)

    drop: set[int] = set()
    for bucket_idxs in buckets.values():
        bucket_idxs = sorted(set(bucket_idxs))
        for i in range(len(bucket_idxs)):
            a = bucket_idxs[i]
            if a in drop:
                continue
            for j in range(i + 1, len(bucket_idxs)):
                b = bucket_idxs[j]
                if b in drop:
                    continue
                if _estimate_jaccard(signatures[a], signatures[b]) >= threshold:
                    drop.add(b)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if str(out_path).endswith(".gz") else open
    written = 0
    with opener(out_path, "wt", encoding="utf-8") as f:
        for idx, record in enumerate(records):
            if idx not in drop:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                written += 1

    return {"input": len(records), "dropped": len(drop), "output": written}


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="MinHash+LSH near-duplicate dedup")
    parser.add_argument("--input", action="append", dest="inputs", required=True,
                        help="input .jsonl/.jsonl.gz (repeatable)")
    parser.add_argument("--out", required=True, help="output path (.jsonl.gz)")
    parser.add_argument("--threshold", type=float, default=0.8, help="Jaccard threshold")
    args = parser.parse_args(argv)

    paths = [Path(p) for p in args.inputs]
    result = dedup_near(paths, Path(args.out), args.threshold)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
