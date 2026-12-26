"""Attempt independent Lean elaboration of extracted declarations in a fresh file.

Run only on trusted records in an isolated, resource-limited environment.
A successful elaboration does not establish absence of axioms or source alignment.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from .lean_record_triage import classify


def replay(row, project, timeout=120):
    statement, proof = row.get("statement"), row.get("proof")
    category = classify(statement, proof)
    base = {"id": row["id"], "structural_category": category,
            "independent_elaboration": False}
    if category != "needs_native_verification":
        return {**base, "status": "skipped_structural"}
    source = "import Mathlib\n\n" + statement + " := " + proof + "\n"
    base["script_sha256"] = hashlib.sha256(source.encode()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Replay.lean"
        path.write_text(source, encoding="utf-8")
        try:
            proc = subprocess.run(["lake", "env", "lean", str(path)],
                                  cwd=project, capture_output=True, text=True,
                                  timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return {**base, "status": "timeout"}
        except OSError as exc:
            return {**base, "status": "tool_error", "diagnostic": str(exc)[:2000]}
        diagnostic = (proc.stdout + "\n" + proc.stderr)[-4000:]
        if proc.returncode or "declaration uses 'sorry'" in diagnostic:
            return {**base, "status": "elaboration_failed", "diagnostic": diagnostic}
        return {**base, "status": "elaborated", "independent_elaboration": True,
                "axioms_audited": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--timeout", type=int, default=120)
    a = p.parse_args()
    if a.timeout <= 0:
        p.error("timeout must be positive")
    opener = gzip.open if a.input.suffix == ".gz" else open
    with opener(a.input, "rt", encoding="utf-8") as src, a.output.open("w", encoding="utf-8") as dst:
        for line in src:
            result = replay(json.loads(line), a.project.resolve(), a.timeout)
            dst.write(json.dumps(result, ensure_ascii=False) + "\n")
            dst.flush()


if __name__ == "__main__":
    main()
