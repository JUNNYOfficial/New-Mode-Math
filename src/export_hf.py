"""Export cleaned JSONL data to HuggingFace `datasets`-compatible parquet.

Produces `data/hf/<name>.parquet` for each source dataset, a combined
`data/hf/all.parquet`, and `data/hf/dataset_info.json`.

To keep a single uniform schema across all sources, the nested `source`
(struct) and `imports` (list) fields are stored as JSON strings. Load with:

    from datasets import load_dataset
    ds = load_dataset("parquet", data_files="data/hf/all.parquet", split="train")

Requires pyarrow.
"""

from __future__ import annotations

import json
from pathlib import Path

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
]


def _normalize_table(table: pa.Table) -> pa.Table:
    arrays: list[pa.Array] = []
    names: list[str] = []
    for name, typ in CANONICAL:
        if name in table.column_names:
            arr = table[name]
            if arr.type != typ:
                arr = arr.cast(typ)
        else:
            arr = pa.nulls(table.num_rows, type=typ)
        arrays.append(arr)
        names.append(name)
    return pa.Table.from_arrays(arrays, names=names)


def _normalize(record: dict) -> dict:
    record = dict(record)
    if isinstance(record.get("source"), (dict, list)):
        record["source"] = json.dumps(record["source"], ensure_ascii=False)
    if isinstance(record.get("imports"), list):
        record["imports"] = json.dumps(record["imports"], ensure_ascii=False)
    return record


def export(processed: Path = PROCESSED_DIR, out: Path = HF_DIR) -> dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    tables: dict[str, pa.Table] = {}

    for name, paths in sorted(collect(processed).items()):
        records = [_normalize(json.loads(line)) for line in iter_lines(paths)]
        table = _normalize_table(pa.Table.from_pylist(records))
        pq.write_table(table, str(out / f"{name}.parquet"))
        tables[name] = table

    combined = pa.concat_tables(list(tables.values()))
    pq.write_table(combined, str(out / "all.parquet"))

    info = {
        "description": DESCRIPTION,
        "license": "mixed (see per-record 'license' field and SOURCES.md)",
        "total_num_rows": int(combined.num_rows),
        "splits": {
            name: {"file_name": f"{name}.parquet", "num_examples": int(t.num_rows)}
            for name, t in tables.items()
        },
        "combined": {
            "file_name": "all.parquet",
            "num_examples": int(combined.num_rows),
        },
    }
    (out / "dataset_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    result = {name: int(t.num_rows) for name, t in tables.items()}
    result["all"] = int(combined.num_rows)
    return result


def main(argv: list[str] | None = None) -> None:
    result = export()
    for name, count in result.items():
        print(f"{name}: {count}")
    print(f"written to {HF_DIR}/")


if __name__ == "__main__":
    main()
