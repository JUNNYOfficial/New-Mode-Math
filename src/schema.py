"""Load the unified schema and run lightweight validation.

Deliberately stdlib-only: we validate the fields that matter for the
cleaning pipeline instead of depending on a full JSON Schema engine. The
schema file remains the authoritative reference for documentation and for
external tooling that does implement JSON Schema.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schema" / "theorem.schema.json"

REQUIRED_FIELDS = ("id", "prover", "statement", "dataset")


def load_schema() -> dict:
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def allowed_provers() -> list[str]:
    return load_schema()["properties"]["prover"]["enum"]


def validate_record(record: dict) -> list[str]:
    """Return a list of human-readable validation errors (empty == valid)."""
    errors: list[str] = []

    for field in REQUIRED_FIELDS:
        if record.get(field) in (None, ""):
            errors.append(f"missing required field: {field}")

    if record.get("prover") not in allowed_provers():
        errors.append(
            f"invalid prover {record.get('prover')!r} (allowed: {allowed_provers()})"
        )

    for field in ("id", "dataset", "statement", "theorem_name", "statement_nl", "license", "assertion_type"):
        value = record.get(field)
        if value is not None and not isinstance(value, str):
            errors.append(f"field {field!r} must be a string")

    proof = record.get("proof")
    if proof is not None and not isinstance(proof, str):
        errors.append("field 'proof' must be a string or null")

    imports = record.get("imports")
    if imports is not None and not isinstance(imports, list):
        errors.append("field 'imports' must be a list")

    deps, evidence = record.get("deps"), record.get("deps_status")
    if deps is not None:
        if not isinstance(deps, list) or any(not isinstance(v, str) or not v.strip() for v in deps):
            errors.append("field 'deps' must be a list of non-empty labels or null")
        if evidence not in ("upstream_declared", "native_verified_graph"):
            errors.append("deps array requires a valid deps_status")
    elif "deps_status" in record:
        errors.append("deps_status requires a deps array")

    tactics = record.get("tactics")
    if tactics is not None and (not isinstance(tactics, list) or
                                any(not isinstance(t, str) for t in tactics)):
        errors.append("field 'tactics' must be a list of strings or null")
    states = record.get("proof_states")
    if states is not None:
        if not isinstance(states, list):
            errors.append("field 'proof_states' must be a list or null")
        else:
            if not isinstance(tactics, list) or len(states) != len(tactics):
                errors.append("proof_states must align one-to-one with tactics")
            for i, state in enumerate(states):
                if (not isinstance(state, dict) or set(state) != {"step_index", "before", "after"}
                        or type(state["step_index"]) is not int or state["step_index"] != i
                        or any(state[k] is not None and not isinstance(state[k], str)
                               for k in ("before", "after"))):
                    errors.append("invalid proof state at index " + str(i))
    premises = record.get("premises")
    if premises is not None:
        if not isinstance(premises, list):
            errors.append("field 'premises' must be a list or null")
        else:
            for premise in premises:
                if (not isinstance(premise, dict) or set(premise) != {"step_index", "premise"}
                        or type(premise["step_index"]) is not int
                        or not isinstance(tactics, list)
                        or not 0 <= premise["step_index"] < len(tactics)
                        or not isinstance(premise["premise"], dict)):
                    errors.append("invalid tactic premise occurrence")
    steps = record.get("proof_steps")
    if steps is not None and (not isinstance(steps, list) or
                              any(not isinstance(step, dict) for step in steps)):
        errors.append("field 'proof_steps' must be a list of objects")

    source = record.get("source")
    if source is not None and not isinstance(source, dict):
        errors.append("field 'source' must be an object")

    return errors
