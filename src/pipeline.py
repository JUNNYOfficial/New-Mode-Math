"""Pipeline orchestration: raw -> adapters -> cleaning stages -> JSONL."""

from __future__ import annotations

import json
from pathlib import Path

from . import stages
from .adapters import get_adapter


def clean(
    dataset_entry: dict,
    raw_path: str | Path,
    out_path: str | Path,
    stage_names: list[str] | None = None,
    options: dict | None = None,
    adapter_name: str | None = None,
) -> dict:
    """Run the cleaning pipeline and write unified records as JSONL.

    Returns a stats dict summarizing per-stage drops and the output count.
    """
    stage_names = stage_names or list(stages.STAGE_ORDER)
    options = options or {}

    adapter = get_adapter(dataset_entry, adapter_name)
    records = adapter.iter_records(Path(raw_path))

    stats: dict = {"dataset": dataset_entry["name"], "raw": str(raw_path)}
    for name in stage_names:
        records = stages.run_stage(name, records, stats, options)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    written = 0
    with open(out, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1

    stats["output.records"] = written
    stats["output.path"] = str(out)
    return stats


def validate_file(path: str | Path) -> dict:
    """Validate an existing JSONL file against the unified schema."""
    from . import schema as schema_mod

    total = 0
    invalid = 0
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            total += 1
            record = json.loads(line)
            errors = schema_mod.validate_record(record)
            if errors:
                invalid += 1
                print(f"{path}:{lineno}: {'; '.join(errors)}")
    return {"total": total, "invalid": invalid}
