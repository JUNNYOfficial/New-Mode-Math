"""Conservative lexical extraction of Lean declarations.

Tracks comment/string boundaries, indentation and Lean 3 begin/end blocks.
The resulting records still need elaboration in the original project.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files

_PREFIX = r"(?:(?:private|protected|nonrec|noncomputable|unsafe|partial|local|scoped)\s+)*"
_ATTR = r"(?:@\[[^\n]*?\]\s*)*"
_HEADER = re.compile(r"^" + _ATTR + _PREFIX + r"(theorem|lemma|example)\b(?:\s+([^\s:=()[\]{}]+))?")
_COMMAND = re.compile(r"^(?:" + _ATTR + _PREFIX + r"(?:theorem|lemma|example|def|abbrev|opaque|axiom|constant|instance|structure|class|inductive|coinductive|namespace|section|end|variable|variables|universe|universes|open|export|include|omit|attribute|notation|infix|infixl|infixr|prefix|postfix|syntax|macro|elab|set_option|mutual|import|prelude|initialize)\b|@\[|#)")
_PLACEHOLDER = re.compile(r"\b(?:sorry|admit)\b")
_BLOCK = re.compile(r"\b(begin|match|end)\b")


def mask(text: str, strings: bool = False) -> str:
    """Replace comments (and optionally quoted strings) with spaces, preserving offsets."""
    result = list(text)
    i, depth = 0, 0
    quote = False
    while i < len(text):
        if depth:
            if text.startswith("/-", i):
                result[i:i+2] = "  "
                depth += 1
                i += 2
            elif text.startswith("-/", i):
                result[i:i+2] = "  "
                depth -= 1
                i += 2
            else:
                if text[i] != "\n":
                    result[i] = " "
                i += 1
        elif quote:
            if strings and text[i] != "\n":
                result[i] = " "
            if text[i] == "\\" and i+1 < len(text):
                if strings and text[i+1] != "\n":
                    result[i+1] = " "
                i += 2
                continue
            if text[i] == '"':
                quote = False
            i += 1
        elif text.startswith("/-", i):
            depth = 1
            result[i:i+2] = "  "
            i += 2
        elif text.startswith("--", i):
            end = text.find("\n", i)
            if end == -1:
                end = len(text)
            result[i:end] = " " * (end-i)
            i = end
        elif text[i] == '"':
            quote = True
            if strings:
                result[i] = " "
            i += 1
        else:
            i += 1
    return "".join(result)


def import_names(text: str, lean3: bool = False) -> list[str]:
    """Read only the header. Lean 4 module visibility modifiers are not names."""
    imports = []
    for line in mask(text, strings=True).splitlines():
        line = line.strip()
        if not line or line in ("prelude", "module"):
            continue
        if lean3:
            match = re.fullmatch(r"import\s+(.+)", line)
        else:
            match = re.fullmatch(r"(?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?(.+)", line)
        if not match:
            break
        imports.extend(match[1].split())
    return imports


def strip_comments(text: str) -> str:
    return mask(text)


def _split_signature(decl: str) -> tuple[str, str | None]:
    depth = 0
    code = mask(decl, strings=True)
    for i, ch in enumerate(code):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and code.startswith(":=", i):
            return decl[:i].strip(), decl[i+2:].strip()
    return decl.strip(), None


def _segments(text: str, lean3: bool):
    """Yield declaration spans, ending at other dedented top-level commands."""
    code = mask(text, strings=True)
    active = None
    offset = 0
    blocks = delimiters = 0
    for line in code.splitlines(keepends=True):
        body = line.lstrip(" \t")
        indent = len(line)-len(body)
        command = _COMMAND.match(body)
        if active is not None and command and indent <= active[1] and not delimiters and not blocks:
            yield active[0], offset
            active = None
        if active is None and _HEADER.match(body):
            active = (offset, indent)
            blocks = delimiters = 0
        if active is not None:
            for ch in body:
                if ch in "([{":
                    delimiters += 1
                elif ch in ")]}":
                    delimiters = max(0, delimiters-1)
            if lean3:
                for word in _BLOCK.findall(body):
                    blocks = max(0, blocks + (-1 if word == "end" else 1))
        offset += len(line)
    if active is not None:
        yield active[0], len(text)


def suspicious_proof(proof: str | None) -> bool:
    """Flag adjacent commands in old extracts for review, never certify invalidity."""
    if not proof:
        return False
    # In legacy records proof text is stripped at the beginning, so indentation
    # of the enclosing declaration is unavailable. Any later named declaration
    # or namespace/section command warrants conservative quarantine.
    pattern = r"(?m)^\s*" + _ATTR + _PREFIX + r"(?:theorem|lemma|def|instance|axiom|example|namespace|section)\s+"
    return bool(re.search(pattern, proof) and re.search(pattern, mask(proof, strings=True)))


class LeanAdapter(Adapter):
    name = "lean"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        self.prover = dataset_entry.get("prover") or (dataset_entry.get("provers") or ["other"])[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".lean",)):
            yield from self._parse(path.read_text(encoding="utf-8", errors="replace"), path)

    def _parse(self, text: str, path: Path) -> Iterator[dict]:
        clean = strip_comments(text)
        imports = import_names(text, self.prover == "lean3")
        for start, end in _segments(text, self.prover == "lean3"):
            decl = clean[start:end].strip()
            header = _HEADER.match(decl)
            if not header:
                continue
            kind, name = header.groups()
            if kind == "example":
                name = ""
            elif not name:
                continue
            signature, proof = _split_signature(decl)
            if proof and _PLACEHOLDER.search(mask(proof, strings=True)):
                proof = None
            yield {
                "prover": self.prover, "dataset": self.dataset,
                "theorem_name": name, "statement": signature, "proof": proof,
                "imports": imports, "assertion_type": kind,
                "source": {"file": str(path), "start_line": text.count("\n", 0, start)+1,
                           "end_line": text.count("\n", 0, end)+1,
                           "extraction": "lexical_v2"},
            }
