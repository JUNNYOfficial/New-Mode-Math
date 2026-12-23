"""Discover cleaned datasets once, keeping all shards of a source together."""

import gzip
import re
from pathlib import Path


def collect(processed: Path) -> dict[str, list[Path]]:
    sources = {}
    shards = {}
    for path in sorted(processed.glob("*.jsonl*")):
        match = re.fullmatch(r"(.+)\.jsonl(?:\.part([0-9]{4,}))?(?:\.gz)?", path.name)
        if not match or not path.is_file():
            continue
        name, part = match.groups()
        if part is None:
            # Prefer plain JSONL when both plain and gzip copies exist.
            sources.setdefault(name, [path])
        else:
            parts = shards.setdefault(name, {})
            if int(part) in parts:
                raise ValueError(f"{name}: duplicate shard {part}")
            parts[int(part)] = path

    for name, parts in shards.items():
        if name in sources:
            raise ValueError(f"{name}: separate whole files and shards before processing")
        if max(parts) != len(parts) - 1:
            raise ValueError(f"{name}: missing shard (numbering starts at 0000)")
        sources[name] = [parts[i] for i in range(len(parts))]
    return sources


def iter_lines(paths: list[Path]):
    for path in paths:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield line.strip()
