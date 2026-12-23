"""Non-destructive, deterministic textual similarity review.

A hit is not mathematical equivalence. Output retains every original row;
candidate pairs go to a sidecar. Token order, case and operators are preserved.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path
from .corpus_quality import TOKEN

NUM_HASH = 128
BANDS = 32
ROWS = NUM_HASH // BANDS
_rng = random.Random(0)
_A = [_rng.getrandbits(32) | 1 for _ in range(NUM_HASH)]
_B = [_rng.getrandbits(32) for _ in range(NUM_HASH)]


def _tokens(text):
    tokens = TOKEN.findall(text or "")
    if len(tokens) < 3:
        return {tuple(tokens)} if tokens else set()
    return set(zip(tokens, tokens[1:], tokens[2:]))


def _minhash(shingles):
    sig = [0xFFFFFFFF] * NUM_HASH
    for token in shingles:
        h = int.from_bytes(hashlib.blake2b(json.dumps(token, ensure_ascii=False).encode(),
                                         digest_size=4).digest(), "big")
        for i in range(NUM_HASH):
            sig[i] = min(sig[i], (_A[i] * h + _B[i]) & 0xFFFFFFFF)
    return sig


def _open(path, mode):
    return (gzip.open if path.name.endswith(".gz") else open)(path, mode, encoding="utf-8")


def _iter_records(path):
    with _open(path, "rt") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def dedup_near(paths, out_path, threshold=0.95, bucket_cap=64):
    """Legacy function name; no rows are dropped, even at Jaccard 1.0."""
    if not 0 < threshold <= 1 or bucket_cap < 2:
        raise ValueError("invalid threshold or bucket cap")
    out_path = Path(out_path)
    sidecar = out_path.with_name(out_path.name + ".matches.jsonl.gz")
    inputs = {Path(p).resolve() for p in paths}
    if out_path.resolve() in inputs or sidecar.resolve() in inputs:
        raise ValueError("refusing to overwrite input")
    if out_path.exists() or sidecar.exists():
        raise FileExistsError("output or candidate sidecar already exists")
    records = [r for p in paths for r in _iter_records(Path(p))]
    features = [_tokens(r.get("statement")) for r in records]
    buckets = defaultdict(list)
    for i, (r, tokens) in enumerate(zip(records, features)):
        if not tokens:
            continue
        sig = _minhash(tokens)
        for band in range(BANDS):
            buckets[(r.get("prover"), band, tuple(sig[band * ROWS:(band + 1) * ROWS]))].append(i)
    pairs = set()
    skipped = 0
    for ids in buckets.values():
        if len(ids) > bucket_cap:
            skipped += 1
            continue
        for a, x in enumerate(ids):
            for y in ids[a + 1:]:
                pairs.add((x, y))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    hits = 0
    with _open(sidecar, "wt") as f:
        for a, b in sorted(pairs):
            x, y = features[a], features[b]
            score = len(x & y) / len(x | y)
            if score >= threshold:
                hits += 1
                f.write(json.dumps({"left_index": a, "right_index": b,
                                    "left_id": records[a].get("id"), "right_id": records[b].get("id"),
                                    "prover": records[a].get("prover"), "jaccard": score,
                                    "status": "unverified_textual_candidate"}, ensure_ascii=False) + "\n")
    with _open(out_path, "wt") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return {"input": len(records), "dropped": 0, "output": len(records),
            "candidates": hits, "threshold": threshold, "skipped_buckets": skipped,
            "matches": str(sidecar), "policy": "non_destructive_textual_review_v2"}


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", action="append", dest="inputs", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--threshold", type=float, default=0.95)
    a = p.parse_args(argv)
    print(json.dumps(dedup_near(a.inputs, a.out, a.threshold), indent=2))


if __name__ == "__main__":
    main()
