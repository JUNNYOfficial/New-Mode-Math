"""Export cleaned JSONL data to HuggingFace `datasets`-compatible parquet.

Produces `data/hf/<name>.parquet` for each source dataset, a combined
`data/hf/all.parquet`, and `data/hf/dataset_info.json`.

To keep a single uniform schema across all sources, the nested `source`
(struct), imports, deps, and Lean trace arrays are stored as JSON strings. Load with:

    from datasets import load_dataset
    ds = load_dataset("parquet", data_files="data/hf/all.parquet", split="train")

Requires pyarrow.
"""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .processed import collect, iter_lines

import pyarrow as pa
import pyarrow.parquet as pq

PROCESSED_DIR = Path("data/processed")
HF_DIR = Path("data/hf")

DESCRIPTION = (
    "AI4Science 形式化定理证明语料：跨 Lean / Coq / Metamath 的统一 schema，"
    "每条记录含 statement / proof / proof_len / num_steps / field / license 等字段。"
)

CANONICAL = [
    ("id", pa.string()),
    ("prover", pa.string()),
    ("dataset", pa.string()),
    ("theorem_name", pa.string()),
    ("statement", pa.string()),
    ("statement_nl", pa.string()),
    ("proof", pa.string()),
    ("imports", pa.string()),
    ("source", pa.string()),
    ("license", pa.string()),
    ("assertion_type", pa.string()),
    ("proof_len", pa.int64()),
    ("num_steps", pa.int64()),
    ("field", pa.string()),
    ("deps", pa.string()),
    ("deps_status", pa.string()),
    ("tactics", pa.string()),
    ("premises", pa.string()),
    ("proof_states", pa.string()),
    ("proof_steps", pa.string()),
]


def _normalize(record: dict) -> dict:
    record = dict(record)
    if isinstance(record.get("source"), (dict, list)):
        record["source"] = json.dumps(record["source"], ensure_ascii=False)
    if isinstance(record.get("imports"), list):
        record["imports"] = json.dumps(record["imports"], ensure_ascii=False)
    if isinstance(record.get("deps"), list):
        record["deps"] = json.dumps(record["deps"], ensure_ascii=False)
    for key in ("tactics", "premises", "proof_states", "proof_steps"):
        if record.get(key) is not None:
            if not isinstance(record[key], list):
                raise ValueError(f"{key} must be a JSON array")
            record[key] = json.dumps(record[key], ensure_ascii=False)
    return record


def _batches(paths, batch_size):
    rows = []
    size = 0
    for line in iter_lines(paths):
        rows.append(_normalize(json.loads(line)))
        size += len(line)
        if len(rows) >= batch_size or size >= 8_000_000:
            yield pa.Table.from_pylist(rows, schema=pa.schema(CANONICAL))
            rows = []
            size = 0
    if rows:
        yield pa.Table.from_pylist(rows, schema=pa.schema(CANONICAL))


def export(processed: Path = PROCESSED_DIR, out: Path = HF_DIR,
           batch_size: int = 4096) -> dict[str, int]:
    sources = collect(processed)
    if not sources or "all" in sources or batch_size < 1:
        raise ValueError("Need input datasets, no reserved name 'all', and positive batch_size")
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    schema = pa.schema(CANONICAL)
    with TemporaryDirectory(dir=out) as tmp:
        root = Path(tmp)
        with pq.ParquetWriter(root / "all.parquet", schema) as combined:
            for name, paths in sorted(sources.items()):
                counts[name] = 0
                with pq.ParquetWriter(root / f"{name}.parquet", schema) as writer:
                    for table in _batches(paths, batch_size):
                        writer.write_table(table)
                        combined.write_table(table)
                        counts[name] += table.num_rows
        for path in root.iterdir():
            path.replace(out / path.name)
    total = sum(counts.values())

    info = {
        "description": DESCRIPTION,
        "corpus_kind": "full_archive",
        "training_partitions": "data/splits/meta.json",
        "usage_note": "Full archive includes benchmark/quarantine; use data/splits/train-*.jsonl.gz for training.",
        "license": "mixed (see per-record 'license' field and SOURCES.md)",
        "lean_trace_encoding": "JSON arrays in nullable UTF8 columns; null = unavailable",
        "total_num_rows": total,
        "splits": {
            name: {"file_name": f"{name}.parquet", "num_examples": count}
            for name, count in counts.items()
        },
        "combined": {
            "file_name": "all.parquet",
            "num_examples": total,
        },
    }
    (out / "dataset_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return {**counts, "all": total}


def main(argv: list[str] | None = None) -> None:
    result = export()
    for name, count in result.items():
        print(f"{name}: {count}")
    print(f"written to {HF_DIR}/")


if __name__ == "__main__":
    main()
