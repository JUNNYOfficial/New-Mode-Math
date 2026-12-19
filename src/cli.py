"""Command-line interface: list datasets, clean raw data, validate output."""

from __future__ import annotations

import argparse
import json

from . import download as download_module
from . import pipeline
from . import stages
from .registry import get_dataset, load_datasets


def _split(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [part.strip() for part in value.split(",") if part.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="theorem-ds",
        description="AI4Science formal theorem-proving dataset repository CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ls = sub.add_parser("list-datasets", help="list registered datasets")
    ls.add_argument("--json", action="store_true", help="print raw JSON")

    clean = sub.add_parser("clean", help="run the cleaning pipeline on a raw dataset")
    clean.add_argument("--dataset", required=True, help="dataset name from configs/datasets.json")
    clean.add_argument("--raw", required=True, help="path to raw source file/dir")
    clean.add_argument("--out", required=True, help="output JSONL path")
    clean.add_argument("--adapter", default=None, help="override the registry adapter")
    clean.add_argument(
        "--stages",
        default=",".join(stages.STAGE_ORDER),
        help="comma-separated stage order (default: all in default order)",
    )
    clean.add_argument(
        "--require-proof",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="drop records without a proof (disable for statement-only benchmarks)",
    )
    clean.add_argument("--min-statement-len", type=int, default=0, help="drop short statements")
    clean.add_argument("--allowed-provers", help="comma-separated provers to keep")
    clean.add_argument("--license", dest="allowed_licenses", help="comma-separated licenses to keep")
    clean.add_argument("--field", dest="allowed_fields", help="comma-separated math fields to keep")
    clean.add_argument("--min-steps", type=int, default=None, help="drop records with fewer proof steps")
    clean.add_argument("--max-steps", type=int, default=None, help="drop records with more proof steps")
    clean.add_argument("--drop-trivial", action="store_true", help="drop single-tactic trivial proofs (by simp/by refl/auto...)")
    clean.add_argument("--ascii-only", action="store_true", help="drop non-ASCII statements")
    clean.add_argument("--dedup-key", help="comma-separated fields used for exact dedup")
    clean.add_argument(
        "--dedup-mode",
        choices=["exact", "statement"],
        default="exact",
        help="exact (default) dedups on prover+statement+proof; statement dedups on prover+statement",
    )
    clean.add_argument("--shard-lines", type=int, default=None, help="split output into shards of N records")
    clean.add_argument(
        "--on-error",
        choices=["warn", "drop", "raise"],
        default="warn",
        help="validation error handling",
    )

    validate = sub.add_parser("validate-file", help="validate an existing JSONL output")
    validate.add_argument("--file", required=True, help="JSONL file to validate")

    dl = sub.add_parser("download", help="download raw datasets into data/raw/")
    dl.add_argument("--dataset", action="append", dest="datasets", help="dataset name (repeatable)")
    dl.add_argument("--raw-root", default="data/raw", help="destination root")

    sub.add_parser("stats", help="generate data/stats.json from cleaned data")
    sub.add_parser("export-hf", help="export cleaned data to HuggingFace parquet")
    sub.add_parser("split", help="split cleaned data into train/valid/test")
    rep = sub.add_parser("reproduce", help="one-command full reproduction (download->clean->export)")
    rep.add_argument("--near-dedup", action="store_true",
                     help="run cross-dataset MinHash+LSH near-dedup after cleaning")

    ph = sub.add_parser("push-hf", help="push cleaned data + splits to a HuggingFace dataset repo")
    ph.add_argument("--repo-id", required=True, help="target repo, e.g. user/theorem-corpus")
    ph.add_argument("--token", default=None, help="HF token (default: HF_TOKEN env or cached login)")
    ph.add_argument("--endpoint", default=None, help="HF endpoint (default: HF_ENDPOINT env or huggingface.co)")
    ph.add_argument("--private", action="store_true", help="create a private repo")
    ph.add_argument("--no-splits", action="store_true", help="skip train/valid/test splits")
    ph.add_argument("--no-card", action="store_true", help="skip custom card + LICENSE upload")

    nd = sub.add_parser("near-dedup", help="MinHash+LSH semantic near-duplicate dedup")
    nd.add_argument("--input", action="append", dest="inputs", required=True,
                    help="input .jsonl/.jsonl.gz (repeatable)")
    nd.add_argument("--out", required=True, help="output path (.jsonl.gz)")
    nd.add_argument("--threshold", type=float, default=0.8, help="Jaccard similarity threshold")

    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)

    if args.command == "list-datasets":
        datasets = load_datasets()
        if args.json:
            print(json.dumps(datasets, indent=2, ensure_ascii=False))
            return
        for d in datasets:
            provers = ",".join(d.get("provers", []))
            status = " [EXCLUDED]" if d.get("status") == "excluded" else ""
            print(
                f"{d['name']:<24} [{provers:<34}] {d.get('license', '?')}  {d.get('size_hint', '')}{status}"
            )

    elif args.command == "clean":
        dataset_entry = get_dataset(args.dataset)
        options = {
            "require_proof": args.require_proof,
            "min_statement_len": args.min_statement_len,
            "allowed_provers": _split(args.allowed_provers),
            "allowed_licenses": _split(args.allowed_licenses),
            "allowed_fields": _split(args.allowed_fields),
            "min_steps": args.min_steps,
            "max_steps": args.max_steps,
            "drop_trivial": args.drop_trivial,
            "ascii_only": args.ascii_only,
            "dedup_key": _split(args.dedup_key),
            "dedup_mode": args.dedup_mode,
            "on_error": args.on_error,
        }
        stage_names = [s for s in args.stages.split(",") if s.strip()]
        stats = pipeline.clean(
            dataset_entry,
            args.raw,
            args.out,
            stage_names,
            options,
            adapter_name=args.adapter,
            shard_lines=args.shard_lines,
        )
        print(json.dumps(stats, indent=2, ensure_ascii=False))

    elif args.command == "download":
        results = download_module.download(args.datasets, args.raw_root)
        for name, result in results.items():
            print(f"{name:<24} {result['status']:<6} {result['detail']}")

    elif args.command == "stats":
        from . import stats as stats_module

        stats_module.main()

    elif args.command == "export-hf":
        from . import export_hf as export_module

        export_module.main()

    elif args.command == "split":
        from . import split as split_module

        split_module.main()

    elif args.command == "reproduce":
        from . import reproduce as reproduce_module

        reproduce_module.main(near_dedup=args.near_dedup)

    elif args.command == "push-hf":
        from . import push_hf as push_module

        result = push_module.push(
            args.repo_id,
            token=args.token,
            endpoint=args.endpoint,
            private=args.private,
            include_splits=not args.no_splits,
            no_card=args.no_card,
        )
        print(json.dumps(result, indent=2))

    elif args.command == "near-dedup":
        from .near_dedup import dedup_near
        from pathlib import Path

        result = dedup_near([Path(p) for p in args.inputs], Path(args.out), args.threshold)
        print(json.dumps(result, indent=2))

    elif args.command == "validate-file":
        stats = pipeline.validate_file(args.file)
        print(json.dumps(stats, indent=2, ensure_ascii=False))
