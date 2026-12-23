"""Check archive license-label counts and exact pinned upstream evidence bytes."""
import collections
import hashlib
import json
from pathlib import Path


def blob_sha(path):
    b = path.read_bytes()
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()


def audit(root):
    stats = json.loads((root / "data/stats.json").read_text())
    expected = collections.Counter()
    for dataset in stats["datasets"].values():
        if sum(dataset["license"].values()) != dataset["records"]:
            raise ValueError("source license counts mismatch")
        expected.update(dataset["license"])
    table = {}
    for line in (root / "LICENSE-DATA").read_text().splitlines():
        if line.startswith("| ") and line.endswith(" |"):
            label, count = line[2:-2].split(" | ")
            if count.replace(",", "").isdigit():
                if label in table:
                    raise ValueError("duplicate license label")
                table[label] = int(count.replace(",", ""))
    if table != dict(expected) or sum(table.values()) != stats["total_records"]:
        raise ValueError("data license index differs from archive metadata")
    if blob_sha(root / "LICENSE-CODE") != "d159169d1050894d3ea3b98e1c965c4058208fe1":
        raise ValueError("original GPL code license text changed")
    manifest = json.loads((root / "licenses/upstream/manifest.json").read_text())
    seen = set()
    for e in manifest["files"]:
        p = e["local_path"]
        if p in seen or not p.startswith("licenses/upstream/") or ".." in Path(p).parts:
            raise ValueError("invalid notice path")
        seen.add(p)
        if blob_sha(root / p) != e["sha"]:
            raise ValueError("upstream evidence blob mismatch: " + p)
    print(f"Checked {sum(table.values())} archive labels and {len(seen)} pinned evidence files")


if __name__ == "__main__":
    audit(Path("."))
