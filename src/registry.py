"""Load and query the dataset registry (configs/datasets.json)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "configs" / "datasets.json"


def load_datasets(path: str | Path | None = None) -> list[dict]:
    with open(path or DEFAULT_PATH, encoding="utf-8") as f:
        return json.load(f)["datasets"]


def get_dataset(name: str, path: str | Path | None = None) -> dict:
    for dataset in load_datasets(path):
        if dataset["name"] == name:
            return dataset
    raise KeyError(f"unknown dataset: {name!r} (run 'python -m src list-datasets')")
