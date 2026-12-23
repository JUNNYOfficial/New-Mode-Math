"""Export only a verified native Lean pilot receipt to a separate audit Parquet."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from .native_lean_trace import PIN, sha
from .schema import validate_record
from .stages import TRACE_FIELDS


def export_pilot(pilot: Path, out: Path):
    import pyarrow.parquet as pq
    from .export_hf import export

    pilot, out = pilot.resolve(), out.resolve()
    if out.exists() or out.is_relative_to(pilot):
        raise ValueError("use a new directory outside the native trace pilot")
    receipt = json.loads((pilot/"receipt.json").read_text())
    if receipt.get("commit") != PIN or receipt.get("status") != "native_file_elaboration_succeeded":
        raise ValueError("not a successful pinned native pilot")
    for filename, key in (("events.jsonl","events_sha256"),("records.jsonl","records_sha256")):
        if sha((pilot/filename).read_bytes()) != receipt[key]:
            raise ValueError(f"{filename} checksum mismatch")
    rows = [json.loads(line) for line in (pilot/"records.jsonl").read_text().splitlines()]
    if not rows or len(rows) != receipt["theorems"] or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("record count or identity mismatch")
    if any(validate_record(r) or r["dataset"] != "mathlib4-native-trace"
           or r["source"].get("commit") != PIN or r["source"].get("trace_pilot") is not True
           or r.get("proof") is not None or r.get("license") != "unknown" for r in rows):
        raise ValueError("record does not satisfy pilot schema and audit-only scope")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp)
        processed, exported = root/"processed",root/"exported"
        processed.mkdir()
        shutil.copyfile(pilot/"records.jsonl",processed/"mathlib4-native-trace.jsonl")
        export(processed,exported)
        for file in ("mathlib4-native-trace.parquet","all.parquet"):
            restored = pq.read_table(exported/file).to_pylist()
            if len(restored) != len(rows):
                raise ValueError("Parquet row count mismatch")
            for original, current in zip(rows,restored):
                if any(current.get(key) != original.get(key) for key in ("id","statement","proof","license")):
                    raise ValueError("record identity or content mismatch")
                for key in TRACE_FIELDS:
                    value = current[key]
                    if (json.loads(value) if value is not None else None) != original.get(key):
                        raise ValueError(f"trace column {key} mismatch")
                if json.loads(current["source"]) != original["source"]:
                    raise ValueError("source provenance mismatch")
        # One source only: avoid distributing duplicate combined file.
        (exported/"all.parquet").unlink()
        info = json.loads((exported/"dataset_info.json").read_text())
        info.pop("combined",None)
        info.update(corpus_kind="native_trace_audit_pilot", training_partitions=None,
                    usage_note="Audit only; not approved for training or redistribution.")
        (exported/"dataset_info.json").write_text(json.dumps(info,indent=2,sort_keys=True)+"\n")
        for name in receipt["license_notices"]:
            if name not in ("LICENSE","LICENSE.md","COPYING"):
                raise ValueError("unexpected notice path")
            shutil.copyfile(pilot/name,exported/name)
        report = {
            "scope":"native pilot only, not full archive", "commit":PIN, "records":len(rows),
            "source_records_sha256":receipt["records_sha256"], 
            "source_receipt_sha256":sha((pilot/"receipt.json").read_bytes()),
            "parquet_sha256":sha((exported/"mathlib4-native-trace.parquet").read_bytes()),
            "dataset_info_sha256":sha((exported/"dataset_info.json").read_bytes()),
            "readback_verified":True,"training_release":False,
        }
        (exported/"parquet-receipt.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
        exported.rename(out)
    print(json.dumps(report,indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    export_pilot(a.pilot,a.out)


if __name__=="__main__":
    main()
