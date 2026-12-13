"""Ingest adapters: turn raw dataset files into unified-schema records."""

from .base import Adapter
from .jsonl import JsonlAdapter
from .metamath import MetamathAdapter

__all__ = ["Adapter", "JsonlAdapter", "MetamathAdapter", "get_adapter"]


def get_adapter(dataset_entry: dict) -> Adapter:
    name = dataset_entry.get("adapter", "jsonl")
    if name == "jsonl":
        return JsonlAdapter(dataset_entry)
    if name == "metamath":
        return MetamathAdapter(dataset_entry["name"])
    raise ValueError(
        f"unknown adapter {name!r} for dataset {dataset_entry['name']!r} "
        "(implement a new adapter under src/adapters/)"
    )
