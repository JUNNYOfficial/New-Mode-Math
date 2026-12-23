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
    shard_lines: int | None = None,
) -> dict:
    """Run the cleaning pipeline and write unified records as JSONL.

    If `shard_lines` is set, output is split into `out.part0000`, `out.part0001`,
    ... with up to `shard_lines` records per file.
    """
    stage_names = stage_names or list(stages.STAGE_ORDER)
    options = options or {}

    # Exact historical HOL replay must not add a field absent from the archive.
    if options.get("identity_policy") in {"legacy_v1", "legacy_hol_archive"}:
        dataset_entry = dict(dataset_entry, include_deps=False, include_traces=False)
    adapter = get_adapter(dataset_entry, adapter_name)
    records = adapter.iter_records(Path(raw_path))

    stats: dict = {"dataset": dataset_entry["name"], "raw": str(raw_path)}
    for name in stage_names:
        records = stages.run_stage(name, records, stats, options)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    written = 0
    if shard_lines:
        part = 0
        handle = None
        paths: list[str] = []
        try:
            for i, record in enumerate(records):
                if i % shard_lines == 0:
                    if handle:
                        handle.close()
                    p = Path(f"{out}.part{part:04d}")
                    handle = open(p, "w", encoding="utf-8")
                    paths.append(str(p))
                    part += 1
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                written += 1
        finally:
            if handle:
                handle.close()
        stats["output.path"] = paths
    else:
        with open(out, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                written += 1
        stats["output.path"] = str(out)

    stats["output.records"] = written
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
