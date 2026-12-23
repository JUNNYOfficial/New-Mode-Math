"""P5: reproducible verification coverage and conservative structural evaluation.

No compiler result is inferred from source presence, lexical similarity or graph
edges. The evaluation index is a view of P4, not an independent benchmark.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import corpus_quality as q
from .complexity import quantiles
from .metamath_graph import write_jsonl

PARTS = ("train", "validation", "test")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def coverage(splits, verification, extra, registry):
    evidence = {}
    files = {}
    for file, kind in [(verification / d / "records.jsonl.gz", "native_metamath")
                       for d in ("setmm", "isetmm")] + [
                           (verification / "lean-core.jsonl.gz", "lean_core"),
                           (extra / "lean-core-extra.jsonl.gz", "lean_core")]:
        files[str(file.relative_to(verification)) if file.is_relative_to(verification)
              else "p2/" + file.name] = q.digest(file)
        for row in q.rows(file):
            require(row["id"] not in evidence, "duplicate verification ID")
            require(row["status"] in ("verified", "verified_core", "core_check_failed"),
                    "unexpected verification status")
            require((kind == "native_metamath") == (row["status"] == "verified"),
                    "verification status/prover mismatch")
            evidence[row["id"]] = (kind, row["status"])

    config = {d["name"]: d for d in json.loads(registry.read_text())["datasets"]}
    datasets = collections.defaultdict(collections.Counter)
    parts = collections.defaultdict(collections.Counter)
    hashes = {}
    ledger = hashlib.sha256()
    seen = set()
    paths = q.paths(splits)
    require({part for part, _ in paths} == set(range(len(q.PARTS))), "all P0 partitions required")
    for part, path in paths:
        counts = collections.Counter()
        for row in q.rows(path):
            id_, dataset = row["id"], row["dataset"]
            require(id_ not in seen, "duplicate corpus ID")
            seen.add(id_)
            e = evidence.pop(id_, None)
            if e:
                kind, result = e
                require((kind == "native_metamath") == (row["prover"] == "metamath"),
                        "evidence prover mismatch")
                status = kind + "_verified" if result != "core_check_failed" else "core_attempt_failed"
            elif dataset in ("proofnet", "naturalproofs"):
                status = "informal_proof"
            elif not (row.get("proof") or "").strip():
                status = "no_proof"
            else:
                status = "native_replay_pending"
            counts[status] += 1
            datasets[dataset][status] += 1
            parts[q.PARTS[part]][status] += 1
            ledger.update((json.dumps([id_, status], separators=(",", ":")) + "\n").encode())
        hashes[path.name] = {"sha256": q.digest(path), "status_counts": dict(counts)}
    require(not evidence, "verification evidence outside corpus")
    require(len(seen) > 0, "empty corpus")
    projects = {}
    for d, counts in sorted(datasets.items()):
        cfg = config.get(d, {})
        projects[d] = {
            "url": cfg.get("url"),
            "revision": cfg.get("commit") or cfg.get("revision") or cfg.get("release"),
            "status_counts": dict(counts),
            "native_replay_unresolved": counts["native_replay_pending"] + counts["core_attempt_failed"],
        }
    return {"policy": "p5_coverage_v1", "total": len(seen), "ledger_sha256": ledger.hexdigest(),
            "registry_sha256": q.digest(registry), "verification_sha256": files,
            "shards": hashes, "partitions": {k: dict(v) for k, v in parts.items()},
            "datasets": projects,
            "note": "Every P0 record classified; prior native and core results retained separately. "
                    "Core failures are unresolved, not invalid source proofs. Pending records need pinned "
                    "source context and a native replay of the actual extracted statement/proof."}


def shape(nodes, index):
    """Canonical typed variable renaming of conclusion + ordered essential hypotheses.

    Distinct-variable constraints are omitted, so equal keys are review candidates
    only. Constants, typecodes, token order, and repeated-variable identity remain.
    """
    n = nodes[index]
    types = {}
    essential = []
    for j in n["mandatory"]:
        h = nodes[j]
        tokens = h["statement"].split()
        if h["kind"] == "$f":
            require(len(tokens) == 2 and tokens[1] not in types, "invalid floating hypothesis")
            types[tokens[1]] = tokens[0]
        elif h["kind"] == "$e":
            essential.append(tokens)
        else:
            raise ValueError("unexpected mandatory hypothesis")
    names = {}
    def normalized(tokens):
        return [["var", types[t], names.setdefault(t, len(names))] if t in types
                else ["const", t] for t in tokens]
    data = [normalized(n["statement"].split()), [normalized(h) for h in essential]]
    return hashlib.sha256(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def evaluate(p4, graph, out):
    meta = json.loads((p4 / "summary.json").read_text())
    require(q.digest(graph / "summary.json") == meta["graph_summary_sha256"], "graph binding")
    for file, digest in meta["audit_files"].items():
        require(q.digest(p4 / file) == digest, "P4 audit file hash")
    assignments = list(q.rows(p4 / "assignments.jsonl.gz"))
    context = list(q.rows(p4 / "source-context.jsonl.gz"))
    gm = json.loads((graph / "summary.json").read_text())
    shapes, steps = {}, {}
    for d in ("setmm", "isetmm"):
        np, gp = graph / (d + "-nodes.jsonl.gz"), graph / (d + "-graph.jsonl.gz")
        require(q.digest(np) == gm["datasets"][d]["nodes_sha256"] and
                q.digest(gp) == gm["datasets"][d]["graph_sha256"], "graph hash")
        nodes = list(q.rows(np))
        for a in [*assignments, *context]:
            if a["dataset"] == d:
                key = (d, a["node"])
                require(key not in shapes and nodes[key[1]]["kind"] == "$p", "assignment node")
                shapes[key] = shape(nodes, key[1])
        for r in q.rows(gp):
            steps[r["id"]] = r["steps"]
    # Include source context and all P4 targets, even unpublished ones, in
    # earliest-partition collision checks.
    earliest = {}
    for a in [*assignments, *context]:
        key = shapes[a["dataset"], a["node"]]
        rank = PARTS.index(a["partition"])
        earliest[key] = min(earliest.get(key, rank), rank)
    hist = collections.defaultdict(collections.Counter)
    for a in assignments:
        if a["published"] and a["partition"] == "train":
            hist[a["dataset"]][steps[a["id"]]] += 1
    thresholds = {d: quantiles(h) for d, h in hist.items()}
    counts = collections.defaultdict(collections.Counter)
    tiers = collections.defaultdict(collections.Counter)
    chosen = set()
    def records():
        for a in sorted(assignments, key=lambda a: (PARTS.index(a["partition"]), a["id"])):
            if not a["published"] or a["partition"] == "train":
                continue
            part, d, id_ = a["partition"], a["dataset"], a["id"]
            key = shapes[d, a["node"]]
            if earliest[key] < PARTS.index(part):
                counts[part]["earlier_shape_candidate"] += 1
                continue
            if (part, key) in chosen:
                counts[part]["same_split_shape_candidate"] += 1
                continue
            chosen.add((part, key))
            n = steps[id_]
            t = thresholds[d]
            tier = "short" if n <= t["p25"] else "medium" if n <= t["p75"] else "long"
            counts[part]["selected"] += 1
            tiers[part][tier] += 1
            yield {"id": id_, "dataset": d, "partition": part, "shape_sha256": key,
                   "native_proof_steps": n, "length_tier": tier}
    output = out / "evaluation-index.jsonl.gz"
    write_jsonl(output, records())
    return {"policy": "p5_typed_shape_eval_v1", "p4_sha256": q.digest(p4 / "summary.json"),
            "graph_sha256": q.digest(graph / "summary.json"), "thresholds_train_only": thresholds,
            "counts": {k: dict(v) for k, v in counts.items()},
            "tiers": {k: dict(v) for k, v in tiers.items()},
            "index_sha256": q.digest(output),
            "note": "Typed variable renaming of statement and ordered essential hypotheses; "
                    "disjointness conditions and semantic equivalence not checked. Collision groups "
                    "are conservative review candidates, not equivalence proofs. Earlier source context "
                    "included. Difficulty is proof-length proxy only. P4 view, not IID or independent benchmark."}


def build(splits, verification, extra, registry, p4, graph, out):
    out.mkdir(parents=True, exist_ok=False)
    report = coverage(splits, verification, extra, registry)
    pinned = json.loads((p4 / "summary.json").read_text())["split_sha256"]
    require({k: v["sha256"] for k, v in report["shards"].items()} == pinned,
            "P0 shards differ from published P4 inputs")
    dump(out / "coverage.json", report)
    dump(out / "evaluation.json", evaluate(p4, graph, out))


def audit(splits, verification, extra, registry, p4, graph, out):
    with TemporaryDirectory() as temp:
        dest = Path(temp) / "rebuild"
        build(splits, verification, extra, registry, p4, graph, dest)
        require(q.digest(dest / "coverage.json") == q.digest(out / "coverage.json"),
                "P5 coverage mismatch")
        expected = json.loads((dest / "evaluation.json").read_text())
        actual = json.loads((out / "evaluation.json").read_text())
        name = "evaluation-index.jsonl.gz"
        require(actual.pop("index_sha256") == q.digest(out / name), "P5 published index hash")
        expected.pop("index_sha256")
        require(expected == actual, "P5 evaluation summary mismatch")
        # zlib versions may encode the same JSONL differently. Verify the
        # shipped gzip SHA separately, then compare exact decompressed bytes.
        with gzip.open(dest / name, "rb") as a, gzip.open(out / name, "rb") as b:
            require(a.read() == b.read(), "P5 index content mismatch")
    receipt = json.loads((out / "native-replay.json").read_text())
    report = json.loads((out / "coverage.json").read_text())
    require(receipt["split_sha256"] == {k: v["sha256"] for k, v in report["shards"].items()},
            "native replay split binding")
    require(set(receipt["datasets"]) == {"setmm", "isetmm"}, "native replay coverage")
    for d, r in receipt["datasets"].items():
        prior = json.loads((verification / d / "summary.json").read_text())
        require(r["source_blob_sha"] == prior["source_blob_sha"] and r["database_verified"],
                "native replay source binding")
        ids = sorted(x["id"] for x in q.rows(verification / d / "records.jsonl.gz")
                     if x["status"] == "verified")
        require(r["total"] == len(ids) == r["status_counts"]["verified"] and
                r["verified_id_sha256"] == hashlib.sha256(("\n".join(ids) + "\n").encode()).hexdigest(),
                "native replay ID binding")
        log = out / (d + "-native.log")
        require(q.digest(log) == r["log_sha256"] and
                "All proofs in the database were verified" in log.read_text() and
                "?Error" not in log.read_text(), "native replay log")
    print("P5 coverage, native replay receipt and evaluation artifacts audited", flush=True)


def changed_inputs(previous, current):
    """Return a conservative invalidation plan; changed shards are never silently reused."""
    impacts = {}
    for key in ("registry_sha256", "verification_sha256", "shards"):
        a, b = previous[key], current[key]
        if isinstance(a, dict) and isinstance(b, dict):
            impacts[key] = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        else:
            impacts[key] = a != b
    return {"changed_inputs": impacts,
            "full_rebuild_required": any(bool(v) for v in impacts.values())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("build", "audit"))
    for name in ("splits", "verification", "extra", "registry", "p4", "graph", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--previous-coverage", type=Path,
                   help="Report changed source/evidence inputs against an older coverage manifest")
    p.add_argument("--require-native-complete", action="store_true",
                   help="Fail closed if any formal proof lacks full native replay (core checks do not count)")
    a = p.parse_args()
    globals()[a.action](a.splits, a.verification, a.extra, a.registry, a.p4, a.graph, a.out)
    report = json.loads((a.out / "coverage.json").read_text())
    if a.previous_coverage:
        print(json.dumps(changed_inputs(json.loads(a.previous_coverage.read_text()), report), indent=2))
    if a.require_native_complete:
        unresolved = sum(v["native_replay_unresolved"] + v["status_counts"].get("lean_core_verified", 0)
                         for v in report["datasets"].values())
        require(unresolved == 0, f"full native replay unavailable for {unresolved} formal proofs")


if __name__ == "__main__":
    main()
