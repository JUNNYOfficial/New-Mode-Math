"""Import pinned PutnamBench Lean statements as evaluation-only questions."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess

from .adapters.lean import LeanAdapter
from .second_pass import classify, write_line

REVISION = "5fb50bbcdc24954889e571005dee91c199384360"
UPSTREAM = "https://github.com/trishullab/PutnamBench"


def import_questions(project: Path, out: Path):
    revision = subprocess.check_output(
        ["git", "-C", str(project), "rev-parse", "HEAD"], text=True).strip()
    if revision != REVISION:
        raise ValueError("PutnamBench revision mismatch")
    if subprocess.check_output(
            ["git", "-C", str(project), "status", "--porcelain", "--", "lean4/src"],
            text=True).strip():
        raise ValueError("PutnamBench sources must be clean")
    license_text = subprocess.check_output(
        ["git", "-C", str(project), "show", "HEAD:lean4/LICENSE"], text=True)
    if "Apache License" not in license_text:
        raise ValueError("unexpected license")
    out.mkdir(parents=True, exist_ok=False)
    adapter = LeanAdapter({"name": "putnambench", "prover": "lean4"})
    count = 0
    files = sorted((project / "lean4/src").glob("*.lean"))
    if len(files) != 672:
        raise ValueError("unexpected source count")
    with (out / "putnambench-lean4.jsonl.gz").open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
            import io
            with io.TextIOWrapper(zipped, encoding="utf-8") as stream:
                for file in files:
                    for row in adapter._parse(file.read_text(encoding="utf-8"), file):
                        state, reasons, _ = classify(row)
                        if state != "complete_structure":
                            raise ValueError(f"unresolved statement: {file.name}: {reasons}")
                        statement = row["statement"].removesuffix(":=").strip()
                        identifier = hashlib.sha256(statement.encode()).hexdigest()[:24]
                        write_line(stream, {
                            "id": "putnambench-lean4-" + identifier,
                            "statement": statement, "prover": "lean4",
                            "imports": row["imports"], "proof": None,
                            "partition": "evaluation", "statement_status": state,
                            "source": {"url": UPSTREAM + "/blob/" + REVISION +
                                       "/lean4/src/" + file.name, "revision": REVISION},
                            "license": "Apache-2.0"})
                        count += 1
    (out / "LICENSE.txt").write_text(license_text, encoding="utf-8")
    (out / "summary.json").write_text(json.dumps({
        "source": UPSTREAM, "revision": REVISION, "questions": count,
        "partition": "evaluation", "native_verification": False
    }, indent=2) + "\n")
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(import_questions(args.project, args.out))
