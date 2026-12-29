"""Check source-aligned Mathlib theorems against compiled modules, without claiming replay."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re
import subprocess
import tempfile

from .native_lean_rollout import PIN, PREFIX, identity, write, file_sha, module_name

STANDARD = {"Classical.choice", "Quot.sound", "propext"}
PROGRAM=r"""
open Lean Elab Command
set_option maxHeartbeats 0 in
run_cmd do
  let env := (← getEnv).setExporting false
  let targets ← IO.FS.lines "NAMES"
  let out ← IO.FS.Handle.mk "RESULTS" .write
  for str in targets do
    let n := (str.splitOn ".").foldl (init := Name.anonymous) fun acc s =>
      match s.toNat? with
      | some i => Name.num acc i
      | none => Name.str acc s
    unless n.toString == str do throwError "name roundtrip failed {str}"
    let some (.thmInfo _) := env.find? n | throwError "not a theorem {str}"
    let some idx := env.getModuleIdxFor? n | throwError "no owner {str}"
    let axs ← Lean.collectAxioms n
    let owner := env.header.moduleNames[idx]!
    out.putStrLn (Json.mkObj [("full_name",toJson str),("module",toJson owner.toString),
      ("axioms",toJson (axs.map Name.toString))]).compress
  out.flush
"""

def validate(rows, expected):
    """Check exact coverage, ownership and axiom format before accepting a batch."""
    seen = set()
    for row in rows:
        name = row["full_name"]
        if name not in expected or name in seen:
            raise ValueError(f"unexpected or repeated theorem {name}")
        uid, module = expected[name]
        if row["module"] != module:
            raise ValueError(f"owner mismatch for {name}")
        axioms = row["axioms"]
        if not isinstance(axioms, list) or not all(isinstance(a, str) for a in axioms):
            raise ValueError("invalid axiom list")
        seen.add(name)
        yield dict(id=uid, full_name=name, module=module, axioms=sorted(axioms),
                   outside_standard=sorted(set(axioms) - STANDARD),
                   standalone_script_replayed=False)
    if seen != expected.keys():
        raise ValueError("incomplete batch")


def batch(project, expected):
    modules = sorted({v[1] for v in expected.values()})
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        names = root / "names"
        results = root / "results"
        script = root / "Check.lean"
        names.write_text("".join(n + "\n" for n in expected))
        imports = "".join("import all " + m + "\n" for m in modules)
        code = PROGRAM.replace('"NAMES"', json.dumps(str(names))).replace(
            '"RESULTS"', json.dumps(str(results)))
        script.write_text("module\nimport Lean\n" + imports + code)
        subprocess.run(["lake", "env", "lean", str(script)], cwd=project,
                       timeout=900, check=True)
        with results.open() as stream:
            return list(validate(map(json.loads, stream), expected))


def read_groups(archive):
    groups, ids, names = {}, set(), set()
    with gzip.open(archive, "rt") as stream:
        for row in map(json.loads, stream):
            name, uid = row["full_name"], row["id"]
            path = row["source"]["file"]
            file = path.removeprefix(PREFIX)
            if path == file or not re.fullmatch(r"Mathlib/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.lean", file):
                raise ValueError(f"unexpected source path {path}")
            if not name or not uid or name in names or uid in ids or name.splitlines() != [name]:
                raise ValueError("duplicate or invalid name or id")
            ids.add(uid)
            names.add(name)
            groups.setdefault(file, {})[name] = (uid, module_name(file))
    if not groups:
        raise ValueError("empty input")
    return groups


def run(project, archive, out, size):
    if size < 1:
        raise ValueError("size must be positive")
    env = identity(project)
    digest = file_sha(archive)
    groups = read_groups(archive)
    ordered = sorted(groups)
    out.mkdir(parents=True, exist_ok=False)
    counts = Counter()
    total = outside = empty = 0
    result = out / "all.jsonl.gz"
    with gzip.GzipFile(result, "wb", mtime=0) as dest:
        for i in range(0, len(ordered), size):
            selected = ordered[i:i + size]
            expected = {k: v for f in selected for k, v in groups[f].items()}
            for row in batch(project, expected):
                counts.update(row["axioms"])
                empty += not row["axioms"]
                outside += bool(row["outside_standard"])
                total += 1
                dest.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
            print(i + len(selected), total, empty, outside, flush=True)
    if digest != file_sha(archive):
        raise ValueError("input changed during audit")
    write(out / "report.json", dict(
        commit=PIN, environment=env, input_sha256=digest, output_sha256=file_sha(result),
        rows=total, modules=len(groups), no_axioms=empty, counts=counts,
        outside_standard=outside, standalone_script_replayed=False))
    if outside:
        raise ValueError(f"{outside} theorems have unexpected axiom dependencies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ["project", "archive", "out"]:
        parser.add_argument(key, type=Path)
    parser.add_argument("--size", type=int, default=1200)
    args = parser.parse_args()
    run(args.project.resolve(), args.archive, args.out, args.size)
