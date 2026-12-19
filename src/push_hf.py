"""Push cleaned data to a HuggingFace dataset repository.

Builds a single uniform-schema parquet dataset with the 7 per-source splits and
(optionally) the hash-based train/valid/test splits, then pushes it with
`datasets.DatasetDict.push_to_hub` and uploads a generated dataset card.

Run: python3 -m src push-hf --repo-id AperLumen/theorem-proving-corpus

Requires the optional `datasets` package (which pulls in `huggingface_hub` and
`pyarrow`). Set `HF_ENDPOINT=https://hf-mirror.com` (or pass `--endpoint`) to
route through a mirror when huggingface.co is unreachable.
"""

from __future__ import annotations

import gzip
import io
import json
import os
import subprocess
from pathlib import Path

from .registry import load_datasets

PROCESSED = Path("data/processed")
SPLITS = Path("data/splits")
STATS = Path("data/stats.json")

# Uniform 14-column schema. Nested `source` and `imports` are flattened to JSON
# strings so every split shares exactly the same schema.
CANONICAL_FIELDS = [
    "id", "prover", "dataset", "theorem_name", "statement", "statement_nl",
    "proof", "imports", "source", "license", "assertion_type",
    "proof_len", "num_steps", "field",
]
INT_FIELDS = {"proof_len", "num_steps"}

_TAGS = ["ai4science", "formal-proofs", "theorem-proving"]

_LICENSE_TEXT = """Mixed licenses.

This dataset aggregates multiple upstream corpora under their respective licenses
(Apache-2.0, MIT, CC0-1.0, CeCILL-B, BSD-3-Clause, LGPL, and per-record SPDX for
coq-facts-props-proofs). See SOURCES.md and the per-record `license` field.

Source code in the project repository is licensed GPL-2.0; data files follow their
upstream licenses independently.
"""


def _features():
    from datasets import Features, Value

    return Features({
        k: (Value("int64") if k in INT_FIELDS else Value("string"))
        for k in CANONICAL_FIELDS
    })


def _normalize(record: dict) -> dict:
    record = dict(record)
    if isinstance(record.get("source"), (dict, list)):
        record["source"] = json.dumps(record["source"], ensure_ascii=False)
    if isinstance(record.get("imports"), list):
        record["imports"] = json.dumps(record["imports"], ensure_ascii=False)

    out: dict = {}
    for key in CANONICAL_FIELDS:
        value = record.get(key)
        if key in INT_FIELDS:
            out[key] = int(value) if value is not None else None
        elif value is not None and not isinstance(value, str):
            out[key] = str(value)
        else:
            out[key] = value
    return out


def _iter_records(path: Path):
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield _normalize(json.loads(line))


def _source_files() -> dict[str, Path]:
    sources: dict[str, Path] = {}
    for path in sorted(PROCESSED.glob("*.jsonl.gz")):
        name = path.name[:-len(".jsonl.gz")] if path.name.endswith(".jsonl.gz") else path.stem
        if name in ("near_dedup",):
            continue
        sources[name] = path
    return sources


def _project_url() -> str:
    try:
        out = subprocess.check_output(
            ["git", "config", "--get", "remote.origin.url"], text=True
        ).strip()
        return out[:-4] if out.endswith(".git") else out
    except Exception:
        return ""


