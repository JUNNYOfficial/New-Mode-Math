"""Ingest adapters: turn raw dataset files into unified-schema records."""

from __future__ import annotations

from .base import Adapter
from .coq import CoqAdapter
from .coqfacts import CoqFactsPropsProofsAdapter
from .hol import HolAdapter
from .isabelle import IsabelleAdapter
from .jsonl import JsonlAdapter
from .lean import LeanAdapter
from .leandojo import LeanDojoAdapter
from .leangithub import LeanGithubAdapter
from .leanworkbook import LeanWorkbookAdapter
from .metamath import MetamathAdapter
from .mizar import MizarAdapter
from .naturalproofs import NaturalProofsAdapter
from .pisa import PisaAdapter

__all__ = ["Adapter", "CoqAdapter", "CoqFactsPropsProofsAdapter", "HolAdapter", "IsabelleAdapter", "JsonlAdapter", "LeanAdapter", "LeanDojoAdapter", "LeanGithubAdapter", "LeanWorkbookAdapter", "MetamathAdapter", "MizarAdapter", "NaturalProofsAdapter", "PisaAdapter", "get_adapter"]


def get_adapter(dataset_entry: dict, name: str | None = None) -> Adapter:
    name = name or dataset_entry.get("adapter", "jsonl")
    if name == "jsonl":
        return JsonlAdapter(dataset_entry)
    if name == "lean":
        return LeanAdapter(dataset_entry)
    if name == "leandojo":
        return LeanDojoAdapter(dataset_entry)
    if name == "coq":
        return CoqAdapter(dataset_entry)
    if name == "coq-facts-props-proofs":
        return CoqFactsPropsProofsAdapter(dataset_entry)
    if name == "isabelle":
        return IsabelleAdapter(dataset_entry)
    if name == "pisa":
        return PisaAdapter(dataset_entry)
    if name == "metamath":
        return MetamathAdapter(dataset_entry["name"])
    if name == "mizar":
        return MizarAdapter(dataset_entry)
    if name == "naturalproofs":
        return NaturalProofsAdapter(dataset_entry)
    if name == "leanworkbook":
        return LeanWorkbookAdapter(dataset_entry)
    if name == "leangithub":
        return LeanGithubAdapter(dataset_entry)
    if name == "hol":
        return HolAdapter(dataset_entry)
    raise ValueError(
        f"unknown adapter {name!r} for dataset {dataset_entry['name']!r} "
        "(implement a new adapter under src/adapters/)"
    )
