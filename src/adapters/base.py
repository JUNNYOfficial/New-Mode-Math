"""Base class for ingest adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator


class Adapter:
    """Yield unified-schema records from a raw source file or directory."""

    name = "base"

    def iter_records(self, source: Path) -> Iterator[dict]:
        raise NotImplementedError
