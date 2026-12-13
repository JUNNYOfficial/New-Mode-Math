"""Base class for ingest adapters and file discovery helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator


def iter_files(source: Path, extensions: tuple[str, ...]) -> Iterator[Path]:
    """Yield source files matching `extensions` (recursive if source is a dir)."""
    if source.is_dir():
        for ext in extensions:
            yield from sorted(source.rglob(f"*{ext}"))
    elif source.is_file():
        yield source
    else:
        raise FileNotFoundError(f"raw source not found: {source}")


class Adapter:
    """Yield unified-schema records from a raw source file or directory."""

    name = "base"

    def iter_records(self, source: Path) -> Iterator[dict]:
        raise NotImplementedError
