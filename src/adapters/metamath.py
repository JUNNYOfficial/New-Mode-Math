"""Metamath .mm parser -> unified-schema records.

Extracts $a (axioms) and $p (theorems), and decompresses Metamath's
compressed proof format into full flat label sequences (the normal,
uncompressed proof form). Decompression follows the algorithm in
mmverify.py (MIT), matching the Metamath book Appendix B.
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


def decode_compressed(chars: str) -> list[int]:
    """Decode a compressed-proof letter string into reference integers.

    'A'..'T' are base-20 digits (0..19) that terminate a number; 'U'..'Y'
    are base-5 digits (0..4) that continue into the next number; 'Z' marks
    "save the current stack top for later reuse" (encoded as -1).
    """
    ints: list[int] = []
    cur = 0
    for ch in chars:
        if ch == "Z":
            ints.append(-1)
        elif "A" <= ch <= "T":
            ints.append(20 * cur + ord(ch) - 65)  # ord('A') == 65
            cur = 0
        elif "U" <= ch <= "Y":
            cur = 5 * cur + ord(ch) - 84  # ord('U') == 85
    return ints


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

        v_scopes: list[set[str]] = [set()]
        f_scopes: list[list[tuple[str, str]]] = [[]]  # (var, label) per scope
        e_scopes: list[list[tuple[tuple[str, ...], str]]] = [[]]  # (stmt, label)
        arities: dict[str, int] = {}

        i = 0
        n = len(tokens)
        while i < n:
            tok = tokens[i]
            if tok == "${":
                v_scopes.append(set())
                f_scopes.append([])
                e_scopes.append([])
                i += 1
            elif tok == "$}":
                v_scopes.pop()
                f_scopes.pop()
                e_scopes.pop()
                i += 1
            elif tok in ("$c", "$v", "$d"):
                j = i + 1
                while j < n and tokens[j] != "$.":
                    if tok == "$v":
                        v_scopes[-1].add(tokens[j])
                    j += 1
                i = j + 1
            elif tok == "$f":
                label = tokens[i - 1]
                var = tokens[i + 2]
                f_scopes[-1].append((var, label))
                arities[label] = 0
                i = self._skip_to_end(tokens, i + 3, n)
            elif tok == "$e":
                label = tokens[i - 1]
                stmt = [tokens[i + 1]]
                j = i + 2
                while j < n and tokens[j] != "$.":
                    stmt.append(tokens[j])
                    j += 1
                e_scopes[-1].append((tuple(stmt), label))
                arities[label] = 0
                i = j + 1
            elif tok in ("$a", "$p"):
                label = tokens[i - 1]
                stmt = [tokens[i + 1]]
                j = i + 2
                proof_tokens: list[str] | None = None
                while j < n and tokens[j] not in ("$.", "$="):
                    stmt.append(tokens[j])
                    j += 1
                if j < n and tokens[j] == "$=":
                    j += 1
                    start = j
                    while j < n and tokens[j] != "$.":
                        j += 1
                    proof_tokens = tokens[start:j]
                i = j + 1 if j < n else n

                flabels, elabels = self._mandatory(v_scopes, f_scopes, e_scopes, stmt)
                arities[label] = len(flabels) + len(elabels)

                proof = None
                if tok == "$p" and proof_tokens is not None:
                    proof = self._expand_proof(proof_tokens, flabels, elabels, arities)

                yield {
                    "id": f"{self.dataset}-metamath-{label}",
                    "prover": "metamath",
                    "dataset": self.dataset,
                    "theorem_name": label,
                    "statement": " ".join(stmt),
                    "proof": proof,
                    "imports": [],
                    "assertion_type": "axiom" if tok == "$a" else "theorem",
                    "source": {"file": str(path)},
                }
            else:
                i += 1

    @staticmethod
    def _skip_to_end(tokens: list[str], start: int, n: int) -> int:
        j = start
        while j < n and tokens[j] != "$.":
            j += 1
        return j + 1

    @staticmethod
    def _mandatory(
        v_scopes: list[set[str]],
        f_scopes: list[list[tuple[str, str]]],
        e_scopes: list[list[tuple[tuple[str, ...], str]]],
        stmt: list[str],
    ) -> tuple[list[str], list[str]]:
        """Return (f_labels, e_labels) for the assertion's mandatory hypotheses."""
        all_vars: set[str] = set()
        for scope in v_scopes:
            all_vars |= scope

        e_hyps = [item for scope in e_scopes for item in scope]  # outer -> inner
        mand_vars = {tok for stmt_e, _ in e_hyps for tok in stmt_e if tok in all_vars}
        mand_vars |= {tok for tok in stmt if tok in all_vars}

        f_labels: list[str] = []
        used: set[str] = set()
        for scope in f_scopes:  # outer -> inner
            for var, label in scope:
                if var in mand_vars and var not in used:
                    f_labels.append(label)
                    used.add(var)

        e_labels = [label for _, label in e_hyps]
        return f_labels, e_labels

    @staticmethod
    def _expand_proof(
        proof_tokens: list[str],
        f_labels: list[str],
        e_labels: list[str],
        arities: dict[str, int],
    ) -> str:
        """Expand a (possibly compressed) proof into a flat label sequence."""
        if not proof_tokens or proof_tokens[0] != "(":
            return " ".join(proof_tokens)

        idx = proof_tokens.index(")")
        plabels = f_labels + e_labels + proof_tokens[1:idx]
        ints = decode_compressed("".join(proof_tokens[idx + 1:]))

        stack: list[list[str]] = []
        saved: list[list[str]] = []
        for pi in ints:
            if pi == -1:
                saved.append(list(stack[-1]))
            elif pi < len(plabels):
                lab = plabels[pi]
                arity = arities.get(lab, 0)
                popped: list[list[str]] = []
                for _ in range(arity):
                    if stack:
                        popped.append(stack.pop())
                popped.reverse()
                seq = [x for part in popped for x in part] + [lab]
                stack.append(seq)
            else:
                stack.append(list(saved[pi - len(plabels)]))
        return " ".join(stack[-1]) if stack else ""
