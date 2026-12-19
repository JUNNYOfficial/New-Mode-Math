"""Per-record enrichment: proof stats and math-domain classification."""

from __future__ import annotations

import json
import re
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


# coq-facts-props-proofs: symbolic_name -> domain (exact for top repos).
COQ_FACTS_FIELD = {
    "math-comp-math-comp": "algebra",
    "math-comp-odd-order": "algebra",
    "math-comp-multinomials": "algebra",
    "math-comp-finmap": "algebra",
    "math-comp-real-closed": "algebra",
    "math-comp-mczify": "algebra",
    "math-comp-algebra-tactics": "algebra",
    "math-comp-dioid": "algebra",
    "math-comp-abel": "algebra",
    "math-comp-bigenough": "algebra",
    "thery-mathcomp-extra": "algebra",
    "coq-community-math-classes": "algebra",
    "coq-contribs-algebra": "algebra",
    "damien-pous-relation-algebra": "algebra",
    "coq-community-buchberger": "algebra",
    "coq-community-atbr": "algebra",
    "coq-community-coqeal": "algebra",
    "coq-community-aac-tactics": "algebra",
    "coq-community-qarith-stern-brocot": "number_theory",
    "thery-coqprime": "number_theory",
    "coq-community-apery": "number_theory",
    "coq-community-pocklington": "number_theory",
    "coq-community-bertrand": "number_theory",
    "coq-community-bignums": "number_theory",
    "coq-community-coq-100-theorems": "number_theory",
    "coq-contribs-amm11262": "number_theory",
    "math-comp-analysis": "analysis",
    "coquelicot-coquelicot": "analysis",
    "coq-community-corn": "analysis",
    "coq-community-coqtail-math": "analysis",
    "roglo-puiseuxth": "analysis",
    "coq-contribs-coinductive-reals": "analysis",
    "math-comp-trajectories": "analysis",
    "geocoq-geocoq": "geometry",
    "coq-community-HighSchoolGeometry": "geometry",
    "coq-community-gaia": "geometry",
    "coq-community-topology": "topology",
    "math-comp-coq-combi": "combinatorics",
    "coq-community-fourcolor": "combinatorics",
    "coq-community-graph-theory": "combinatorics",
    "coq-community-hydra-battles": "combinatorics",
    "coq-theories": "logic",
    "coq-library-undecidability": "logic",
    "fblanqui-color": "logic",
    "coq-community-comp-dec-modal": "logic",
    "coq-community-almost-full": "logic",
    "coq-contribs-classical-realizability": "logic",
    "deducteam-coq-hol-light": "logic",
    "hott-coq-hott": "logic",
    "unimath-unimath": "logic",
    "coq-community-coq-art": "logic",
    "fbesson-itauto": "logic",
    "coq-community-stalmarck": "logic",
    "coq-contribs-cats-in-zfc": "category_theory",
    "jwiegley-category-theory": "category_theory",
    "coq-contribs-cantor": "set_theory",
    "coq-community-zorns-lemma": "set_theory",
    "coq-community-alea": "probability",
    "adampetcher-fcf": "probability",
    "affeldt-aist-infotheo": "information_theory",
    "coqinterval-interval": "floating_point",
    "flocq": "floating_point",
    "gappa-coq": "floating_point",
    "coq-community-coq-mmaps": "algorithms",
    "thery-hanoi": "algorithms",
    "thery-minirubik": "algorithms",
    "coq-contribs-concat": "algorithms",
    "coq-contribs-bdds": "algorithms",
    "coq-contribs-circuits": "algorithms",
    "coq-community-regexp-Brzozowski": "algorithms",
    "coq-community-reglang": "algorithms",
    "coq-community-automata": "algorithms",
    "coq-contribs-automata": "algorithms",
    "coq-community-bits": "algorithms",
    "coq-community-tarjan": "algorithms",
    "coq-community-huffman": "algorithms",
    "certigraph": "algorithms",
    "mit-plv-fiat": "verification",
    "iris-stdpp": "verification",
    "imdea-software-fcsl-pcm": "verification",
    "charguer-tlc": "verification",
    "mit-plv-bbv": "verification",
    "smtcoq-smtcoq": "verification",
    "verdi": "verification",
    "coq-community-verdi": "verification",
    "vafeiadis-hahn": "verification",
    "coq-contribs-distributed-reference-counting": "verification",
    "coq-contribs-ctltctl": "verification",
    "coq-contribs-abp": "verification",
    "coq-community-jmlcoq": "verification",
    "coq-community-chapar": "verification",
    "coq-contribs-hoare-tut": "verification",
    "deepspec-interactiontrees": "programming_languages",
    "plclub-metalib": "programming_languages",
    "mattam82-coq-equations": "programming_languages",
    "mtac2-mtac2": "programming_languages",
    "quickchick-quickchick": "programming_languages",
    "snu-sf-paco": "programming_languages",
    "ssprove": "programming_languages",
    "affeldt-aist-monae": "programming_languages",
    "coq-community-semantics": "programming_languages",
    "xavierleroy-cdf-mech-sem": "programming_languages",
    "imdea-software-htt": "programming_languages",
    "coq-contribs-coq-in-coq": "programming_languages",
    "coq-contribs-coalgebras": "programming_languages",
    "coq-contribs-coinductive-examples": "programming_languages",
}


