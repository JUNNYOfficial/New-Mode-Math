"""Isabelle/Isar source adapter (`.thy` files).

Extracts theorem / lemma / corollary / proposition declarations, splitting
each into a statement (up to `proof` / `by` / `using` / ...) and a proof
(between the proof keyword and `qed` / `done`). Lightweight first pass; it
does not capture `fun`/`inductive`/`datatype` or locale/interpretation bodies.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files

_DECL_START = re.compile(r"^(?:theorem|lemma|corollary|proposition)\b", re.MULTILINE)
_HEADER = re.compile(r"^(theorem|lemma|corollary|proposition)\s+([^\s:]+)")
_PROOF_START = re.compile(r"\b(?:proof|by|using|apply|sorry|oops)\b", re.IGNORECASE)
_TERMINATOR = re.compile(r"\b(?:qed|done|end)\b", re.IGNORECASE)


def strip_comments(text: str) -> str:
    """Remove (* ... *) comments, handling nesting."""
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
    header = _HEADER.match(chunk)
    if not header:
        return None
    kind = header.group(1).lower()
    name = header.group(2)

    proof_match = _PROOF_START.search(chunk, header.end())
    if proof_match:
        statement = chunk[: proof_match.start()].strip()
        keyword = proof_match.group(0).lower()
        rest = chunk[proof_match.end():]
        if keyword == "proof":
            term = _TERMINATOR.search(rest)  # qed / done / end
            proof = rest[: term.start()].strip() if term else rest.strip()
        elif keyword == "apply":
            term = re.search(r"\bdone\b", rest, re.IGNORECASE)
            proof = rest[: term.start()].strip() if term else rest.strip()
        elif keyword in ("sorry", "oops"):
            proof = keyword
        else:  # by / using -> method list ends at a blank line
            blank = re.search(r"\n\s*\n", rest)
            proof = rest[: blank.start()].strip() if blank else rest.strip()
    else:
        statement = chunk.strip()
        proof = None
    return kind, name, statement, proof


class IsabelleAdapter(Adapter):
    name = "isabelle"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["other"]
        self.prover = dataset_entry.get("prover") or provers[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".thy",)):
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
