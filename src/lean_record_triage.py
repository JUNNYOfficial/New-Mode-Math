"""Conservative Lean record triage. Structural signals do not certify proofs."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re

from .adapters.lean import mask


def classify(statement, proof):
    if not isinstance(statement, str) or not statement.strip():
        return "missing_statement"
    if proof is None or isinstance(proof, str) and not proof.strip():
        return "missing_proof"
    if not isinstance(proof, str):
        return "invalid_proof_type"
    # The Lean adapter masks comments and strings before token checks.
    clean = mask(proof, strings=True).strip()
    if re.search(r"(?<![\w'])\b(?:sorry|admit)\b(?![\w'])", clean):
        return "explicit_placeholder"
    if clean in ("", "by", ":=", ":= by", "begin"):
        return "suspected_truncation"
    return "needs_native_verification"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    opener = gzip.open if a.input.suffix == ".gz" else open
    counts = Counter()
    with opener(a.input, "rt", encoding="utf-8") as src, a.output.open("w", encoding="utf-8") as dst:
        for line in src:
            row = json.loads(line)
            category = classify(row.get("statement"), row.get("proof"))
            counts[category] += 1
            dst.write(json.dumps({"id": row["id"], "structural_category": category},
                                 ensure_ascii=False) + "\n")
    print(json.dumps({"counts": counts, "semantic_verification": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
