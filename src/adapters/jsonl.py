"""Generic JSONL adapter driven by a per-dataset field_map."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from .base import Adapter, iter_files


def _get(raw: dict, path: str):
    """Resolve a dot-path into a (possibly nested) raw JSON object."""
    current = raw
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


class JsonlAdapter(Adapter):
    name = "jsonl"

    def __init__(self, dataset_entry: dict):
        self.dataset = dataset_entry["name"]
        provers = dataset_entry.get("provers") or ["other"]
        self.default_prover = dataset_entry.get("prover") or provers[0]
        self.field_map = dataset_entry.get("field_map") or {}

    def iter_records(self, source: Path) -> Iterator[dict]:
        for path in iter_files(source, (".jsonl", ".json", ".ndjson")):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    raw = json.loads(line)
                    record = self._map(raw)
                    record.setdefault("source", {"file": str(path)})
                    yield record

    def _map(self, raw: dict) -> dict:
        record: dict = {
            "prover": self.default_prover,
            "dataset": self.dataset,
            "imports": [],
        }
        for unified, raw_path in self.field_map.items():
            value = _get(raw, raw_path)
            if value is not None:
                record[unified] = value
        return record
