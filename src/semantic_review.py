"""Review cosine-similar records using supplied embeddings. Never remove rows."""
import argparse
import json
from pathlib import Path
import numpy as np


def candidates(rows, threshold=0.95, top_k=10, block_size=128, cross_partition=False):
    if not 0 < threshold <= 1 or top_k < 1 or block_size < 1:
        raise ValueError("invalid threshold, top_k or block_size")
    if not rows:
        return
    ids = [r["id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate record IDs")
    x = np.asarray([r["embedding"] for r in rows], dtype=np.float64)
    if x.ndim != 2 or not x.shape[1] or not np.isfinite(x).all():
        raise ValueError("invalid embedding matrix")
    norms = np.linalg.norm(x, axis=1)
    if not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("invalid embedding norm")
    x = x / norms[:, None]
    for start in range(0, len(rows), block_size):
        scores = x[start:start + block_size] @ x.T
        for offset, values in enumerate(scores):
            i = start + offset
            eligible = [j for j in range(i + 1, len(rows))
                        if values[j] >= threshold and
                        (not cross_partition or rows[i].get("partition") != rows[j].get("partition"))]
            eligible.sort(key=lambda j: (-float(values[j]), ids[j]))
            for j in eligible[:top_k]:
                yield {"left_id": ids[i], "right_id": ids[j],
                       "left_partition": rows[i].get("partition"),
                       "right_partition": rows[j].get("partition"),
                       "cosine": float(values[j]), "status": "unverified_embedding_candidate"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--model-id", required=True, help="Embedding model and revision identifier")
    p.add_argument("--threshold", type=float, default=0.95)
    p.add_argument("--top-k", type=int, default=10)
    p.add_argument("--block-size", type=int, default=128)
    p.add_argument("--cross-partition", action="store_true")
    a = p.parse_args()
    if a.input.resolve() == a.output.resolve():
        p.error("input and output must differ")
    rows = [json.loads(line) for line in a.input.open(encoding="utf-8")]
    if a.cross_partition and any(not r.get("partition") for r in rows):
        p.error("cross-partition review requires partition for every record")
    count = 0
    with a.output.open("w", encoding="utf-8") as f:
        for pair in candidates(rows, a.threshold, a.top_k, a.block_size, a.cross_partition):
            f.write(json.dumps({**pair, "embedding_model": a.model_id}) + "\n")
            count += 1
    print(json.dumps({"records": len(rows), "review_pairs": count, "automatic_drops": 0}))


if __name__ == "__main__":
    main()
