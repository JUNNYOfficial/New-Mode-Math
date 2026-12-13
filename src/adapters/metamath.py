"""Minimal Metamath .mm parser -> unified-schema records.

Extracts $a (axioms) and $p (provable theorems) assertions. The proof field
holds the raw proof-label sequence; full RPN decompression of compressed
proofs is intentionally left as a follow-up (raw text is preserved).
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files


def strip_comments(text: str) -> str:
    """Remove $( ... $) comments, handling nesting."""
    out: list[str] = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "$" and i + 1 < n and text[i + 1] == "(":
            depth += 1
            i += 2
            continue
        if text[i] == "$" and i + 1 < n and text[i + 1] == ")":
            if depth > 0:
                depth -= 1
            i += 2
            continue
        if depth == 0:
            out.append(text[i])
        i += 1
    return "".join(out)


class MetamathAdapter(Adapter):
    name = "metamath"

    def __init__(self, dataset: str):
        self.dataset = dataset

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".mm",)):
            yield from self._parse(path)

    def _parse(self, path: Path) -> Iterator[dict]:
        text = path.read_text(encoding="utf-8", errors="replace")
        tokens = strip_comments(text).split()

        for i, token in enumerate(tokens):
            if token not in ("$a", "$p") or i < 2:
                continue

            label = tokens[i - 1]
            typecode = tokens[i + 1]

            formula: list[str] = []
            proof: str | None = None
            j = i + 2
            while j < len(tokens):
                tok = tokens[j]
                if tok == "$=":
                    # Proof label sequence until the terminating $.
                    proof_tokens: list[str] = []
                    j += 1
                    while j < len(tokens) and tokens[j] != "$.":
                        proof_tokens.append(tokens[j])
                        j += 1
                    proof = " ".join(proof_tokens)
                    break
                if tok == "$.":
                    break
                formula.append(tok)
                j += 1

            yield {
                "id": f"{self.dataset}-metamath-{label}",
                "prover": "metamath",
                "dataset": self.dataset,
                "theorem_name": label,
                "statement": " ".join([typecode, *formula]),
                "proof": proof,
                "imports": [],
                "assertion_type": "axiom" if token == "$a" else "theorem",
                "source": {"typecode": typecode},
            }
