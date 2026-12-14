"""Adapter for PISA (Portal to ISAbelle) extracted data.

PISA extraction produces one JSON per theory with a `translations` list of
`[state, action, proof_level, hammer_results]` triples. `action` starts with
`lemma`/`theorem` for a new statement, and otherwise is a proof step. This
adapter reconstructs theorem-level records (statement + joined proof + steps).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files

_STATEMENT = ("lemma ", "theorem ", "corollary ", "proposition ")


class PisaAdapter(Adapter):
    name = "pisa"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["isabelle"]
        self.prover = dataset_entry.get("prover") or provers[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".json",)):
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            yield from self._reconstruct(data, path)

    def _reconstruct(self, data: dict, path: Path) -> Iterator[dict]:
        theory = data.get("theory_file_path") or str(path)
        current: dict | None = None

        for transition in data.get("translations", []):
            if len(transition) < 3:
                continue
            state, action, proof_level = transition[0], transition[1], transition[2]
            action = (action or "").strip()
            state = (state or "").strip()

            if action.startswith(_STATEMENT) and not action.startswith("lemmas"):
                if current:
                    yield self._emit(current, theory)
                current = {
                    "statement": action,
                    "steps": [],
                }
            elif current is not None and action:
                current["steps"].append(
                    {"state_before": state, "action": action, "proof_level": proof_level}
                )

        if current:
            yield self._emit(current, theory)

    def _emit(self, current: dict, theory: str) -> dict:
        steps = current["steps"]
        return {
            "prover": self.prover,
            "dataset": self.dataset,
            "theorem_name": _extract_name(current["statement"]),
            "statement": current["statement"],
            "proof": " ".join(s["action"] for s in steps) or None,
            "proof_steps": steps,
            "imports": [],
            "assertion_type": "theorem",
            "source": {"file": theory},
        }


def _extract_name(statement: str) -> str:
    # "lemma foo: ..." -> "foo"
    parts = statement.split(None, 2)
    if len(parts) >= 2:
        name = parts[1]
        return name.split(":")[0].strip()
    return ""
