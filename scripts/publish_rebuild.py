"""Publish the newly audited CC0 release on its own immutable run branch."""
import argparse
import json
import os
from pathlib import Path

from scripts import publish_hf_p4 as publisher

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--p4",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    a=p.parse_args()
    run=os.environ["GITHUB_RUN_ID"]
    if not run.isdigit():
        raise ValueError("invalid run id")
    publisher.BRANCH=f"rebuild-{run}"
    publisher.FOLDER=f"rebuild-{run}"
    result=publisher.publish(a.p4)
    if not result["main_unchanged"]:
        raise ValueError("HF main changed during publication; verify independently")
    a.receipt.parent.mkdir(parents=True,exist_ok=True)
    a.receipt.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
