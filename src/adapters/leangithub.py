"""Lean-GitHub adapter: tactic-level Lean 4 proofs grouped into theorems.

Reads `lean-github.parquet` (columns url/commit/file_path/full_name/start/end/
tactic/state_before/state_after) and groups consecutive tactic steps by
(url, commit, file_path, full_name) into theorem-level records: the statement is the
initial `state_before` goal, the proof is the ordered tactic sequence.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files


def _start_key(value) -> tuple[int, int]:
    """Parse a '[line, col]' string into a sortable tuple."""
    if isinstance(value, str):
        parts = value.strip("[]").split(",")
        if len(parts) == 2:
            try:
                return (int(parts[0]), int(parts[1]))
            except ValueError:
                pass
    return (0, 0)


class LeanGithubAdapter(Adapter):
    name = "leangithub"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        self.prover = "lean4"

    def iter_records(self, source: Path) -> Iterator[dict]:
        import pyarrow.parquet as pq

        source = Path(source)
        path = source / "lean-github.parquet" if source.is_dir() else source
        df = pq.read_table(str(path)).to_pandas()

        grouped = df.groupby(["url", "commit", "file_path", "full_name"], sort=False, dropna=False)
        for (url, commit, file_path, name), grp in grouped:
            grp = grp.sort_values("start", key=lambda s: s.map(_start_key))
            tactics = [t for t in grp["tactic"].tolist() if isinstance(t, str) and t.strip()]
            statement = grp["state_before"].iloc[0] or ""
            yield {
                "prover": self.prover,
                "dataset": self.dataset,
                "theorem_name": name,
                "statement": statement.strip(),
                "proof": "\n".join(tactics).strip() or None,
                "imports": [],
                "assertion_type": "theorem",
                "source": {
                    "repo": url,
                    "file": file_path,
                    "commit": commit if isinstance(commit, str) else "",
                },
            }
