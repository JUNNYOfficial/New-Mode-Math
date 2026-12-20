"""Mizar source adapter (`.miz` / `.abs`), lightweight first pass.

Extracts `theorem` declarations: the statement is the formula between the
(optional) label and the justification keyword (`proof`, `by`, or `;`); the
proof is the body between `proof` and its matching `end`. Block nesting is
tracked with a depth counter over `proof`/`now`/`hereby` vs `end`, matching the
same "lightweight parser" spirit as the Isabelle/Lean adapters.

Labels come in two Mizar forms: an identifier label (`theorem Th1: ...`) and a
comment label (`theorem :: Lm2 ...`). Both are captured before `::` comments are
stripped for statement/proof parsing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files

_THEOREM = re.compile(r"\btheorem\b")
_ID_LABEL = re.compile(r"^\s*([A-Za-z][A-Za-z0-9']*)\s*:")
_COMMENT_LABEL = re.compile(r"^\s*::\s*([A-Za-z][A-Za-z0-9']*)")
_JUST = re.compile(r"\b(proof|by)\b")
_BLOCK = re.compile(r"\b(proof|now|hereby|end)\b")


def _strip_inline(text: str) -> str:
    """Remove `:: ...` line comments from a single fragment."""
    lines: list[str] = []
    for line in text.split("\n"):
        idx = line.find("::")
        lines.append(line[:idx] if idx >= 0 else line)
    return "\n".join(lines)


class MizarAdapter(Adapter):
    name = "mizar"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        self.prover = "mizar"

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".miz", ".abs")):
            text = path.read_text(encoding="utf-8", errors="replace")
            yield from self._parse(text, path)

    def _parse(self, text: str, path: Path) -> Iterator[dict]:
        for match in _THEOREM.finditer(text):
            yield self._parse_theorem(text, match.start(), path)

    def _parse_theorem(self, text: str, start: int, path: Path) -> dict:
        body = text[start + len("theorem"):]

        label_match = _ID_LABEL.match(body)
        if label_match:
            label = label_match.group(1)
            body = body[label_match.end():]
        else:
            comment_match = _COMMENT_LABEL.match(body)
            if comment_match:
                label = comment_match.group(1)
                body = body[comment_match.end():]
            else:
                label = ""

        body = _strip_inline(body)

        just = _JUST.search(body)
        if just:
            statement = body[: just.start()].strip()
            keyword = just.group(1)
            rest = body[just.end():]
        else:
            semi = body.find(";")
            statement = body[:semi].strip() if semi >= 0 else body.strip()
            keyword = ""
            rest = ""

        proof = None
        if keyword == "proof":
            proof = self._extract_proof(rest)
        elif keyword == "by":
            semi = rest.find(";")
            proof = ("by " + (rest[:semi] if semi >= 0 else rest)).strip()

        return {
            "prover": self.prover,
            "dataset": self.dataset,
            "theorem_name": label,
            "statement": statement,
            "proof": proof,
            "imports": [],
            "assertion_type": "theorem",
            "source": {"file": str(path)},
        }

    @staticmethod
    def _extract_proof(rest: str) -> str:
        depth = 1
        for match in _BLOCK.finditer(rest):
            token = match.group(1)
            if token == "end":
                depth -= 1
                if depth == 0:
                    return rest[: match.start()].strip()
            else:
                depth += 1
        return rest.strip()
