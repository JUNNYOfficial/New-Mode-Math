"""Lean-GitHub adapter: tactic-level Lean 4 proofs grouped into theorems.

Reads `lean-github.parquet` (columns url/commit/file_path/full_name/start/end/
tactic/state_before/state_after) and groups consecutive tactic steps by
(url, commit, file_path, full_name) into theorem-level records: the statement is the
initial `state_before` goal, the proof is the ordered tactic sequence.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

from .base import Adapter
from .lean_trace import trace_fields


def _start_key(value) -> tuple[int, int]:
    """Parse a '[line, col]' string into a sortable tuple."""
    if isinstance(value, str):
        parts = value.strip("[]").split(",")
        if len(parts) == 2:
            try:
                return (int(parts[0]), int(parts[1]))
            except ValueError:
                pass
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, (tuple, list)) and len(value) == 2:
        try:
            return (int(value[0]), int(value[1]))
        except (TypeError, ValueError):
            pass
    return (0, 0)


class LeanGithubAdapter(Adapter):
    name = "leangithub"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        self.prover = "lean4"
        self.include_traces = dataset_entry.get("include_traces", True)

    def iter_records(self, source: Path) -> Iterator[dict]:
        import pyarrow.parquet as pq

        source = Path(source)
        path = source / "lean-github.parquet" if source.is_dir() else source
        df = pq.read_table(str(path)).to_pandas()

        grouped = df.groupby(["url", "commit", "file_path", "full_name"], sort=False, dropna=False)
        for (url, commit, file_path, name), grp in grouped:
            grp = grp.sort_values("start", key=lambda s: s.map(_start_key), kind="stable")
            tactics = [t for t in grp["tactic"].tolist() if isinstance(t, str) and t.strip()]
            statement = grp["state_before"].iloc[0]
            statement = statement if isinstance(statement, str) else ""
            record = {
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
            if self.include_traces:
                steps = []
                for row in grp.to_dict("records"):
                    if not isinstance(row.get("tactic"), str):
                        raise ValueError("Lean-GitHub tactic must be a string")
                    step = {"tactic": row["tactic"]}
                    for key in ("state_before", "state_after"):
                        value = row.get(key)
                        step[key] = value if isinstance(value, str) else None
                    for key in ("start", "end"):
                        value = row.get(key)
                        if hasattr(value, "tolist"):
                            value = value.tolist()
                        step[key] = value if isinstance(value, (str, list, tuple)) else None
                    steps.append(step)
                record.update(trace_fields(steps))
                record["source"]["statement_kind"] = "initial_goal"
                record["source"]["proof_kind"] = "ordered_trace"
            yield record
