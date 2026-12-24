"""Conservative lexical Mizar theorem extraction; not verifier evidence.

Never search past the declaration's first terminator for a justification, and
never carry an unclosed proof into a later theorem. Abstract .abs files are
not proof sources.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Iterator

from .base import Adapter, iter_files

_THEOREM = re.compile(r"(?im)(?:^[ \t]*|(?<=;)[ \t]*)theorem\b")
_ID_LABEL = re.compile(r"^\s*([A-Za-z][A-Za-z0-9']*)\s*:")
_COMMENT_LABEL = re.compile(r"^[ \t]*::[ \t]*([A-Za-z][A-Za-z0-9']*)")
_JUST = re.compile(r"\b(proof|by|from)\b|;", re.I)
_BLOCK = re.compile(r"\b(proof|now|hereby|case|suppose)\b|\bend\s*;", re.I)
_COMMENT = re.compile(r"::[^\n]*")
# Commands which cannot belong to a theorem's signature or proof body.
_BOUNDARY = re.compile(r"(?im)^[ \t]*(?:theorem|definition|registration|notation|scheme|reserve|environ|begin)\b")


def mask_comments(text: str) -> str:
    return _COMMENT.sub(lambda m: " " * len(m.group()), text)


class MizarAdapter(Adapter):
    name = "mizar"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        self.prover = "mizar"

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".miz",)):
            if path.suffix == ".miz":
                yield from self._parse(path.read_text(encoding="utf-8", errors="replace"), path)

    def _parse(self, text: str, path: Path) -> Iterator[dict]:
        code = mask_comments(text)
        declarations = list(_THEOREM.finditer(code))
        for i, match in enumerate(declarations):
            stop = declarations[i + 1].start() if i + 1 < len(declarations) else len(code)
            body_start = match.end()
            boundary = _BOUNDARY.search(code, body_start, stop)
            if boundary:
                stop = boundary.start()
            body = code[body_start:stop]
            label = ""
            identifier = _ID_LABEL.match(body)
            comment = _COMMENT_LABEL.match(text[body_start:stop])
            if identifier:
                label = identifier.group(1)
                body_start += identifier.end()
                body = code[body_start:stop]
            elif comment:
                label = comment.group(1)
            just = _JUST.search(body)
            if not just:
                continue
            statement = body[:just.start()].strip()
            if not statement:
                continue
            keyword = (just.group(1) or "").lower()
            rest = body[just.end():]
            proof, length = None, just.end()
            if keyword == "proof":
                depth = 1
                for token in _BLOCK.finditer(rest):
                    if token.group(1):
                        depth += 1
                    else:
                        depth -= 1
                    if depth == 0:
                        proof = rest[:token.start()].strip() or None
                        length += token.end()
                        break
            elif keyword in ("by", "from"):
                semi = rest.find(";")
                if semi >= 0:
                    proof = (keyword + rest[:semi]).strip() or None
                    length += semi + 1
            yield {
                "prover": self.prover, "dataset": self.dataset,
                "theorem_name": label, "statement": statement, "proof": proof,
                "imports": [], "assertion_type": "theorem",
                "source": {"file": str(path), "start_line": text.count("\n", 0, match.start()) + 1,
                           "end_line": text.count("\n", 0, body_start + length) + 1,
                           "extraction": "mizar_lexical_v2"},
            }
