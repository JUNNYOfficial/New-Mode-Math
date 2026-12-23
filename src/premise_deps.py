"""Build a partition-scoped direct premise sidecar for P4 Metamath.

Uses the existing native-verified graph, not string mentions. The labels
include direct axioms and theorems, exclude local floating/essential
hypotheses, and are scoped to each source database. Never changes P4.
"""
from __future__ import annotations
import argparse
import collections
import gzip
import hashlib
import json
from pathlib import Path

from . import corpus_quality as q


def match_graph_row(row, nodes, proof):
    target = nodes[proof["node"]]
    if (proof["id"] != row["id"] or target["kind"] != "$p" or target["label"] != row["theorem_name"]
            or target["statement"] != row["statement"]
            or proof["proof_sha256"] != hashlib.sha256(row["proof"].encode()).hexdigest()):
        raise ValueError("proof graph does not match target: " + row["id"])
    labels = []
    for index, _ in proof["assertions"]:
        if index >= proof["node"] or index < 0 or nodes[index]["kind"] not in ("$a", "$p"):
            raise ValueError("invalid direct assertion")
        labels.append(nodes[index]["label"])
    if len(set(labels)) != len(labels):
        raise ValueError("duplicate direct assertion labels")
    return {"id": row["id"], "dataset": row["dataset"], "deps": sorted(labels),
            "deps_status": "native_verified_graph"}


def build(p4, graph, out, partitions):
    if out.exists():
        raise FileExistsError("refusing to overwrite " + str(out))
    sm = json.loads((p4 / "summary.json").read_text())
    gm = json.loads((graph / "summary.json").read_text())
    if q.digest(graph / "summary.json") != sm["graph_summary_sha256"]:
        raise ValueError("P4 graph manifest mismatch")
    out.mkdir(parents=True)
    tables = {}
    for dataset, meta in gm["datasets"].items():
        np, gp = graph / (dataset + "-nodes.jsonl.gz"), graph / (dataset + "-graph.jsonl.gz")
        if q.digest(np) != meta["nodes_sha256"] or q.digest(gp) != meta["graph_sha256"]:
            raise ValueError("graph artifact hash mismatch")
        nodes = list(q.rows(np))
        if any(n["node"] != i for i, n in enumerate(nodes)):
            raise ValueError("invalid graph node order")
        proofs = {r["id"]: r for r in q.rows(gp)}
        if len(proofs) != meta["counts"]["records"]:
            raise ValueError("graph ID mismatch")
        tables[dataset] = nodes, proofs
    reports = {}
    for part in partitions:
        result = out / (part + "-deps.jsonl.gz")
        counts = collections.Counter()
        content_hash = hashlib.sha256()
        seen = set()
        with result.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
            for v in sm["files"][part]:
                path = p4 / v["file"]
                if q.digest(path) != v["sha256"]:
                    raise ValueError("P4 shard hash mismatch")
                for row in q.rows(path):
                    if row["id"] in seen or row["p4_partition"] != part:
                        raise ValueError("partition or ID mismatch")
                    seen.add(row["id"])
                    nodes, proofs = tables[row["dataset"]]
                    sidecar = match_graph_row(row, nodes, proofs[row["id"]])
                    line = (json.dumps(sidecar, ensure_ascii=False, sort_keys=True) + "\n").encode()
                    f.write(line)
                    content_hash.update(line)
                    counts["rows"] += 1
                    counts["direct_assertions"] += len(sidecar["deps"])
                    counts["empty_deps"] += not sidecar["deps"]
        if counts["rows"] != sm["published_counts"][part]:
            raise ValueError("partition coverage mismatch")
        reports[part] = dict(counts, file=result.name, sha256=q.digest(result), content_sha256=content_hash.hexdigest())
    receipt = {"policy": "p4_direct_assertion_sidecar_v1", "partitions": reports,
               "p4_summary_sha256": q.digest(p4 / "summary.json"),
               "graph_summary_sha256": q.digest(graph / "summary.json"),
               "source_blob_sha": {d: m["source_blob_sha"] for d, m in gm["datasets"].items()},
               "note": "Direct assertion labels, local to each database. Axioms/theorems included; hypotheses excluded. Empty deps does not imply proof independence. Keep evaluation sidecars separate; not new evaluation data."}
    (out / "summary.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps(receipt, indent=2))
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--p4", type=Path, default=Path("data/p4"))
    p.add_argument("--graph", type=Path, default=Path("data/graph"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--partition", action="append", choices=("train", "validation", "test"), required=True)
    p.add_argument("--check-receipt", type=Path, help="Compare canonical content hashes and counts to a receipt")
    a = p.parse_args()
    if len(set(a.partition)) != len(a.partition):
        p.error("duplicate partition")
    actual = build(a.p4, a.graph, a.out, a.partition)
    if a.check_receipt:
        expected = json.loads(a.check_receipt.read_text())
        for item in (actual, expected):
            for part in item["partitions"].values():
                part.pop("sha256")  # compressed bytes may vary with zlib
        if actual != expected:
            raise ValueError("premise receipt mismatch")
