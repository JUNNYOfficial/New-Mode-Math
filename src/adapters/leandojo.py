"""LeanDojo benchmark adapter.

Reads `corpus.jsonl` (each line = a file with `path`, `imports`, `premises`)
and emits one record per theorem declaration. The benchmark `code` field is the
declaration statement (signature) only; proof bodies are split off when a
top-level `:=` is present (rare in the benchmark). Statement-only records have
proof=null and are kept via `no_require_proof`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files


def _split_signature(code: str) -> tuple[str, str | None]:
    depth = 0
    in_str = False
    esc = False
    for i, ch in enumerate(code):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ":" and i + 1 < len(code) and code[i + 1] == "=" and depth == 0:
            return code[:i].strip(), code[i + 2:].strip()
    return code.strip(), None


class LeanDojoAdapter(Adapter):
    name = "leandojo"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["lean3"]
        self.prover = dataset_entry.get("prover") or provers[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, ("corpus.jsonl",)):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    obj = json.loads(line)
                    file_path = obj.get("path", "")
                    for p in obj.get("premises", []):
                        if p.get("kind") != "theorem":
                            continue
                        code = p.get("code") or ""
                        statement, proof = _split_signature(code)
                        yield {
                            "prover": self.prover,
                            "dataset": self.dataset,
                            "theorem_name": p.get("full_name", ""),
                            "statement": statement,
                            "proof": proof,
                            "imports": obj.get("imports") or [],
                            "assertion_type": "theorem",
                            "source": {"file": file_path, "full_name": p.get("full_name", "")},
                        }
