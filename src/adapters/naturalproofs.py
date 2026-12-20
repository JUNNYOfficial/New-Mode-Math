"""NaturalProofs adapter: natural-language theorem statements + proofs.

NaturalProofs (Welleck et al., 2021) is a natural-language mathematical
corpus (ProofWiki, Stacks, and textbook domains). There is no formal proof
system; records are mapped to the unified schema with prover="other".

Each JSON file has the shape ``{"dataset": {"theorems": [...]}}`` where each
theorem carries::

    id, type, label, title, categories, contents (statement paragraphs),
    refs, ref_ids, proofs ([{"contents": [...]}, ...])
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files


def _join(paragraphs) -> str:
    if isinstance(paragraphs, list):
        return " ".join(p for p in paragraphs if isinstance(p, str)).strip()
    return (paragraphs or "").strip()


class NaturalProofsAdapter(Adapter):
    name = "naturalproofs"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        self.prover = "other"

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".json",)):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            theorems = data.get("dataset", {}).get("theorems", [])
            for theorem in theorems:
                if isinstance(theorem, dict):
                    yield self._map(theorem, path)

    def _map(self, theorem: dict, path: Path) -> dict:
        statement = _join(theorem.get("contents"))
        proofs = theorem.get("proofs") or []
        proof = "\n\n".join(
            _join(p.get("contents"))
            for p in proofs
            if isinstance(p, dict)
        ).strip() or None

        return {
            "prover": self.prover,
            "dataset": self.dataset,
            "theorem_name": (theorem.get("label") or theorem.get("title") or "").strip(),
            "statement": statement,
            "statement_nl": statement,
            "proof": proof,
            "imports": [],
            "assertion_type": (theorem.get("type") or "theorem").lower(),
            "source": {"file": str(path), "theorem_id": theorem.get("id")},
        }
