"""Lean Workbook adapter: natural-language <-> Lean 4 problem set.

Each JSON object has `natural_language_statement`, `formal_statement` (a Lean
`theorem ... := by sorry`), `tags`, `split`, and an optional `proof` (list of
tactics). Maps to theorem-level records with prover="lean4"; the proof is the
joined tactic list (None when empty / `by sorry`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files

_NAME = re.compile(r"\btheorem\s+([^\s:(]+)")


class LeanWorkbookAdapter(Adapter):
    name = "leanworkbook"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        self.prover = "lean4"
        self.include_traces = dataset_entry.get("include_traces", True)

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".json",)):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for item in data:
                yield self._map(item, path)

    def _map(self, item: dict, path: Path) -> dict:
        formal = item.get("formal_statement") or ""
        m = _NAME.search(formal)
        proof = item.get("proof") or []
        proof_str = "\n".join(p for p in proof if isinstance(p, str)).strip() or None
        record = {
            "prover": self.prover,
            "dataset": self.dataset,
            "theorem_name": m.group(1) if m else "",
            "statement": formal.strip(),
            "statement_nl": (item.get("natural_language_statement") or "").strip(),
            "proof": proof_str,
            "imports": [],
            "assertion_type": "theorem",
            "source": {
                "file": str(path),
                "split": item.get("split") or "",
                "tags": item.get("tags") or [],
            },
        }
        if self.include_traces and isinstance(item.get("proof"), list):
            if all(isinstance(t, str) for t in item["proof"]):
                record["tactics"] = list(item["proof"])
        return record
