"""Independent, pinned raw-source rebuild of the historical 16-source archive."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile

from . import pipeline, schema, stages

ROOT = Path(__file__).resolve().parents[1]
BASELINE = {
    "afp": 283056, "coq-facts-props-proofs": 165978, "hol-light": 35647,
    "hol4": 59568, "isetmm": 16595, "lean-github": 21009,
    "lean-workbook": 140214, "leandojo": 97729, "mathcomp": 16054,
    "mathlib": 70448, "mathlib4": 183731, "minif2f": 489,
    "mizar-mml": 76840, "naturalproofs": 27588, "proofnet": 369, "setmm": 48587,
}
MIZAR_PIN = "047822c4d814630b28eec8ca6b455e9eb912d5ff"
HF_FILES = {
    "coq-facts-props-proofs": ["data/info.parquet", "data/props-proofs.parquet"],
    "hol4": ["data/train-00000-of-00001.parquet"],
    "hol-light": ["data/train-00000-of-00001.parquet"],
    "lean-github": ["lean-github.parquet"],
    "lean-workbook": ["lean_workbook.json"],
}


def sha(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run(*args):
    subprocess.run(args, check=True)


def download(url, path, receipt):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    run("curl", "-fL", "--retry", "2", "--connect-timeout", "20",
        "--max-time", "600", "-sS", url, "-o", str(part))
    if not part.stat().st_size:
        raise ValueError("empty download")
    part.replace(path)
    receipt["downloads"].append({"url": url, "file": path.name,
                                 "bytes": path.stat().st_size, "sha256": sha(path)})


def extract(archive, dest, match):
    count = size = 0
    with tarfile.open(archive) as tar:
        for member in tar:
            if not member.isfile() or not match(member.name):
                continue
            p = PurePosixPath(member.name)
            if p.is_absolute() or ".." in p.parts:
                raise ValueError("unsafe archive member")
            size += member.size
            if size > 12 * 1024**3:
                raise ValueError("extraction size limit")
            target = dest.joinpath(*p.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            count += 1
    if not count:
        raise ValueError("no matching archive files")
    return count


def acquire(entry, raw, receipt):
    name = entry["name"]
    raw.mkdir(parents=True)
    if name in {"minif2f", "mathlib4", "mathlib", "mathcomp", "proofnet", "mizar-mml"}:
        url, pin = (("https://github.com/MizarSystem/MML", MIZAR_PIN)
                    if name == "mizar-mml" else (entry["url"], entry["commit"]))
        receipt.update(upstream=url, revision=pin, historical_pin_known=name != "mizar-mml")
        run("git", "init", "-q", str(raw))
        run("git", "-C", str(raw), "fetch", "--depth=1", url, pin)
        run("git", "-C", str(raw), "checkout", "--detach", "-q", "FETCH_HEAD")
        observed = subprocess.check_output(["git", "-C", str(raw), "rev-parse", "HEAD"], text=True).strip()
        if observed != pin:
            raise ValueError("git revision mismatch")
    elif name in {"setmm", "isetmm"}:
        pin = entry["commit"]
        receipt.update(upstream=entry["url"], revision=pin, historical_pin_known=True)
        download(f"https://raw.githubusercontent.com/metamath/set.mm/{pin}/{entry['raw_path']}",
                 raw / entry["raw_path"], receipt)
    elif name in HF_FILES:
        pin = entry["revision"]
        receipt.update(upstream=entry["url"], historical_pin_known=pin != "main")
        if pin == "main":
            repo = entry["url"].split("/datasets/")[1]
            meta = raw.parent / "revision.json"
            download(f"https://huggingface.co/api/datasets/{repo}/revision/main", meta, receipt)
            pin = json.loads(meta.read_text())["sha"]
        if not re.fullmatch(r"[0-9a-f]{40}", pin):
            raise ValueError("non-immutable HF revision")
        receipt["revision"] = pin
        for file in HF_FILES[name]:
            target = raw / ("train.parquet" if name in {"hol4", "hol-light"} else file)
            download(f"{entry['url']}/resolve/{pin}/{file}", target, receipt)
    elif name == "naturalproofs":
        receipt.update(upstream=entry["url"], revision="Zenodo 4902289 / 4902202", historical_pin_known=True)
        for domain, record in [("proofwiki", 4902289), ("stacks", 4902289), ("trench", 4902202)]:
            file = f"naturalproofs_{domain}.json"
            download(f"https://zenodo.org/records/{record}/files/{file}?download=1", raw / file, receipt)
    elif name == "afp":
        pin = entry["release"]
        receipt.update(upstream=entry["url"], revision=pin, historical_pin_known=True)
        archive = raw.parent / "afp.tar.gz"
        download(f"https://www.isa-afp.org/release/afp-{pin}.tar.gz", archive, receipt)
        receipt["extracted_files"] = extract(archive, raw, lambda n: n.endswith(".thy"))
    elif name == "leandojo":
        receipt.update(upstream=entry["url"], revision="Zenodo 10114157", historical_pin_known=True)
        archive = raw.parent / "leandojo.tar.gz"
        download("https://zenodo.org/records/10114157/files/leandojo_benchmark_v5.tar.gz?download=1", archive, receipt)
        if sha(archive, "md5") != "4b256200618d4668b12a9cfe8c4df4d3":
            raise ValueError("LeanDojo archive checksum mismatch")
        receipt["extracted_files"] = extract(archive, raw, lambda n: PurePosixPath(n).name == "corpus.jsonl")
        files = list(raw.rglob("corpus.jsonl"))
        if len(files) != 1:
            raise ValueError("ambiguous LeanDojo corpus")
        return files[0]
    else:
        raise ValueError(f"unsupported dataset: {name}")
    path = raw / entry["raw_path"]
    if not path.exists():
        raise ValueError(f"missing required raw path: {path}")
    return path


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def export_checked(jsonl, out, name):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from .export_hf import CANONICAL, _batches, _normalize
    parquet = out / f"{name}.parquet"
    zipped = out / f"{name}.jsonl.gz"
    columns = [field for field, _ in CANONICAL]
    with pq.ParquetWriter(parquet, pa.schema(CANONICAL), compression="zstd") as writer:
        for table in _batches([jsonl], 4096):
            writer.write_table(table)
    pf = pq.ParquetFile(parquet)
    if pf.schema_arrow != pa.schema(CANONICAL):
        raise ValueError("Parquet schema mismatch")
    licenses, fields = Counter(), Counter()
    ids = set()
    rows = (r for b in pf.iter_batches(batch_size=512) for r in b.to_pylist())
    with jsonl.open(encoding="utf-8") as f:
        for line, row in itertools.zip_longest(f, rows):
            if line is None or row is None:
                raise ValueError("Parquet row count mismatch")
            record = json.loads(line)
            errors = schema.validate_record(record) + stages._check_proof_stats(record)
            if errors or record["dataset"] != name or record["id"] in ids:
                raise ValueError(f"invalid or duplicate output record: {record['id']}: {errors}")
            ids.add(record["id"])
            normalized = _normalize(record)
            if row != {k: normalized.get(k) for k in columns}:
                raise ValueError("Parquet round-trip mismatch")
            licenses[record.get("license") or "unknown"] += 1
            for key in ("proof", "deps", "tactics", "premises", "proof_states", "proof_steps"):
                if record.get(key) is not None:
                    fields[key] += 1
    if not ids:
        raise ValueError("empty cleaned dataset")
    with jsonl.open("rb") as src, zipped.open("wb") as dest:
        with gzip.GzipFile(filename="", fileobj=dest, mode="wb", mtime=0) as gz:
            shutil.copyfileobj(src, gz)
    return {"rows": len(ids), "licenses": dict(licenses), "field_non_null": dict(fields),
            "artifacts": {p.name: {"sha256": sha(p), "bytes": p.stat().st_size}
                          for p in (parquet, zipped)}}


def source(name, out):
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    entry = next(d for d in json.loads((ROOT / "configs/datasets.json").read_text())["datasets"] if d["name"] == name)
    receipt = {"dataset": name, "baseline_rows": BASELINE[name],
               "identity_policy": "verbatim_v2", "downloads": [], "status": "failed",
               "pipeline_commit": os.environ.get("GITHUB_SHA"), "native_proof_compilation": False}
    try:
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            raw = tmp / "data" / "raw" / name
            receipt["phase"] = "acquire"
            path = acquire(entry, raw, receipt)
            receipt["phase"] = "clean"
            output = tmp / "records.jsonl"
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                receipt["cleaning"] = pipeline.clean(entry, path.relative_to(tmp), output,
                    options={"identity_policy": "verbatim_v2", "on_error": "warn",
                             "require_proof": not entry.get("no_require_proof", False)})
            finally:
                os.chdir(cwd)
            receipt["cleaning"]["output.path"] = f"{name}.jsonl.gz"
            receipt["phase"] = "export_and_validate"
            receipt.update(export_checked(output, out, name))
            if receipt["rows"] != receipt["cleaning"]["output.records"]:
                raise ValueError("pipeline count mismatch")
            receipt["delta_rows"] = receipt["rows"] - BASELINE[name]
            receipt["status"] = "success"
            receipt["phase"] = "complete"
    except Exception as exc:
        receipt["error"] = f"{type(exc).__name__}: {exc}"
        for p in (out / f"{name}.parquet", out / f"{name}.jsonl.gz"):
            p.unlink(missing_ok=True)
        raise
    finally:
        write_json(out / "receipt.json", receipt)
        print(json.dumps(receipt, ensure_ascii=False), flush=True)


def merge(inputs, out):
    receipts = {}
    for path in sorted(inputs.rglob("receipt.json")):
        receipt = json.loads(path.read_text())
        name = receipt["dataset"]
        if name not in BASELINE or name in receipts:
            raise ValueError(f"unexpected or duplicate receipt: {name}")
        if receipt["status"] == "success":
            for filename, info in receipt["artifacts"].items():
                artifact = path.parent / filename
                if not artifact.is_file() or sha(artifact) != info["sha256"]:
                    raise ValueError(f"artifact checksum mismatch: {filename}")
        receipts[name] = receipt
    success = [n for n in sorted(BASELINE) if receipts.get(n, {}).get("status") == "success"]
    summary = {"status": "complete" if len(success) == len(BASELINE) else "incomplete",
               "baseline_total": sum(BASELINE.values()), "completed_sources": success,
               "failed_or_missing_sources": sorted(set(BASELINE) - set(success)),
               "validated_rows_completed_sources_only": sum(receipts[n]["rows"] for n in success),
               "sources": receipts, "native_proof_compilation": False,
               "training_split_rebuilt": False}
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    return len(success) == len(BASELINE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=sorted(BASELINE))
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.dataset:
        source(args.dataset, args.out)
    elif args.inputs:
        raise SystemExit(0 if merge(args.inputs, args.out) else 1)
    else:
        parser.error("--dataset or --inputs required")
