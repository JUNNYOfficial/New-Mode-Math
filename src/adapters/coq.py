"""Coq source adapter (SSReflect / mathcomp style).

Extracts Lemma / Theorem / Proposition / Corollary / Fact declarations,
splitting each into a statement (up to `Proof.`) and a proof (between
`Proof.` and `Qed.` / `Defined.` / `Admitted.`). Lightweight first pass;
it does not capture Definition/Fixpoint/Inductive or local `Let` statements.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files

_DECL_START = re.compile(
    r"^(?:(?:Local|Global)\s+)?(Lemma|Theorem|Proposition|Corollary|Fact)\b",
    re.MULTILINE,
)
_HEADER = re.compile(
    r"^(?:(?:Local|Global)\s+)?(Lemma|Theorem|Proposition|Corollary|Fact)\s+([^\s:.]+)"
)
_PROOF = re.compile(r"\bProof\.", re.IGNORECASE)
_QED = re.compile(r"\b(Qed|Defined|Admitted)\.", re.IGNORECASE)


def strip_comments(text: str) -> str:
    """Remove (* ... *) comments, handling nesting (covers (** ... *) too)."""
    out: list[str] = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        if depth > 0:
            if text[i] == "(" and i + 1 < n and text[i + 1] == "*":
                depth += 1
                i += 2
                continue
            if text[i] == "*" and i + 1 < n and text[i + 1] == ")":
                depth -= 1
                i += 2
                continue
            i += 1
            continue
        if text[i] == "(" and i + 1 < n and text[i + 1] == "*":
            depth = 1
            i += 2
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _parse_decl(chunk: str) -> tuple[str, str, str, str | None] | None:
    header_match = _HEADER.match(chunk)
    if not header_match:
        return None
    kind = header_match.group(1).lower()
    name = header_match.group(2)

    proof_match = _PROOF.search(chunk)
    if proof_match:
        statement = chunk[: proof_match.start()].strip()
        rest = chunk[proof_match.end():]
        qed_match = _QED.search(rest)
        proof = rest[: qed_match.start()].strip() if qed_match else rest.strip()
    else:
        statement = chunk.strip()
        proof = None
    return kind, name, statement, proof


class CoqAdapter(Adapter):
    name = "coq"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["other"]
        self.prover = dataset_entry.get("prover") or provers[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".v",)):
            text = strip_comments(path.read_text(encoding="utf-8", errors="replace"))
            yield from self._parse(text, path)

    def _parse(self, text: str, path: Path) -> Iterator[dict]:
        matches = list(_DECL_START.finditer(text))
        for idx, match in enumerate(matches):
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            parsed = _parse_decl(text[match.start():end])
            if not parsed:
                continue
            kind, name, statement, proof = parsed
            yield {
                "prover": self.prover,
                "dataset": self.dataset,
                "theorem_name": name,
                "statement": statement,
                "proof": proof,
                "imports": [],
                "assertion_type": kind,
                "source": {"file": str(path)},
            }
