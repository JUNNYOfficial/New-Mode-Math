"""Lean source adapter: extract top-level theorem/lemma/example declarations.

This is a lightweight, first-pass parser (not a full Lean elaborator). It
splits each declaration into a statement (signature) and a proof (body), and
nulls out bodies containing `sorry`/`admit` placeholders. For precise
tactic-level traces, use LeanDojo-style extraction instead.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files

_PREFIX = r"(?:(?:private|protected|nonrec)\s+)*"
_DECL_START = re.compile(r"^" + _PREFIX + r"(theorem|lemma|example)\s+", re.MULTILINE)
_HEADER = re.compile(r"^" + _PREFIX + r"(theorem|lemma|example)\s+([^\s:=()[\]{}]+)")


def strip_comments(text: str) -> str:
    """Best-effort removal of /- ... -/ block comments and -- line comments."""
    out: list[str] = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        if depth > 0:
            if text[i] == "/" and i + 1 < n and text[i + 1] == "-":
                depth += 1
                i += 2
                continue
            if text[i] == "-" and i + 1 < n and text[i + 1] == "/":
                depth -= 1
                i += 2
                continue
            i += 1
            continue
        if text[i] == "/" and i + 1 < n and text[i + 1] == "-":
            depth = 1
            i += 2
            continue
        if text[i] == "-" and i + 1 < n and text[i + 1] == "-":
            while i < n and text[i] != "\n":
                i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _trim_trailing_attrs(body: str) -> str:
    """Drop trailing blank lines and leaked `@[...]` attributes of the next decl."""
    lines = body.split("\n")
    while lines and (not lines[-1].strip() or lines[-1].lstrip().startswith("@[")):
        lines.pop()
    return "\n".join(lines).strip()


def _split_signature(decl: str) -> tuple[str, str | None]:
    """Split a declaration at the first top-level `:=` into (signature, body)."""
    depth = 0
    in_str = False
    esc = False
    i = 0
    n = len(decl)
    while i < n:
        ch = decl[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ":" and i + 1 < n and decl[i + 1] == "=" and depth == 0:
            return decl[:i].strip(), decl[i + 2:].strip()
        i += 1
    return decl.strip(), None


class LeanAdapter(Adapter):
    name = "lean"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["other"]
        self.prover = dataset_entry.get("prover") or provers[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".lean",)):
            text = strip_comments(path.read_text(encoding="utf-8", errors="replace"))
            yield from self._parse(text, path)

    def _parse(self, text: str, path: Path) -> Iterator[dict]:
        matches = list(_DECL_START.finditer(text))
        for idx, match in enumerate(matches):
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            decl = text[match.start():end]
            header = _HEADER.match(decl)
            if not header:
                continue
            kind = header.group(1)
            name = header.group(2)
            signature, proof = _split_signature(decl)
            if proof is not None and re.search(r"\b(sorry|admit)\b", proof):
                proof = None
            if proof:
                proof = _trim_trailing_attrs(proof)
            yield {
                "id": f"{self.dataset}-lean-{name}",
                "prover": self.prover,
                "dataset": self.dataset,
                "theorem_name": name,
                "statement": signature,
                "proof": proof,
                "imports": [],
                "assertion_type": kind,
                "source": {"file": str(path)},
            }
