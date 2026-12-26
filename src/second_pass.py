"""Non-destructive structural audit and problem views for the archived corpus."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re

from .adapters.lean import mask, _split_signature
from .corpus_quality import paths, rows, digest, PARTS

LEAN = {"lean3", "lean4"}
DECLARATION = re.compile(
    r"(?m)^\s*(?:(?:private|protected|nonrec|local|scoped|noncomputable)\s+)*"
    r"(?:theorem|lemma|example|def|axiom|namespace|section)\s+")
TRAILING = re.compile(r"(?::=|=>|->|→|↔|∧|∨|∀|∃|=|:|\b(?:forall|exists|fun|by))\s*$")
PAIRS = {")": "(", "]": "[", "}": "{"}


def brackets(code: str) -> bool:
    stack = []
    for char in code:
        if char in "([{":
            stack.append(char)
        elif char in PAIRS:
            if not stack or stack.pop() != PAIRS[char]:
                return False
    return not stack


def classify(row: dict) -> tuple[str, list[str], str]:
    """Classify visible structure only. Native validity remains separate."""
    statement = row.get("statement")
    proof = row.get("proof")
    prover = row.get("prover")
    proof_status = "missing" if not isinstance(proof, str) or not proof.strip() else "present_unverified"
    if proof_status != "missing" and prover in LEAN and DECLARATION.search(mask(proof, strings=True)):
        proof_status = "suspected_boundary_contamination"
    if not isinstance(statement, str) or not statement.strip():
        return "incomplete", ["empty_statement"], proof_status
    if row.get("dataset") == "naturalproofs":
        return "review", ["informal_statement"], proof_status
    if prover in LEAN:
        code = mask(statement, strings=True).strip()
        signature, tail = _split_signature(code)
        if tail is not None:
            code = signature
        if not code or not brackets(code):
            return "incomplete", ["unbalanced_delimiters"], proof_status
        if TRAILING.search(code):
            return "incomplete", ["dangling_operator"], proof_status
        if re.search(r"\b(?:sorry|admit)\b", code):
            return "review", ["placeholder_in_statement"], proof_status
        if not (":" in code or "⊢" in code or "⊨" in code):
            return "review", ["no_explicit_type_marker"], proof_status
        if DECLARATION.search(code[1:]):
            return "review", ["multiple_declarations"], proof_status
        return "complete_structure", [], proof_status
    if prover == "metamath":
        code = statement.strip()
        if not code.startswith("|-"):
            return "review", ["missing_turnstile"], proof_status
        if not code[2:].strip() or not brackets(code):
            return "incomplete", ["empty_or_unbalanced"], proof_status
        return "complete_structure", [], proof_status
    if prover in {"coq", "isabelle"}:
        if not brackets(statement):
            return "review", ["delimiter_check_inconclusive"], proof_status
        if prover == "coq":
            if statement.rstrip().endswith(("->.", ":=.", ":.")):
                return "incomplete", ["dangling_operator"], proof_status
            if statement.rstrip().endswith(".") and ":" in statement:
                return "complete_structure", [], proof_status
        if prover == "isabelle":
            if re.search(r':\s*"[^"\n]+"\s*$', statement):
                return "complete_structure", [], proof_status
        return "review", ["language_requires_native_parser"], proof_status
    return "review", ["language_requires_native_parser"], proof_status


def signature(row: dict, state: str) -> str:
    # Coarse structural neighborhood, used only to rank review candidates.
    text = row.get("statement") or ""
    length = min(len(text) // 80, 12)
    return json.dumps([row.get("dataset"), state, length], separators=(",", ":"))


def write_line(stream, value):
    stream.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")


def run(splits: Path, out: Path):
    out.mkdir(parents=True, exist_ok=False)
    sources = paths(splits)
    if {part for part, _ in sources} != set(range(len(PARTS))):
        raise ValueError("all original partitions are required")
    groups = Counter()
    totals = Counter()
    metadata = {}
    residual_groups = Counter()
    # First pass estimates neighborhood frequencies without discarding any record.
    for _, path in sources:
        for row in rows(path):
            state, _, proof_state = classify(row)
            groups[signature(row, state)] += 1
            if state == "complete_structure" and proof_state != "suspected_boundary_contamination":
                residual_groups[signature(row, state)] += 1
    # Second pass measures residual rarity against the fixed first-pass counts.
    # A rare complete theorem remains complete and is never automatically removed.
    for part, path in sources:
        target = out / (path.name + ".audit.jsonl.gz")
        counts = Counter()
        with gzip.open(target, "wt", encoding="utf-8") as stream:
            for row in rows(path):
                state, reasons, proof_state = classify(row)
                frequency = groups[signature(row, state)]
                residual = residual_groups[signature(row, state)]
                result = {"id": row["id"], "statement_status": state,
                          "proof_status": proof_state, "reasons": reasons,
                          "neighbor_count": frequency, "residual_neighbor_count": residual,
                          "rare_neighborhood": residual < 10}
                write_line(stream, result)
                counts[state] += 1
                counts["proof:" + proof_state] += 1
                totals["dataset:" + row["dataset"] + ":" + state] += 1
        metadata[path.name] = {"partition": PARTS[part], "source_sha256": digest(path),
                               "audit_sha256": digest(target), "counts": dict(counts)}
        totals.update(counts)
        print(path.name, sum(v for k, v in counts.items() if not k.startswith("proof:")), flush=True)
    report = {"policy": "structural_second_pass_v1", "counts": dict(totals),
              "sources": metadata, "limitations": [
                  "complete_structure is a lexical result, not semantic validity or proof verification",
                  "neighborhood rarity is a review signal only",
                  "original partitions and records are preserved"]}
    (out / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.splits, args.out)


if __name__ == "__main__":
    main()
