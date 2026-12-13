"""Download raw datasets into data/raw/ according to the registry."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .registry import load_datasets

DEFAULT_RAW = Path("data/raw")

# Datasets pulled as a single file rather than a git clone.
FILE_DOWNLOADS = {
    "setmm": {
        "url": "https://raw.githubusercontent.com/metamath/set.mm/develop/set.mm",
        "file": "set.mm",
    },
}

# Datasets we deliberately do not auto-download (with the reason).
SKIP = {
    "coqgym": "excluded (license incompatibility)",
    "proverbench": "flagged (DeepSeek Model License use-case restrictions)",
    "holstep": "repo removed (404)",
    "afp": "no direct git URL configured",
    "pisa": "large archive.org tarball; download manually",
    "coq-facts-props-proofs": "HuggingFace parquet; use huggingface-cli",
}


def download_one(dataset: dict, raw_root: Path) -> tuple[str, str]:
    name = dataset["name"]
    if name in SKIP:
        return "skip", SKIP[name]

    dest = raw_root / name
    dest.mkdir(parents=True, exist_ok=True)

    if name in FILE_DOWNLOADS:
        spec = FILE_DOWNLOADS[name]
        target = dest / spec["file"]
        if target.exists():
            return "skip", "already present"
        subprocess.run(["curl", "-fsSL", "-o", str(target), spec["url"]], check=True)
        return "ok", f"file -> {target.name}"

    url = dataset.get("url", "")
    if "github.com" in url or url.endswith(".git"):
        if (dest / ".git").exists():
            return "skip", "already present"
        subprocess.run(["git", "clone", "--depth", "1", url, str(dest)], check=True)
        return "ok", "git clone"

    return "skip", f"no download strategy for {url}"


def download(names: list[str] | None, raw_root: str | Path = DEFAULT_RAW) -> dict:
    raw_root = Path(raw_root)
    datasets = load_datasets()
    if names:
        requested = set(names)
        datasets = [d for d in datasets if d["name"] in requested]

    results: dict = {}
    for dataset in datasets:
        name = dataset["name"]
        try:
            status, detail = download_one(dataset, raw_root)
        except Exception as exc:  # keep going on partial failures
            status, detail = "error", str(exc)
        results[name] = {"status": status, "detail": detail}
    return results
