"""One-click refresh of AFP classification and derived artifacts.

Steps:
1. Fetch AFP entry metadata (topics + license) into configs/afp_metadata.json
   unless it already exists (use --fetch to force a refresh).
2. Re-enrich data/processed/afp.jsonl.gz with the authoritative field + license.
3. Regenerate data/stats.json, data/splits/, and data/hf/*.parquet.

Run: python3 -m src refresh-afp
"""

from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import json
import os
import tomllib
import urllib.request
from collections import Counter
from pathlib import Path

from . import enrich

META_PATH = Path("configs/afp_metadata.json")
AFP_TOML = "https://foss.heptapod.net/isa-afp/afp-devel/-/raw/branch/default/metadata/entries/{}.toml"


def _afp_entries() -> list[str]:
    entries: set[str] = set()
    with gzip.open("data/processed/afp.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            record = json.loads(line)
            source = record.get("source") or {}
            if isinstance(source, str):
                try:
                    source = json.loads(source)
                except Exception:
                    source = {}
            parts = source.get("file", "").split("/")
            if "thys" in parts:
                idx = parts.index("thys")
                if idx + 1 < len(parts):
                    entries.add(parts[idx + 1])
    return sorted(entries)


def fetch_metadata(entries: list[str]) -> dict:
    def fetch(name):
        try:
            req = urllib.request.Request(AFP_TOML.format(name), headers={"User-Agent": "afp-refresh"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = tomllib.loads(resp.read().decode("utf-8"))
            return name, {"topics": data.get("topics", []), "license": data.get("license", "")}
        except Exception as exc:
            return name, {"topics": [], "license": "", "_error": type(exc).__name__}

    result: dict = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        for name, meta in pool.map(fetch, entries):
            result[name] = meta
    return result


def re_enrich_afp() -> dict:
    src = "data/processed/afp.jsonl.gz"
    tmp = src + ".tmp"
    total = field_changed = lic_changed = 0
    fields: Counter = Counter()
    with gzip.open(src, "rt", encoding="utf-8") as fin, gzip.open(tmp, "wt", encoding="utf-8") as fout:
        for line in fin:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            source = record.get("source") or {}
            if isinstance(source, str):
                try:
                    source = json.loads(source)
                except Exception:
                    source = {}
            path = source.get("file", "")
            field = enrich._afp_field(path)
            license_ = enrich._afp_license(path)
            if record.get("field") != field:
                field_changed += 1
            record["field"] = field
            if license_ and record.get("license") != license_:
                lic_changed += 1
                record["license"] = license_
            fout.write(json.dumps(record, ensure_ascii=False) + "\n")
            total += 1
            fields[field] += 1
    os.replace(tmp, src)
    return {
        "total": total,
        "field_changed": field_changed,
        "license_changed": lic_changed,
        "non_other": total - fields["other"],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="refresh AFP classification and derived artifacts")
    parser.add_argument("--fetch", action="store_true", help="force re-fetch AFP metadata")
    args = parser.parse_args(argv)

    if args.fetch or not META_PATH.exists():
        entries = _afp_entries()
        metadata = fetch_metadata(entries)
        META_PATH.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
        )
        print(f"fetched metadata for {len(entries)} entries -> {META_PATH}")

    result = re_enrich_afp()
    print("re-enriched:", json.dumps(result))

    from . import export_hf as export_mod
    from . import split as split_mod
    from . import stats as stats_mod

    print("regenerating stats / splits / parquet ...")
    stats_mod.main()
    split_mod.main()
    export_mod.main()


if __name__ == "__main__":
    main()
