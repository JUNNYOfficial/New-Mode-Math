"""Preserve official benchmark partitions and detect direct overlap.

This deliberately conservative check is textual (not a semantic equivalence
checker). Benchmark declarations are compared both with and without their
theorem names, across Lean versions. Whitespace and Unicode NFC are normalized.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from .processed import iter_lines

BENCHMARKS = frozenset(("minif2f", "proofnet"))
MANIFEST = Path(__file__).resolve().parents[1] / "configs" / "proofnet_splits.json"
_DECL = re.compile(r"^(?:(?:private|protected|nonrec)\s+)*(?:theorem|lemma)\s+[^\s:(){}\[\]]+\s*")


def group_key(row: dict) -> str:
    prover, statement = row.get("prover"), row.get("statement")
    if not all(isinstance(value, str) and value.strip() for value in (prover, statement)):
        raise ValueError(f"{row.get('id')}: missing prover or statement")
    return json.dumps([prover.strip(), " ".join(statement.split())])


def benchmark_key(row: dict) -> tuple[str, str]:
    prover = row["prover"]
    text = unicodedata.normalize("NFC", " ".join(row["statement"].split()))
    if prover in ("lean3", "lean4"):
        text = _DECL.sub("", text)
        # ProofNet includes a trailing assignment/placeholder in its signature.
        text = re.sub(r"\s*:=\s*(?:by\s+sorry|sorry)?\s*$", "", text)
        prover = "lean"
    return prover, text.strip()


def official_split(row: dict, proofnet: dict[str, str]) -> str | None:
    source = row.get("source") or {}
    file = source.get("file", "") if isinstance(source, dict) else ""
    stem = Path(file).stem.lower()
    if stem == "valid" or stem == "test":
        from_file = stem
    else:
        from_file = None
    if row["dataset"] == "proofnet":
        from_manifest = proofnet.get(row.get("id"))
        if from_file and from_manifest and from_file != from_manifest:
            raise ValueError(f"ProofNet partition conflict for {row.get('id')}")
        return from_manifest or from_file
    if row["dataset"] == "minif2f":
        return from_file
    return None


def load_manifest() -> dict[str, str]:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return data["partitions"]


def benchmark_index(sources: dict[str, list[Path]]) -> tuple[set, set, dict]:
    manifest = load_manifest() if "proofnet" in sources else {}
    exact, names_removed = set(), set()
    for name in sorted(BENCHMARKS & sources.keys()):
        for line in iter_lines(sources[name]):
            row = json.loads(line)
            exact.add(group_key(row))
            names_removed.add(benchmark_key(row))
    if "proofnet" in sources:
        # The cleaned archive omitted two official problems without NL proofs.
        # Guard their formal statements too, even though they are not corpus rows.
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for row in data.get("missing_from_cleaned_corpus", []):
            exact.add(group_key(row))
            names_removed.add(benchmark_key(row))
    return exact, names_removed, manifest


def route(row: dict, index: tuple[set, set, dict]) -> tuple[str | None, str | None]:
    exact, normalized, manifest = index
    source = row.get("source") or {}
    if isinstance(source, dict) and source.get("trace_pilot"):
        return "quarantine", "native_trace_pilot"
    if isinstance(source, dict) and source.get("benchmark_split"):
        return "quarantine", "external_benchmark_trace"
    if row.get("dataset") in BENCHMARKS:
        part = official_split(row, manifest)
        return (f"benchmark_{part}", None) if part else ("quarantine", "unknown_benchmark_origin")
    if group_key(row) in exact or benchmark_key(row) in normalized:
        return "quarantine", "benchmark_text_overlap"
    return None, None

