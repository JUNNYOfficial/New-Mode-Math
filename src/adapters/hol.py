"""HOL Light / HOL4 parquet adapter (phanerozoic datasets).

Reads a parquet file with columns: statement, proof, type, symbolic_name,
library, filename, imports, deps, docstring, source_url, commit. Maps directly
to the unified schema. The `type` column is normalized to
theorem/definition/axiom.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

from .base import Adapter

_THEOREM = {"theorem", "prove", "prove_by_refinement", "store_thm", "tac_proof"}
_DEFINITION = {"definition", "define", "new_definition", "new_recursive_definition",
               "new_infix_definition", "new_type_definition", "spec", "inductive"}
_AXIOM = {"new_axiom", "axiom"}


def _kind(type_: str | None) -> str:
    t = (type_ or "").lower()
    if t in _THEOREM:
        return "theorem"
    if t in _DEFINITION:
        return "definition"
    if t in _AXIOM:
        return "axiom"
    return "theorem"


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    # numpy arrays (object dtype) and other array-likes
    if hasattr(value, "tolist"):
        inner = value.tolist()
        if isinstance(inner, list):
            return [str(v) for v in inner]
        return [str(inner)]
    return [str(value)]


class HolAdapter(Adapter):
    name = "hol"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["other"]
        self.prover = dataset_entry.get("prover") or provers[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        import pyarrow.parquet as pq

        source = Path(source)
        paths = sorted(source.glob("*.parquet")) if source.is_dir() else [source]
        for path in paths:
            df = pq.read_table(str(path)).to_pandas()
            for row in df.to_dict("records"):
                yield self._map(row)

    def _map(self, row: dict) -> dict:
        proof = (row.get("proof") or "").strip()
        return {
            "prover": self.prover,
            "dataset": self.dataset,
            "theorem_name": row.get("symbolic_name") or "",
            "statement": (row.get("statement") or "").strip(),
            "proof": proof or None,
            "imports": _as_list(row.get("imports")),
            "assertion_type": _kind(row.get("type")),
            "source": {
                "file": row.get("filename") or "",
                "library": row.get("library") or "",
                "source_url": row.get("source_url") or "",
                "commit": row.get("commit") or "",
            },
        }
