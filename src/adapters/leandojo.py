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
from .lean_trace import trace_fields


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
        self.include_traces = dataset_entry.get("include_traces", True)

    def iter_records(self, source: Path) -> Iterator[dict]:
        # Explicit split JSON only: never sweep benchmark test/validation
        # files into a corpus directory implicitly.
        if source.is_file() and source.suffix == ".json":
            if not self.include_traces:
                raise ValueError("explicit trace input requires include_traces")
            with source.open(encoding="utf-8") as f:
                rows = json.load(f)
            if not isinstance(rows, list):
                raise ValueError("expected a LeanDojo theorem array")
            for row in rows:
                repo = row.get("url") or ""
                if repo.rstrip("/").endswith("/mathlib4") and self.prover != "lean4":
                    raise ValueError("Lean 4 traces require a lean4 dataset entry")
                fields = trace_fields(row["traced_tactics"])
                goal = next((s["before"] for s in fields["proof_states"]
                             if s["before"] is not None), "")
                # The benchmark may omit declaration text. Do not claim an
                # initial proof goal is a fully elaborated declaration.
                statement = row.get("statement") or goal
                proof = "\n".join(fields["tactics"]) or None
                yield {
                    "prover": self.prover, "dataset": self.dataset,
                    "theorem_name": row.get("full_name", ""),
                    "statement": statement, "proof": proof,
                    "assertion_type": "theorem", **fields,
                    "source": {
                        "repo": row.get("url"), "commit": row.get("commit"),
                        "file": row.get("file_path"), "start": row.get("start"),
                        "end": row.get("end"), "benchmark_split": source.stem,
                        "benchmark_strategy": source.parent.name,
                        "statement_kind": "declaration" if row.get("statement") else "initial_goal",
                        "proof_kind": "ordered_trace",
                    },
                }
            return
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
                        record = {
                            "prover": self.prover,
                            "dataset": self.dataset,
                            "theorem_name": p.get("full_name", ""),
                            "statement": statement,
                            "proof": proof,
                            "imports": obj.get("imports") or [],
                            "assertion_type": "theorem",
                            "source": {"file": file_path, "full_name": p.get("full_name", "")},
                        }
                        if self.include_traces and p.get("traced_tactics") is not None:
                            record.update(trace_fields(p["traced_tactics"]))
                            if record["proof"] is None:
                                record["proof"] = "\n".join(record["tactics"]) or None
                                record["source"]["proof_kind"] = "ordered_trace"
                        yield record
