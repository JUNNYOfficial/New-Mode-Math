"""Cleaning stages.

Each stage is a generator over unified-schema records. They are registered in
STAGE_ORDER and dispatched by run_stage, so new stages can be added by writing
a function and adding its name to the dispatch table.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Callable, Iterator

from . import enrich as enrich_mod
from . import schema as schema_mod

STAGE_ORDER = ("normalize", "enrich", "dedup", "filter", "validate")


def _norm(value) -> str:
    """Collapse whitespace so formatting-only differences dedupe."""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    return value


def _canonical(record: dict, fields: list[str]) -> str:
    return "\n".join(f"{f}={_norm(record.get(f) or '')}" for f in fields)


def _hash(record: dict, fields: list[str]) -> str:
    return hashlib.sha256(_canonical(record, fields).encode("utf-8")).hexdigest()


IDENTITY_FIELDS = ("prover", "statement", "proof", "statement_nl")
TRACE_FIELDS = ("tactics", "premises", "proof_states", "proof_steps")


def _identity_fields(record, fields):
    # Existing non-trace records keep their v2 identity. New trace variants
    # must not be deduplicated merely because their rendered proof matches.
    if any(record.get(k) is not None for k in TRACE_FIELDS):
        return tuple(dict.fromkeys((*fields, *TRACE_FIELDS)))
    return fields


def _verbatim_hash(record, fields):
    # JSON array framing avoids field-separator collisions; no whitespace folding.
    return hashlib.sha256(json.dumps([record.get(f) for f in fields],
                                      ensure_ascii=False, separators=(",", ":"),
                                      sort_keys=True).encode()).hexdigest()


def _make_id(record: dict, policy="verbatim_v2") -> str:
    if policy in ("legacy_v1", "legacy_hol_archive"):
        digest = _hash(record, ("prover", "statement", "proof"))[:12]
    elif policy == "verbatim_v2":
        fields = _identity_fields(record, IDENTITY_FIELDS)
        digest = ("v3-" if fields != IDENTITY_FIELDS else "v2-") + _verbatim_hash(record, fields)[:24]
    else:
        raise ValueError("unknown identity policy")
    return f"{record.get('dataset', 'unknown')}-{record.get('prover', 'unknown')}-{digest}"


TRIVIAL_TACTICS = {
    # Lean / Coq / Isabelle single basic tactics
    "simp", "rfl", "refl", "reflexivity", "tauto", "omega", "linarith",
    "nlinarith", "norm_num", "positivity", "abel", "ring", "ring_nf",
    "decide", "aesop", "auto", "blast", "fastforce", "arith", "presburger",
    "force", "metis", "assumption", "easy", "trivial", "lia", "eauto",
    "intuition", "constructor", "firstorder", "exact", "assumption",
}


def _is_trivial(proof: str | None) -> bool:
    """True for proofs that are a single basic/automated tactic."""
    p = re.sub(r"\s+", " ", proof or "").strip().lower()
    p = re.sub(r"\.\s*$", "", p).strip()
    p = re.sub(r"^(?:proof|by|using)\s+", "", p).strip()
    return p in TRIVIAL_TACTICS


def normalize(records: Iterator[dict], stats: dict, options: dict | None = None) -> Iterator[dict]:
    policy = (options or {}).get("identity_policy", "verbatim_v2")
    if policy not in ("legacy_v1", "legacy_hol_archive", "verbatim_v2"):
        raise ValueError("unknown identity policy")
    for record in records:
        out = dict(record)
        # Only historical HOL archive reconstruction may fold whitespace.
        if policy == "legacy_hol_archive":
            if out.get("dataset") not in ("hol4", "hol-light"):
                raise ValueError("legacy_hol_archive is restricted to HOL4/HOL Light")
            if isinstance(out.get("statement"), str):
                out["statement"] = _norm(out["statement"])
        # Formal statements can contain layout-sensitive syntax and literals.
        if policy != "verbatim_v2" and isinstance(out.get("statement_nl"), str):
            out["statement_nl"] = _norm(out["statement_nl"])
        for key in (("proof", "theorem_name") if policy != "verbatim_v2" else ("theorem_name",)):
            if isinstance(out.get(key), str):
                out[key] = out[key].strip()
        out.setdefault("imports", [])
        if not out.get("id"):
            out["id"] = _make_id(out, policy)
        yield out


def enrich(records: Iterator[dict], stats: dict, options: dict | None = None) -> Iterator[dict]:
    for record in records:
        yield enrich_mod.enrich_record(record)


def dedup(records: Iterator[dict], stats: dict, options: dict | None = None) -> Iterator[dict]:
    options = options or {}
    mode = options.get("dedup_mode", "exact")
    keys = options.get("dedup_key")
    policy = options.get("identity_policy", "verbatim_v2")
    if policy not in ("legacy_v1", "legacy_hol_archive", "verbatim_v2"):
        raise ValueError("unknown identity policy")
    if keys is None:
        keys = (["prover", "statement"] if mode == "statement" else
                (list(IDENTITY_FIELDS) if policy == "verbatim_v2" else ["prover", "statement", "proof"]))
    if policy == "verbatim_v2" and (mode != "exact" or not set(IDENTITY_FIELDS) <= set(keys)):
        raise ValueError("lossy dedup requires explicit legacy_v1; preserve statement, proof and statement_nl")

    seen: set[str] = set()
    dropped = 0
    for record in records:
        record_keys = _identity_fields(record, tuple(keys)) if policy == "verbatim_v2" else keys
        digest = (_hash if policy != "verbatim_v2" else _verbatim_hash)(record, list(record_keys))
        if digest in seen:
            dropped += 1
            continue
        seen.add(digest)
        yield record
    stats["dedup.dropped"] = dropped


def filter_records(records: Iterator[dict], stats: dict, options: dict | None = None) -> Iterator[dict]:
    options = options or {}
    require_proof = options.get("require_proof", True)
    min_statement_len = options.get("min_statement_len", 0)
    allowed_provers = options.get("allowed_provers")
    allowed_licenses = options.get("allowed_licenses")
    allowed_fields = options.get("allowed_fields")
    min_steps = options.get("min_steps")
    max_steps = options.get("max_steps")
    drop_trivial = options.get("drop_trivial", False)
    ascii_only = options.get("ascii_only", False)

    dropped = 0
    for record in records:
        statement = record.get("statement")
        if not statement or len(statement) < min_statement_len:
            dropped += 1
            continue
        if require_proof and not (record.get("proof") or "").strip():
            dropped += 1
            continue
        if drop_trivial and _is_trivial(record.get("proof")):
            dropped += 1
            continue
        if allowed_provers and record.get("prover") not in allowed_provers:
            dropped += 1
            continue
        if allowed_licenses and record.get("license") not in allowed_licenses:
            dropped += 1
            continue
        if allowed_fields and record.get("field") not in allowed_fields:
            dropped += 1
            continue
        steps = record.get("num_steps")
        if min_steps is not None and steps is not None and steps < min_steps:
            dropped += 1
            continue
        if max_steps is not None and steps is not None and steps > max_steps:
            dropped += 1
            continue
        if ascii_only and not all(ord(ch) < 128 for ch in statement):
            dropped += 1
            continue
        yield record
    stats["filter.dropped"] = dropped


def _check_proof_stats(record: dict) -> list[str]:
    """Verify proof_len / num_steps are consistent with the proof field."""
    errors: list[str] = []
    proof = record.get("proof")
    if proof is None:
        if record.get("proof_len") not in (0, None):
            errors.append(f"proof_len={record.get('proof_len')!r} but proof is null")
        return errors
    if not isinstance(proof, str):
        return errors

    if record.get("proof_len") != len(proof):
        errors.append(f"proof_len={record.get('proof_len')!r} != len(proof)={len(proof)}")

    if record.get("prover") == "metamath":
        expect = len(proof.split())
    else:
        expect = len([line for line in proof.splitlines() if line.strip()])
    if record.get("num_steps") != expect:
        errors.append(f"num_steps={record.get('num_steps')!r} != expected {expect}")
    return errors


def validate_records(records: Iterator[dict], stats: dict, options: dict | None = None) -> Iterator[dict]:
    options = options or {}
    on_error = options.get("on_error", "warn")
    ok = 0
    invalid = 0
    for record in records:
        errors = schema_mod.validate_record(record)
        errors += _check_proof_stats(record)
        if errors:
            invalid += 1
            message = f"invalid record {record.get('id')!r}: {'; '.join(errors)}"
            if on_error == "raise":
                raise ValueError(message)
            if on_error == "warn":
                print(f"WARN {message}")
            continue
        ok += 1
        yield record
    stats["validate.ok"] = ok
    stats["validate.invalid"] = invalid


_STAGES: dict[str, Callable] = {
    "normalize": normalize,
    "enrich": enrich,
    "dedup": dedup,
    "filter": filter_records,
    "validate": validate_records,
}


def run_stage(name: str, records: Iterator[dict], stats: dict, options: dict | None = None) -> Iterator[dict]:
    try:
        stage = _STAGES[name]
    except KeyError:
        raise ValueError(f"unknown stage {name!r} (available: {list(_STAGES)})") from None
    return stage(records, stats, options)