def _coqfacts_field(symbolic_name: str) -> str:
    if symbolic_name in COQ_FACTS_FIELD:
        return COQ_FACTS_FIELD[symbolic_name]
    name = symbolic_name or ""
    if "math-comp" in name:
        return "algebra"
    if "coqprime" in name or "apery" in name or "bertrand" in name or "pocklington" in name:
        return "number_theory"
    if "analysis" in name or "coquelicot" in name or "interval" in name or "flocq" in name or "gappa" in name:
        return "analysis"
    if "geo" in name:
        return "geometry"
    if "topology" in name:
        return "topology"
    if "graph" in name or "combi" in name or "fourcolor" in name:
        return "combinatorics"
    if "category" in name or "cats" in name:
        return "category_theory"
    if "cantor" in name or "zfc" in name or "zorn" in name:
        return "set_theory"
    if "prob" in name or "alea" in name or "fcf" in name or "infotheo" in name:
        return "probability"
    if "verif" in name or "verdi" in name or "fiat" in name or "iris" in name or "smt" in name or "hahn" in name:
        return "verification"
    if "pl" in name or "metalib" in name or "semantics" in name or "mtac" in name or "quickchick" in name:
        return "programming_languages"
    return "other"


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


# Authoritative AFP topic -> canonical domain tag. Topics come from
# metadata/entries/<name>.toml (snapshotted in configs/afp_metadata.json); we use
# the first topic as the primary domain.
AFP_TOPIC_FIELD = {
    "Mathematics/Algebra": "algebra",
    "Mathematics/Order": "order_theory",
    "Mathematics/Analysis": "analysis",
    "Mathematics/Measure and integration": "measure_theory",
    "Mathematics/Probability theory": "probability",
    "Mathematics/Number theory": "number_theory",
    "Mathematics/Games and economics": "other",
    "Mathematics/Geometry": "geometry",
    "Mathematics/Topology": "topology",
    "Mathematics/Graph theory": "combinatorics",
    "Mathematics/Combinatorics": "combinatorics",
    "Mathematics/Category theory": "category_theory",
    "Mathematics/Physics": "other",
    "Mathematics/Physics/Quantum information": "other",
    "Mathematics/Misc": "other",
    "Mathematics": "other",
    "Logic": "logic",
    "Logic/Philosophical aspects": "logic",
    "Logic/General logic": "logic",
    "Logic/General logic/Classical propositional logic": "logic",
    "Logic/General logic/Classical first-order logic": "logic",
    "Logic/General logic/Decidability of theories": "logic",
    "Logic/General logic/Mechanization of proofs": "logic",
    "Logic/General logic/Logics of knowledge and belief": "logic",
    "Logic/General logic/Temporal logic": "logic",
    "Logic/General logic/Modal logic": "logic",
    "Logic/General logic/Paraconsistent logics": "logic",
    "Logic/Computability": "logic",
    "Logic/Set theory": "set_theory",
    "Logic/Proof theory": "logic",
    "Logic/Rewriting": "logic",
    "Computer science": "other",
    "Computer science/Artificial intelligence": "other",
    "Computer science/Automata and formal languages": "algorithms",
    "Computer science/Algorithms": "algorithms",
    "Computer science/Algorithms/Graph": "algorithms",
    "Computer science/Algorithms/Distributed": "algorithms",
    "Computer science/Algorithms/Concurrent": "algorithms",
    "Computer science/Algorithms/Online": "algorithms",
    "Computer science/Algorithms/Geometry": "algorithms",
    "Computer science/Algorithms/Approximation": "algorithms",
    "Computer science/Algorithms/Mathematical": "algorithms",
    "Computer science/Algorithms/Optimization": "algorithms",
    "Computer science/Algorithms/Quantum computing": "algorithms",
    "Computer science/Algorithms/Randomized": "algorithms",
    "Computer science/Concurrency": "verification",
    "Computer science/Concurrency/Process calculi": "verification",
    "Computer science/Data management systems": "other",
    "Computer science/Data structures": "algorithms",
    "Computer science/Functional programming": "programming_languages",
    "Computer science/Hardware": "verification",
    "Computer science/Machine learning": "other",
    "Computer science/Networks": "other",
    "Computer science/Programming languages": "programming_languages",
    "Computer science/Programming languages/Language definitions": "programming_languages",
    "Computer science/Programming languages/Lambda calculi": "programming_languages",
    "Computer science/Programming languages/Type systems": "programming_languages",
    "Computer science/Programming languages/Logics": "programming_languages",
    "Computer science/Programming languages/Compiling": "programming_languages",
    "Computer science/Programming languages/Static analysis": "programming_languages",
    "Computer science/Programming languages/Misc": "programming_languages",
    "Computer science/Security": "verification",
    "Computer science/Security/Cryptography": "verification",
    "Computer science/Semantics and reasoning": "verification",
    "Computer science/System description languages": "other",
    "Tools": "other",
}

