"""Adapter for the coq-facts-props-proofs dataset (HuggingFace parquet).

Reads props-proofs.parquet (theorems/lemmas + proofs) and joins info.parquet
(symbolic_name -> SPDX license) to emit unified-schema records with a
per-record license. Requires `pyarrow`.

Facts.parquet (definitions/notations) is intentionally not ingested here;
this adapter targets theorem+proof records.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from .base import Adapter

_HEADER = re.compile(
    r"^\s*(Lemma|Theorem|Proposition|Corollary|Fact|Example|Remark)\s+([^\s:.]+)",
    re.IGNORECASE,
)
_PROOF_PREFIX = re.compile(r"^\s*Proof\.\s*", re.IGNORECASE)
_QED_SUFFIX = re.compile(r"\s*(Qed|Defined|Admitted|Abort)\.\s*$", re.IGNORECASE)


class CoqFactsPropsProofsAdapter(Adapter):
    name = "coq-facts-props-proofs"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["coq"]
        self.prover = dataset_entry.get("prover") or provers[0]

    def iter_records(self, source: Path) -> Iterator[dict]:
        import pyarrow.parquet as pq

        source = Path(source)
        if source.is_dir():
            props_path = source / "props-proofs.parquet"
            info_path = source / "info.parquet"
        else:
            props_path = source
            info_path = source.parent / "info.parquet"

        license_by_repo: dict[str, str] = {}
        if info_path.exists():
            for row in pq.read_table(info_path).to_pylist():
                repo = row.get("symbolic_name") or ""
                license_value = row.get("spdx-id") or "unknown"
                if repo in license_by_repo and license_by_repo[repo] != license_value:
                    raise ValueError(f"Conflicting source licenses: {repo}")
                license_by_repo[repo] = license_value

        table = pq.read_table(props_path)
        for row in table.to_pylist():
            yield self._map(row, license_by_repo)

    def _map(self, row: dict, license_by_repo: dict[str, str]) -> dict:
        proposition = row.get("proposition") or ""
        proof = row.get("proof") or ""
        header = _HEADER.match(proposition)
        symbolic_name = row.get("symbolic_name") or ""

        end = _QED_SUFFIX.search(proof)
        terminator = end.group(1) if end else None
        return {
            "prover": self.prover,
            "dataset": self.dataset,
            "theorem_name": header.group(2) if header else "",
            "statement": proposition.strip(),
            "proof": None if terminator and terminator.lower() in ("admitted", "abort") else _strip_proof(proof),
            "imports": (row.get("imports") or "").split(),
            "assertion_type": header.group(1).lower() if header else "theorem",
            "source": {
                "file": row.get("filename") or "",
                "symbolic_name": symbolic_name,
                "proof_terminator": terminator,
            },
            "license": license_by_repo.get(symbolic_name, "unknown"),
        }


def _strip_proof(proof: str) -> str:
    proof = _PROOF_PREFIX.sub("", proof)
    proof = _QED_SUFFIX.sub("", proof)
    return proof.strip()
