#!/usr/bin/env python3
"""Upload cleaned JSONL corpora to a Hugging Face dataset repository.

This is an optional release tool. The core pipeline stays stdlib-only; this
script depends only on ``huggingface_hub`` (``pip install huggingface_hub``).

Authentication uses, in order: ``--token``, the ``HF_TOKEN`` environment
variable, or the token cached by ``huggingface-cli login``.

Examples::

    HF_TOKEN=hf_xxx python scripts/upload_to_hf.py --repo-id your-org/theorem-corpus
    python scripts/upload_to_hf.py --repo-id your-org/theorem-corpus --dir data/processed --private
    HF_ENDPOINT=https://hf-mirror.com python scripts/upload_to_hf.py --repo-id your-org/theorem-corpus
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

try:
    from huggingface_hub import HfApi, get_token
except ImportError:  # pragma: no cover - depends on optional dependency
    print("huggingface_hub is not installed. Run: pip install huggingface_hub", file=sys.stderr)
    sys.exit(1)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "data" / "processed"
REGISTRY = ROOT / "configs" / "datasets.json"

DATA_SUFFIXES = {".jsonl", ".json", ".parquet", ".csv", ".tsv", ".arrow"}
LINE_SUFFIXES = {".jsonl", ".json", ".csv", ".tsv"}


def resolve_token(token: str | None) -> str:
    if token:
        return token
    cached = get_token()
    if cached:
        return cached
    print("No Hugging Face token found. Set HF_TOKEN, run `huggingface-cli login`,", file=sys.stderr)
    print("or pass --token. Get one at https://huggingface.co/settings/tokens", file=sys.stderr)
    sys.exit(1)


def _load_registry() -> dict[str, dict]:
    if not REGISTRY.exists():
        return {}
    try:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {entry["name"]: entry for entry in data.get("datasets", [])}


def _count_lines(path: Path) -> int:
    with open(path, encoding="utf-8", errors="ignore") as f:
        return sum(1 for _ in f)


def _human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024.0:
            return f"{int(num)} B" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def _size_bucket(n: int) -> str:
    if n < 1_000:
        return "n<1K"
    if n < 10_000:
        return "1K<n<10K"
    if n < 100_000:
        return "10K<n<100K"
    if n < 1_000_000:
        return "100K<n<1M"
    if n < 10_000_000:
        return "1M<n<10M"
    if n < 100_000_000:
        return "10M<n<100M"
    if n < 1_000_000_000:
        return "100M<n<1B"
    return "n>1B"


def _yaml_scalar(value: str) -> str:
    value = str(value)
    if any(ch in value for ch in ':,[]{}#&*!|>\'"%@`'):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return value


def build_card(files: list[Path], repo_id: str) -> str:
    """Generate a minimal dataset card with YAML frontmatter."""
    registry = _load_registry()
    licenses: set[str] = set()
    provers: set[str] = set()
    total_rows = 0

    for f in files:
        entry = registry.get(f.stem)
        if entry:
            if entry.get("license"):
                licenses.add(str(entry["license"]))
            provers.update(entry.get("provers", []))
        if f.suffix.lower() in LINE_SUFFIXES:
            try:
                total_rows += _count_lines(f)
            except OSError:
                pass

    tags = {"formal-proofs", "theorem-proving", "ai4science", *sorted(provers)}
    pretty = repo_id.split("/")[-1]
    license_val = ", ".join(sorted(licenses)) if licenses else "other"

    lines = [
        "---",
        f"license: {_yaml_scalar(license_val)}",
        "task_categories:",
        "- text-generation",
        "language:",
        "- en",
        f"pretty_name: {_yaml_scalar(pretty)}",
        "size_categories:",
        f"- {_size_bucket(total_rows)}",
        "tags:",
        *[f"- {_yaml_scalar(t)}" for t in sorted(tags)],
        "---",
        "",
        f"# {pretty}",
        "",
        "Cleaned formal theorem-proving corpus, normalized to the unified schema in "
        "`schema/theorem.schema.json`. Only license-clean sources are included.",
        "",
        "## Files",
        "",
        "| file | records | size |",
        "| --- | --- | --- |",
    ]
    for f in files:
        records = str(_count_lines(f)) if f.suffix.lower() in LINE_SUFFIXES else "?"
        lines.append(f"| {f.name} | {records} | {_human_size(f.stat().st_size)} |")
    lines += [
        "",
        "## License",
        "",
        "See per-dataset licenses in `configs/datasets.json`. Only license-clean sources are included.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="upload_to_hf",
        description="Upload a directory of cleaned data to a Hugging Face dataset repo.",
    )
    parser.add_argument("--repo-id", required=True, help="target repo, e.g. your-org/theorem-corpus")
    parser.add_argument("--dir", default=str(DEFAULT_DIR), help="directory to upload (default: data/processed)")
    parser.add_argument("--token", default=None, help="HF token (default: HF_TOKEN env or cached login)")
    parser.add_argument(
        "--endpoint",
        default=os.environ.get("HF_ENDPOINT", "https://huggingface.co"),
        help="HF endpoint (default: HF_ENDPOINT env or huggingface.co; use https://hf-mirror.com in mainland)",
    )
    parser.add_argument("--private", action="store_true", help="create a private repo")
    parser.add_argument("--no-readme", action="store_true", help="do not generate a dataset card")
    parser.add_argument("--message", default="Upload cleaned theorem corpus", help="commit message")
    args = parser.parse_args(argv)

    token = resolve_token(args.token)
    api = HfApi(token=token, endpoint=args.endpoint)

    src = Path(args.dir)
    if not src.is_dir():
        print(f"Directory not found: {src}", file=sys.stderr)
        sys.exit(1)

    files = sorted(
        p for p in src.iterdir() if p.is_file() and p.suffix.lower() in DATA_SUFFIXES
    )
    if not files:
        print(f"No data files (.jsonl/.parquet/...) found in {src}", file=sys.stderr)
        sys.exit(1)

    print(f"Creating dataset repo: {args.repo_id}")
    api.create_repo(args.repo_id, repo_type="dataset", private=args.private, exist_ok=True)

    readme = src / "README.md"
    if not args.no_readme and not readme.exists():
        readme.write_text(build_card(files, args.repo_id), encoding="utf-8")
        print(f"Generated dataset card -> {readme}")

    print(f"Uploading {len(files)} data file(s) from {src} ...")
    api.upload_folder(
        repo_id=args.repo_id,
        repo_type="dataset",
        folder_path=str(src),
        commit_message=args.message,
    )
    print(f"Done: https://huggingface.co/datasets/{args.repo_id}")


if __name__ == "__main__":
    main()