AFP_LICENSE_MAP = {"bsd": "BSD-3-Clause", "lgpl": "LGPL"}

# Keyword fallback for entries missing from the metadata snapshot (e.g. renamed
# since the release used to build data/processed).
AFP_FIELD_RULES = [
    ("prime number", "number_theory"), ("number theory", "number_theory"),
    ("zeta", "number_theory"), ("gauss", "number_theory"), ("quadratic", "number_theory"),
    ("bertrand", "number_theory"), ("pnt", "number_theory"),
    ("polynomial", "algebra"), ("galois", "algebra"), ("group", "algebra"),
    ("ring", "algebra"), ("jordan", "algebra"), ("linear", "linear_algebra"),
    ("matrix", "linear_algebra"), ("vector", "linear_algebra"), ("algebra", "algebra"),
    ("analysis", "analysis"), ("integration", "analysis"), ("cauchy", "analysis"),
    ("fourier", "analysis"), ("dirichlet", "analysis"),
    ("measure", "measure_theory"), ("probability", "probability"), ("markov", "probability"),
    ("topology", "topology"), ("category", "category_theory"), ("homology", "algebraic_topology"),
    ("combinatorics", "combinatorics"), ("graph", "combinatorics"), ("ramsey", "combinatorics"),
    ("geometry", "geometry"), ("triangle", "geometry"), ("projective", "geometry"),
    ("logic", "logic"), ("lambda", "logic"), ("modal", "logic"), ("sequent", "logic"),
    ("saturation", "logic"), ("resolution", "logic"), ("set theory", "set_theory"),
    ("ordinal", "set_theory"), ("cardinal", "set_theory"), ("zfc", "set_theory"),
    ("automata", "algorithms"), ("verification", "verification"), ("crypto", "verification"),
    ("security", "verification"), ("program", "programming_languages"), ("semantics", "programming_languages"),
]

_AFP_META: dict | None = None


def _afp_metadata() -> dict:
    global _AFP_META
    if _AFP_META is None:
        path = Path(__file__).resolve().parents[1] / "configs" / "afp_metadata.json"
        try:
            _AFP_META = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _AFP_META = {}
    return _AFP_META


def _afp_entry(file_path: str) -> str:
    parts = Path(file_path).parts
    if "thys" in parts:
        idx = parts.index("thys")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    if len(parts) >= 2:
        return parts[-2]
    return ""


def _afp_field(file_path: str) -> str:
    entry = _afp_entry(file_path)
    meta = _afp_metadata().get(entry)
    if meta and meta.get("topics"):
        field = AFP_TOPIC_FIELD.get(meta["topics"][0])
        if field:
            return field
    name = entry.lower().replace("_", " ").replace("-", " ")
    for keyword, field in AFP_FIELD_RULES:
        if re.search(r"\b" + re.escape(keyword) + r"\b", name):
            return field
    return "other"


def _afp_license(file_path: str) -> str | None:
    meta = _afp_metadata().get(_afp_entry(file_path))
    if meta:
        return AFP_LICENSE_MAP.get(meta.get("license"))
    return None


def classify_field(record: dict) -> str:
    dataset = record.get("dataset")
    prover = record.get("prover")

    if dataset == "mathlib4" or prover == "lean4":
        src = record.get("source") or {}
        return _mathlib_field(src.get("file", ""))

    if dataset == "mathcomp":
        src = record.get("source") or {}
        return _mathcomp_field(src.get("file", ""))

    if dataset == "coq-facts-props-proofs":
        src = record.get("source") or {}
        if isinstance(src, str):
            try:
                src = json.loads(src)
            except Exception:
                src = {}
        return _coqfacts_field(src.get("symbolic_name", ""))

    if dataset == "minif2f":
        return _classify_minif2f(record.get("theorem_name", ""))

    if dataset == "proofnet":
        ident = record.get("id", "") or record.get("theorem_name", "")
        return _by_prefix(ident.split("|", 1)[0], PROOFNET_PREFIX)

    if prover == "metamath":
        return _classify_tokens(record.get("statement", ""), record.get("theorem_name", ""))

    if dataset == "afp":
        src = record.get("source") or {}
        if isinstance(src, str):
            try:
                src = json.loads(src)
            except Exception:
                src = {}
        return _afp_field(src.get("file", ""))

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
    if record.get("dataset") == "afp":
        src = record.get("source") or {}
        if isinstance(src, str):
            try:
                src = json.loads(src)
            except Exception:
                src = {}
        per_entry = _afp_license(src.get("file", ""))
        if per_entry:
            record["license"] = per_entry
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
