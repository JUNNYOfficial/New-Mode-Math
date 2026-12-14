"""Per-record enrichment: proof stats and math-domain classification."""

from __future__ import annotations

from pathlib import Path

# mathlib4 top-level directory -> canonical domain tag (fallback: lowercased dir).
MATHLIB4_FIELD = {
    "Algebra": "algebra",
    "RingTheory": "algebra",
    "FieldTheory": "algebra",
    "GroupTheory": "algebra",
    "RepresentationTheory": "algebra",
    "LieTheory": "algebra",
    "LinearAlgebra": "linear_algebra",
    "AlgebraicGeometry": "algebraic_geometry",
    "AlgebraicTopology": "algebraic_topology",
    "Analysis": "analysis",
    "MeasureTheory": "measure_theory",
    "Topology": "topology",
    "CategoryTheory": "category_theory",
    "Combinatorics": "combinatorics",
    "Geometry": "geometry",
    "NumberTheory": "number_theory",
    "Logic": "logic",
    "ModelTheory": "logic",
    "Computability": "logic",
    "SetTheory": "set_theory",
    "Order": "order_theory",
    "Probability": "probability",
    "Dynamics": "dynamics",
    "Control": "control_theory",
    "Condensed": "condensed",
    "InformationTheory": "information_theory",
    "Data": "data",
    "Basic": "basic",
    "Lean": "meta",
    "Init": "meta",
    "Util": "meta",
    "Tactic": "meta",
    "Testing": "meta",
    "Deprecated": "meta",
}

# mathcomp top-level directory -> canonical domain tag.
MATHCOMP_FIELD = {
    "algebra": "algebra",
    "field": "algebra",
    "finite_group": "algebra",
    "solvable": "algebra",
    "group_representation": "algebra",
    "character": "algebra",
    "all": "algebra",
    "order": "order_theory",
    "ssreflect": "logic",
    "boot": "logic",
}

# Ordered rules (most specific first); markers are exact Metamath tokens.
TOKEN_RULES = [
    ("geometry", {"TarskiG", "Point", "Line", "Ray", "Angle", "Between", "Cong", "Col", "Perp", "Para", "between", "congruent", "colinear", "parallel"}),
    ("number_theory", {"prime", "||", "gcd", "lcm", "NN", "NN0", "ZZ", "phi", "zn", "divides"}),
    ("analysis", {"RR", "CC", "sin", "cos", "tan", "exp", "_pi", "sqrt", "abs", "sup", "sum_", "limsup", "Re", "Im", "log", "cvg"}),
    ("set_theory", {"e.", "C_", "P~", "U.", "ran", "dom", "On", "ord", "card", "aleph", "cf", "R1"}),
    ("predicate_logic", {"A.", "E.", "F/_"}),
    ("propositional_logic", {"->", "-.", "/\\", "\\/", "<->"}),
]

PROOFNET_PREFIX = [
    ("Rudin", "analysis"),
    ("Abbott", "analysis"),
    ("Ross", "analysis"),
    ("Axler", "linear_algebra"),
    ("Friedberg", "linear_algebra"),
    ("Dummit", "algebra"),
    ("Artin", "algebra"),
    ("Fraleigh", "algebra"),
    ("Munkres", "topology"),
    ("Engelking", "topology"),
]


def _classify_tokens(*texts: str) -> str:
    toks: set[str] = set()
    for text in texts:
        if text:
            toks |= set(str(text).split())
    for field, markers in TOKEN_RULES:
        if toks & markers:
            return field
    return "other"


def _mathlib_field(file_path: str) -> str:
    parts = Path(file_path).parts
    try:
        idx = parts.index("Mathlib")
        top = parts[idx + 1] if len(parts) > idx + 1 else None
    except ValueError:
        top = None
    if not top or top.endswith(".lean"):
        return "mathlib"
    return MATHLIB4_FIELD.get(top, top.lower())


def _mathcomp_field(file_path: str) -> str:
    parts = Path(file_path).parts
    try:
        idx = parts.index("mathcomp")
        top = parts[idx + 1] if len(parts) > idx + 1 else None
    except ValueError:
        top = None
    if not top or top.endswith(".v"):
        return "mathcomp"
    return MATHCOMP_FIELD.get(top, top.lower())


def _by_prefix(name: str, rules: list[tuple[str, str]]) -> str:
    for prefix, field in rules:
        if name.startswith(prefix):
            return field
    return "other"


def _classify_minif2f(name: str) -> str:
    if name.startswith(("imo_", "aime_", "amc")):
        return "olympiad"
    if "algebra" in name:
        return "algebra"
    if "numbertheory" in name or "number" in name:
        return "number_theory"
    if "geometry" in name:
        return "geometry"
    if "precalculus" in name:
        return "precalculus"
    if "induction" in name:
        return "algebra"
    return "other"


def classify_field(record: dict) -> str:
    dataset = record.get("dataset")
    prover = record.get("prover")

    if dataset == "mathlib4" or prover == "lean4":
        src = record.get("source") or {}
        return _mathlib_field(src.get("file", ""))

    if dataset == "mathcomp":
        src = record.get("source") or {}
        return _mathcomp_field(src.get("file", ""))

    if dataset == "minif2f":
        return _classify_minif2f(record.get("theorem_name", ""))

    if dataset == "proofnet":
        ident = record.get("id", "") or record.get("theorem_name", "")
        return _by_prefix(ident.split("|", 1)[0], PROOFNET_PREFIX)

    if prover == "metamath":
        return _classify_tokens(record.get("statement", ""), record.get("theorem_name", ""))

    return "other"


def count_steps(record: dict) -> int:
    proof = record.get("proof") or ""
    if record.get("prover") == "metamath":
        return len(proof.split())
    return len([line for line in proof.splitlines() if line.strip()])


def enrich_record(record: dict) -> dict:
    proof = record.get("proof") or ""
    record["proof_len"] = len(proof)
    record["num_steps"] = count_steps(record)
    record["field"] = classify_field(record)
    if not record.get("license"):
        record["license"] = LICENSES.get(record.get("dataset"), "unknown")
    return record


# Per-source license for the cleaned records we distribute. mathlib4 and the
# Lean portion of miniF2F are Apache-2.0, set.mm is CC0, ProofNet is MIT.
LICENSES = {
    "mathlib4": "Apache-2.0",
    "setmm": "CC0-1.0",
    "minif2f": "Apache-2.0",
    "proofnet": "MIT",
    "mathcomp": "CeCILL-B",
    "afp": "BSD-3-Clause or LGPL (per entry)",
    "pisa": "BSD-3-Clause",
}
