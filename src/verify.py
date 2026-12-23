"""Compile trusted, complete Lean files in a configured project environment."""

import argparse
import json
import re
import subprocess
from pathlib import Path


def verify(path: Path, timeout: int = 30) -> dict:
    result = {"file": str(path), "prover": "lean4"}
    try:
        source = path.read_text(encoding="utf-8")
        if not re.search(r"\b(theorem|lemma|example)\b", source):
            return dict(result, status="no_declaration")
        if re.search(r"\b(sorry|admit|axiom)\b", source):
            return dict(result, status="placeholder")
        version = subprocess.run(["lean", "--version"], capture_output=True,
                                 text=True, timeout=timeout, check=True)
        result["version"] = version.stdout.strip()
        run = subprocess.run(["lean", "-DwarningAsError=true", str(path.resolve())],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, timeout=timeout)
        return dict(result, status="failed" if run.returncode else "compiled",
                    diagnostics=run.stdout[-4000:])
    except subprocess.TimeoutExpired:
        return dict(result, status="timeout")
    except (OSError, UnicodeError, subprocess.CalledProcessError) as exc:
        return dict(result, status="error", diagnostics=str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    failed = False
    for path in args.files:
        result = verify(path, args.timeout)
        print(json.dumps(result, ensure_ascii=False))
        failed |= result["status"] != "compiled"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
