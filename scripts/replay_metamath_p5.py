"""Re-run every archived Metamath proof using the pinned original databases."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from src import corpus_quality as q
from src.verify_metamath import verify, git_blob_sha
from src.p5 import dump, require


def replay(splits, prior, setmm, isetmm, executable, out):
    out.mkdir(parents=True, exist_ok=False)
    sources = {"setmm": setmm, "isetmm": isetmm}
    old = {d: json.loads((prior / d / "summary.json").read_text()) for d in sources}
    for d, path in sources.items():
        require(git_blob_sha(path) == old[d]["source_blob_sha"], "source mismatch: " + d)
    with gzip.open(out / "setmm.jsonl.gz", "wt") as a, gzip.open(out / "isetmm.jsonl.gz", "wt") as b:
        for _, path in q.paths(splits):
            for row in q.rows(path):
                if row["dataset"] in sources:
                    (a if row["dataset"] == "setmm" else b).write(
                        json.dumps(row, ensure_ascii=False) + "\n")
    reports = {}
    for d, source in sources.items():
        r = verify(source, [out / (d + ".jsonl.gz")], out / d, executable,
                   old[d]["source_blob_sha"])
        expected = {x["id"] for x in q.rows(prior / d / "records.jsonl.gz") if x["status"] == "verified"}
        actual = {x["id"] for x in q.rows(out / d / "records.jsonl.gz") if x["status"] == "verified"}
        require(r["database_verified"] and r["total"] == len(actual) == len(expected)
                and actual == expected, "native proof coverage changed: " + d)
        reports[d] = dict(r, verified_id_sha256=hashlib.sha256(
            ("\n".join(sorted(actual)) + "\n").encode()).hexdigest(),
            log_sha256=q.digest(out / d / "metamath.log"))
    receipt = {"policy": "p5_native_replay_v1", "datasets": reports,
               "split_sha256": {p.name: q.digest(p) for _, p in q.paths(splits)}}
    dump(out / "native-replay.json", receipt)
    print(json.dumps(receipt, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("splits", "prior", "setmm", "isetmm", "out"):
        p.add_argument("--" + n, type=Path, required=True)
    p.add_argument("--metamath", default="metamath")
    a = p.parse_args()
    replay(a.splits, a.prior, a.setmm, a.isetmm, a.metamath, a.out)
