"""Bounded native Lean InfoTree extraction from an explicitly pinned checkout.

Records are a separate audit view, not replay of the historical lexical proof or
a premise-complete dataset. No publication or historical archive writes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from . import schema, stages

ROOT = Path(__file__).resolve().parents[1]
EXTRACTOR = ROOT / "scripts/lean_native/Extract.lean"
PIN = "e6a7f414813163f9588500eb7eb4fa0bce139429"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def jsonl(path, rows):
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def text_at(source, start, end):
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source):
        raise ValueError("invalid native source byte range")
    return source[start:end].decode("utf-8")


def project_events(events, source, provenance):
    grouped = defaultdict(list)
    for event in events:
        step = dict(event)
        step["tactic"] = text_at(source, step["start_byte"], step["end_byte"])
        for ref in step["observed_constants"]:
            text_at(source, ref["start_byte"], ref["end_byte"])
        grouped[step["full_name"]].append(step)
    for name, steps in sorted(grouped.items()):
        types = {s["elaborated_type"] for s in steps}
        if len(types) != 1:
            raise ValueError("inconsistent elaborated theorem type: " + name)
        # Only known Lean tactic syntax nodes in the projected array. Retain
        # all events incl. wrappers, custom tactics and nested events verbatim.
        # Traversal order is tree pre-order, not a global execution timeline.
        selected = []
        seen = set()
        for s in steps:
            kind = s["syntax_kind"]
            if not kind.startswith("Lean.Parser.Tactic.") or kind.split(".")[-1].startswith("tacticSeq"):
                continue
            key = (s["start_byte"], s["end_byte"], s["state_before"], s["state_after"], kind)
            if key not in seen:
                selected.append(s)
                seen.add(key)
        premises = []
        for i, step in enumerate(selected):
            # These are resolved term constants observed within a tactic
            # subtree. They are not a complete theorem dependency set.
            refs = {json.dumps(r, sort_keys=True): r for r in step["observed_constants"]}
            for _, ref in sorted(refs.items()):
                premises.append({"step_index": i, "premise": {
                    **ref, "evidence": "native_info_tree_constant_reference"}})
        row = {
            "dataset": "mathlib4-native-trace", "prover": "lean4",
            "theorem_name": name, "statement": next(iter(types)), "proof": None,
            "license": "unknown", "assertion_type": "theorem",
            "tactics": [s["tactic"] for s in selected],
            "proof_states": [{"step_index": i, "before": s["state_before"], "after": s["state_after"]}
                             for i, s in enumerate(selected)],
            "premises": premises if selected else None, "proof_steps": steps,
            "source": {**provenance, "statement_kind": "elaborated_type",
                       "proof_kind": "info_tree_events_not_script",
                       "trace_order": "info_tree_preorder", "trace_pilot": True,
                       "premise_evidence": "partial_resolved_constants_not_complete_dependencies"},
        }
        row = next(stages.normalize(iter([row]), {}))
        errors = schema.validate_record(row)
        if errors:
            raise ValueError("; ".join(errors))
        yield row


def run(project: Path, file: str, module: str, commit: str, out: Path, *,
        allow_empty: bool = False, timeout: int | None = None):
    project = project.resolve()
    out = out.resolve()
    if out.exists():
        raise FileExistsError(out)
    if out.is_relative_to(project):
        raise ValueError("write outside the pinned checkout")
    candidate = (project / file).resolve()
    if not candidate.is_relative_to(project) or candidate.suffix != ".lean":
        raise ValueError("expected a .lean source inside the pinned checkout")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=project)

    if commit != PIN or git("rev-parse", "HEAD").decode().strip() != commit:
        raise ValueError("checkout is not the requested full commit")
    file = candidate.relative_to(project).as_posix()
    source = candidate.read_bytes()
    if source != git("show", f"HEAD:{file}"):
        raise ValueError("source differs from pinned git blob")
    toolchain = (project/"lean-toolchain").read_bytes()
    if toolchain != git("show", "HEAD:lean-toolchain"):
        raise ValueError("toolchain differs from pinned git blob")
    manifest = (project/"lake-manifest.json").read_bytes()
    if manifest != git("show", "HEAD:lake-manifest.json"):
        raise ValueError("Lake manifest differs from pinned git blob")
    # Only explicitly requested files are elaborated. The command uses the
    # pinned project environment, including its imports and exact toolchain.
    version = subprocess.check_output(["lake", "env", "lean", "--version"], cwd=project, text=True).strip()
    if toolchain.decode().strip() != "leanprover/lean4:v4.37.0" or "version 4.37.0" not in version:
        raise ValueError("pilot requires the archive's exact Lean 4.37.0 toolchain")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent,prefix=".native-stage-") as tmp:
        root = Path(tmp)
        raw = root/"events.jsonl"
        subprocess.run(["lake", "env", "lean", "--run", str(EXTRACTOR), file,
                        module, str(raw)], cwd=project, check=True, timeout=timeout)
        events = [json.loads(line) for line in raw.read_text().splitlines() if line.strip()]
        if not events and not allow_empty:
            raise ValueError("native elaboration yielded no theorem tactic events")
        provenance = {
            "repo": "https://github.com/leanprover-community/mathlib4", "commit": commit,
            "file": file, "module": module, "file_sha256": sha(source),
            "lean_toolchain": toolchain.decode().strip(), "lean_version": version,
            "lake_manifest_sha256": sha(manifest), "extractor_sha256": sha(EXTRACTOR.read_bytes()),
        }
        rows = list(project_events(events, source, provenance))
        if not allow_empty and not any(r["tactics"] for r in rows):
            raise ValueError("no projected tactic-bearing theorem")
        jsonl(root/"records.jsonl", rows)
        # Include the source and project notices for audit; this is not
        # a blanket license clearance or a claim about transitive axioms.
        notices = []
        for name in ("LICENSE", "LICENSE.md", "COPYING"):
            if (project/name).is_file():
                notice = git("show", f"HEAD:{name}")
                (root/name).write_bytes(notice)
                notices.append(name)
        if not notices:
            raise ValueError("missing upstream license notice")
        report = {
            **provenance, "status":"native_file_elaboration_succeeded",
            "scope":"one file; not full Mathlib4 or historical proof replay",
            "theorems":len(rows), "native_events":len(events),
            "projected_tactics":sum(len(r["tactics"]) for r in rows),
            "observed_constant_occurrences":sum(len(r["premises"] or []) for r in rows),
            "events_sha256":sha(raw.read_bytes()), "records_sha256":sha((root/"records.jsonl").read_bytes()),
            "license_notices":notices, "distribution":"audit only; source-level license review pending",
        }
        (root/"receipt.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
        root.rename(out)
    print(json.dumps(report,indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", type=Path, required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--module", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--allow-empty", action="store_true", help="record successful elaboration even with no projected tactics")
    p.add_argument("--timeout", type=int, help="per-file elaboration timeout in seconds")
    a = p.parse_args()
    run(a.project,a.file,a.module,a.commit,a.out,allow_empty=a.allow_empty,timeout=a.timeout)


if __name__ == "__main__":
    main()
