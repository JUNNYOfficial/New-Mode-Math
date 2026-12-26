"""Aggregate native shard receipts without treating missing work as unbound."""
import argparse
import json
from pathlib import Path

KEYS = ("candidate_rows_selected", "bound_rows", "unbound_rows", "unaudited_rows",
        "term_only_bound", "proof_constant_edges", "type_constant_edges")
IDENTITY = ("policy", "upstream_commit", "archive_sha256", "plan_sha256",
            "extractor_sha256", "binding_sha256", "runner_sha256", "lake_manifest_sha256")


def aggregate(reports, shard_count=481, candidate_count=192614):
    seen = set()
    files = set()
    errors = []
    failures = []
    totals = dict.fromkeys(KEYS, 0)
    identity = None
    completed = 0
    for report in reports:
        current = {k: report.get(k) for k in IDENTITY}
        if any(v is None for v in current.values()):
            errors.append("missing receipt identity")
        if identity is None:
            identity = current
        elif current != identity:
            errors.append("inconsistent receipt identity")
        shards = report["shards"]
        for shard in shards:
            if shard in seen or not 0 <= shard < shard_count:
                errors.append(f"duplicate or invalid shard {shard}")
            seen.add(shard)
        for key in KEYS:
            totals[key] += report[key]
        if report["candidate_rows_selected"] != sum(report[k] for k in
                ("bound_rows", "unbound_rows", "unaudited_rows")):
            errors.append(f"accounting mismatch in {shards}")
        if report.get("standalone_replay") is not False:
            errors.append(f"unexpected replay claim in {shards}")
        if not report["complete_selected_shards"]:
            errors.append(f"incomplete shards {shards}")
        for module in report["modules"]:
            file = module["file"]
            if file in files:
                errors.append(f"duplicate module {file}")
            files.add(file)
            if module["status"] == "completed":
                completed += 1
            else:
                failures.append(module)
    missing = sorted(set(range(shard_count)) - seen)
    if missing:
        errors.append("missing shards")
    if totals["candidate_rows_selected"] != candidate_count:
        errors.append("candidate total mismatch")
    if totals["unaudited_rows"] or failures:
        errors.append("incomplete modules")
    return {**totals, "identity": identity, "completed_modules": completed,
            "failed_modules": failures, "missing_shards": missing,
            "errors": errors, "complete": not errors, "standalone_replay": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reports = [json.loads(p.read_text()) for p in sorted(args.directory.rglob("summary.json"))]
    result = aggregate(reports)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "failed_modules"}, indent=2))
    print("Failed module count:", len(result["failed_modules"]))
    if not result["complete"]:
        raise SystemExit("Partial audit; inspect summary.json")


if __name__ == "__main__":
    main()