def _fmt(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def build_card(repo_id: str, source_names: list[str], include_splits: bool = True) -> str:
    """Generate a dataset card from the registry and data/stats.json."""
    registry = {e["name"]: e for e in load_datasets()}
    stats = json.loads(STATS.read_text(encoding="utf-8")) if STATS.exists() else {}
    meta = None
    if include_splits and (SPLITS / "meta.json").exists():
        meta = json.loads((SPLITS / "meta.json").read_text(encoding="utf-8"))

    datasets = stats.get("datasets", {})
    total = stats.get("total_records", 0)
    pretty = repo_id.split("/")[-1]
    provers = sorted({p for n in source_names for p in registry.get(n, {}).get("provers", [])})
    tags = sorted(set(_TAGS) | set(provers))
    size_cat = "100K<n<1M" if total < 1_000_000 else "1M<n<10M"

    split_rows = []
    if meta:
        counts = meta.get("counts", {})
        for split, desc in [
            ("train", "90% hash-based split (all sources merged)"),
            ("valid", "5% hash-based split"),
            ("test", "5% hash-based split"),
        ]:
            split_rows.append(f"| {split} | {counts.get(split, 0)} | {desc} |")
    for name in source_names:
        split_rows.append(
            f"| {name.replace('-', '_')} | {datasets.get(name, {}).get('records', 0)} | source dataset |"
        )

    src_rows = []
    for name in source_names:
        e = registry.get(name, {})
        url = e.get("url", "")
        src_rows.append(
            f"| {name} | {datasets.get(name, {}).get('records', 0)} | {e.get('license', '')} | "
            f"[{url}]({url}) | {e.get('description', '')} |"
        )

    sum_rows = []
    for name in source_names:
        d = datasets.get(name, {})
        pl = d.get("proof_len", {})
        ns = d.get("num_steps", {})
        sum_rows.append(
            f"| {name} | {d.get('records', 0)} | {d.get('prover', '')} | {d.get('with_proof', 0)} | "
            f"{_fmt(pl.get('median', ''))} ({_fmt(pl.get('min', ''))}–{_fmt(pl.get('max', ''))}) | "
            f"{_fmt(ns.get('median', ''))} ({_fmt(ns.get('min', ''))}–{_fmt(ns.get('max', ''))}) |"
        )

    field_rows = []
    lic_rows = []
    for name in source_names:
        d = datasets.get(name, {})
        for k, v in sorted(d.get("field", {}).items(), key=lambda kv: -kv[1]):
            field_rows.append(f"| {name} | {k} | {v} |")
        for k, v in sorted(d.get("license", {}).items(), key=lambda kv: -kv[1]):
            lic_rows.append(f"| {name} | {k} | {v} |")

    project_url = _project_url()
    lines = [
        "---",
        "license: other",
        "task_categories:",
        "- text-generation",
        "language:",
        "- en",
        f"pretty_name: {pretty}",
        "size_categories:",
        f"- {size_cat}",
        "tags:",
        *[f"- {t}" for t in tags],
        "---",
        "",
        f"# {pretty}",
        "",
        "Cleaned formal theorem-proving corpus for AI-for-Science, spanning Lean / Coq / "
        "Metamath / Isabelle. Every record is normalized to a unified schema with "
        "`statement`, `proof`, `prover`, `field` and a per-record `license`.",
        "",
        "## Splits",
        "",
        "| split | records | description |",
        "| --- | --- | --- |",
        *split_rows,
        "",
        "## Data sources",
        "",
        "| dataset | records | license | source | description |",
        "| --- | --- | --- | --- | --- |",
        *src_rows,
        "",
        "## Statistics",
        "",
        f"**Total records: {total}**",
        "",
        "| dataset | records | prover | with_proof | proof_len median (min–max) | num_steps median (min–max) |",
        "| --- | --- | --- | --- | --- | --- |",
        *sum_rows,
        "",
        "### Field distribution",
        "",
        "| dataset | field | count |",
        "| --- | --- | --- |",
        *field_rows,
        "",
        "### License distribution",
        "",
        "| dataset | license | count |",
        "| --- | --- | --- |",
        *lic_rows,
        "",
        "## Unified schema (key fields)",
        "",
        "| field | description |",
        "| --- | --- |",
        "| `id` | stable unique id |",
        "| `prover` | lean4 / lean3 / coq / metamath / isabelle |",
        "| `dataset` | source dataset name |",
        "| `statement` | formal statement |",
        "| `proof` | proof (label sequence / script / natural language) |",
        "| `proof_len` / `num_steps` | proof length / step count |",
        "| `field` | math domain tag |",
        "| `license` | source license |",
        "",
        "## Usage",
        "",
        "```python",
        "from datasets import load_dataset",
        f'all = load_dataset("{repo_id}")',
        f'train = load_dataset("{repo_id}", split="train")',
        f'setmm = load_dataset("{repo_id}", split="setmm")',
        "```",
        "",
        "## License",
        "",
        "Mixed: each record carries its upstream `license`. Code repo is GPL-2.0; data files follow their own licenses.",
        "",
        "## Links",
        "",
    ]
    if project_url:
        lines.append(f"- Project repo: {project_url}")
    lines.append("")
    return "\n".join(lines)


def push(
    repo_id: str,
    token: str | None = None,
    endpoint: str | None = None,
    private: bool = False,
    include_splits: bool = True,
    no_card: bool = False,
) -> dict[str, int]:
    """Push source + split datasets to `repo_id` and return split row counts."""
    from datasets import Dataset, DatasetDict
    from huggingface_hub import HfApi

    token = token or os.environ.get("HF_TOKEN")
    if endpoint:
        os.environ["HF_ENDPOINT"] = endpoint

    features = _features()
    splits: dict[str, Dataset] = {}
    source_names = []
    for name, path in sorted(_source_files().items()):
        ds = Dataset.from_generator(_iter_records, gen_kwargs={"path": path}, features=features)
        splits[name.replace("-", "_")] = ds
        source_names.append(name)

    if include_splits:
        for split in ("train", "valid", "test"):
            path = SPLITS / f"{split}.jsonl.gz"
            if path.exists():
                ds = Dataset.from_generator(_iter_records, gen_kwargs={"path": path}, features=features)
                splits[split] = ds

    DatasetDict(splits).push_to_hub(repo_id, token=token, private=private)

    if not no_card:
        card = build_card(repo_id, source_names, include_splits=include_splits)
        api = HfApi(token=token, endpoint=endpoint)
        api.upload_file(
            path_or_fileobj=io.BytesIO(card.encode("utf-8")),
            path_in_repo="README.md",
            repo_id=repo_id,
            repo_type="dataset",
            commit_message="update dataset card",
        )
        api.upload_file(
            path_or_fileobj=io.BytesIO(_LICENSE_TEXT.encode("utf-8")),
            path_in_repo="LICENSE",
            repo_id=repo_id,
            repo_type="dataset",
            commit_message="add license note",
        )

    return {name: ds.num_rows for name, ds in splits.items()}


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="push cleaned data to a HuggingFace dataset repo")
    parser.add_argument("--repo-id", required=True, help="target repo, e.g. user/theorem-corpus")
    parser.add_argument("--token", default=None, help="HF token (default: HF_TOKEN env or cached login)")
    parser.add_argument("--endpoint", default=None, help="HF endpoint (default: HF_ENDPOINT env or huggingface.co)")
    parser.add_argument("--private", action="store_true", help="create a private repo")
    parser.add_argument("--no-splits", action="store_true", help="skip train/valid/test splits")
    parser.add_argument("--no-card", action="store_true", help="skip custom card + LICENSE upload")
    args = parser.parse_args(argv)

    result = push(
        args.repo_id,
        token=args.token,
        endpoint=args.endpoint,
        private=args.private,
        include_splits=not args.no_splits,
        no_card=args.no_card,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
