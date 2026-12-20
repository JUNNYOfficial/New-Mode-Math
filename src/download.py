"""Download raw datasets into data/raw/ according to the registry."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .registry import load_datasets

DEFAULT_RAW = Path("data/raw")

# Datasets pulled as a single file rather than a git clone.
# The commit is read from the registry (single source of truth); falls back
# to the repo's default branch when no commit is pinned.
FILE_DOWNLOADS = {
    "setmm": {
        "repo": "metamath/set.mm",
        "file": "set.mm",
    },
    "isetmm": {
        "repo": "metamath/set.mm",
        "file": "iset.mm",
    },
}

# Datasets pulled as a set of plain HTTP(S) files (e.g. Zenodo records).
HTTP_FILES = {
    "naturalproofs": [
        ("naturalproofs_proofwiki.json", "https://zenodo.org/record/4902289/files/naturalproofs_proofwiki.json?download=1"),
        ("naturalproofs_stacks.json", "https://zenodo.org/record/4902289/files/naturalproofs_stacks.json?download=1"),
        ("naturalproofs_trench.json", "https://zenodo.org/record/4902202/files/naturalproofs_trench.json?download=1"),
    ],
}

# Datasets we deliberately do not auto-download (with the reason).
SKIP = {
    "coqgym": "excluded (license incompatibility)",
    "proverbench": "flagged (DeepSeek Model License use-case restrictions)",
    "holstep": "repo removed (404)",
    "pisa": "8GB archive.org tarball (https://archive.org/download/afp_extractions.tar/afp_extractions.tar.gz); download manually",
}

# Datasets pulled as a .tar.gz archive and extracted. The release date is read
# from the registry (single source of truth); "current" means latest.
TARBALL_DOWNLOADS = {
    "afp": {
        "url_template": "https://www.isa-afp.org/release/afp-{release}.tar.gz",
    },
}

# HuggingFace parquet datasets (downloaded via hf-mirror). The revision is read
# from the registry; "main" means the default branch.
HF_PARQUET = {
    "coq-facts-props-proofs": {
        "repo": "florath/coq-facts-props-proofs-gen0-v1",
        "files": ["facts", "info", "props-proofs"],
    },
}

# HuggingFace datasets downloaded as arbitrary files (parquet/json) at the repo
# root (via hf-mirror). The revision is read from the registry.
HF_FILES = {
    "lean-workbook": {
        "repo": "InternLM/Lean-Workbook",
        "files": [("lean_workbook.json", "lean_workbook.json")],
    },
    "lean-github": {
        "repo": "InternLM/Lean-GitHub",
        "files": [("lean-github.parquet", "lean-github.parquet")],
    },
    "hol-light": {
        "repo": "phanerozoic/HOL-Light",
        "files": [("train.parquet", "data/train-00000-of-00001.parquet")],
    },
    "hol4": {
        "repo": "phanerozoic/HOL4",
        "files": [("train.parquet", "data/train-00000-of-00001.parquet")],
    },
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
        commit = dataset.get("commit", "develop")
        url = f"https://raw.githubusercontent.com/{spec['repo']}/{commit}/{spec['file']}"
        subprocess.run(["curl", "-fsSL", "-o", str(target), url], check=True)
        return "ok", f"file -> {target.name} @ {commit[:7]}"

    if name in HTTP_FILES:
        for fname, url in HTTP_FILES[name]:
            target = dest / fname
            if target.exists():
                continue
            subprocess.run(["curl", "-fsSL", "-o", str(target), url], check=True)
        return "ok", f"{len(HTTP_FILES[name])} files"

    if name in HF_PARQUET:
        spec = HF_PARQUET[name]
        revision = dataset.get("revision", "main")
        base = f"https://hf-mirror.com/datasets/{spec['repo']}/resolve/{revision}/data"
        data_dir = dest / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        for fname in spec["files"]:
            target = data_dir / f"{fname}.parquet"
            if target.exists():
                continue
            subprocess.run(
                ["curl", "-fsSL", "-o", str(target), f"{base}/{fname}.parquet"], check=True
            )
        return "ok", f"hf parquet @ {revision[:7]}"

    if name in HF_FILES:
        spec = HF_FILES[name]
        revision = dataset.get("revision", "main")
        for local, rel in spec["files"]:
            target = dest / local
            if target.exists():
                continue
            url = f"https://hf-mirror.com/datasets/{spec['repo']}/resolve/{revision}/{rel}"
            subprocess.run(["curl", "-fsSL", "-o", str(target), url], check=True)
        return "ok", f"hf files @ {revision[:7]}"

    if name in TARBALL_DOWNLOADS:
        spec = TARBALL_DOWNLOADS[name]
        release = dataset.get("release", "current")
        url = spec["url_template"].format(release=release)
        marker = dest / ".extracted"
        if marker.exists():
            return "skip", "already present"
        tarball = dest / "archive.tar.gz"
        subprocess.run(["curl", "-fsSL", "-o", str(tarball), url], check=True)
        subprocess.run(["tar", "-xzf", str(tarball), "-C", str(dest)], check=True)
        tarball.unlink(missing_ok=True)
        marker.touch()
        return "ok", f"tar.gz extracted @ {release}"

    url = dataset.get("url", "")
    if "github.com" in url or url.endswith(".git"):
        if (dest / ".git").exists():
            return "skip", "already present"
        subprocess.run(["git", "clone", "--depth", "1", url, str(dest)], check=True)
        commit = dataset.get("commit")
        if commit:
            subprocess.run(
                ["git", "-C", str(dest), "fetch", "--depth", "1", "origin", commit], check=True
            )
            subprocess.run(["git", "-C", str(dest), "checkout", commit], check=True)
            return "ok", f"git clone @ {commit[:7]}"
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
