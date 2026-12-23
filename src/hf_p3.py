"""Package deterministic Metamath proofs and transitions as HF-ready JSONL configs."""
from __future__ import annotations
import argparse
import collections
import gzip
import json
import shutil
from pathlib import Path
from . import corpus_quality as q

CARD="""---
pretty_name: New-Mode-Math P3 dependency-closed Metamath
license: cc0-1.0
language:
- en
configs:
- config_name: proofs
  data_files:
  - split: train
    path: proof-steps.jsonl.gz
- config_name: steps
  data_files:
  - split: train
    path: transitions.jsonl.gz
---

# New-Mode-Math P3 dependency-closed Metamath

Two configurations over the same training-only examples: theorem/proof/steps
and individual formal transitions. Do not concatenate both as independent
examples. Expressions are exact deterministic Metamath substitution outputs,
not natural-language explanations or generated reasoning. The consumed
premise expressions are **not** the entire proof state. Proofs were checked
by the native verifier in their pinned source databases.

The strict selection excludes detected direct/transitive P0 held-out theorem
references and unknown ancestry. It does not certify semantic independence
or closure under additional P1 quality filters. No benchmark, validation, test
or quarantine rows are included. See the corpus graph and source licensing
evidence; these two upstream datasets declare CC0-1.0.

Load locally with `datasets.load_dataset("json", data_files="proof-steps.jsonl.gz", split="train")`
or the separate transition file. If publishing this directory to Hugging Face,
both configurations are already declared. No external Hub upload is implied.
"""

def package(steps,out):
    m=json.loads((steps/"summary.json").read_text())
    src=steps/"proof-steps.jsonl.gz"
    if q.digest(src)!=m["data_sha256"] or m["selection"]!="closed_train":raise ValueError("unbound or nonclosed data")
    out.mkdir(parents=True,exist_ok=False);shutil.copyfile(src,out/src.name);shutil.copyfile(steps/"summary.json",out/"summary.json")
    n=total=0;counts=collections.Counter()
    with (out/"transitions.jsonl.gz").open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
        for row in q.rows(src):
            if row["partition"]!="train" or row["license"]!="CC0-1.0":raise ValueError("unexpected partition/license")
            n+=1;trace=row["proof_steps"]
            for i,step in enumerate(trace):
                if step["step"]!=i or any(j<0 or j>=i for j in step["premise_steps"]):raise ValueError("invalid premise index")
                record={"id":row["id"]+":"+str(i),"theorem_id":row["id"],"dataset":row["dataset"],"prover":row["prover"],
                    "goal":row["statement"],"step":i,"premise_steps":step["premise_steps"],
                    "premise_labels":[trace[j]["label"] for j in step["premise_steps"]],
                    "premise_expressions":[trace[j]["expression"] for j in step["premise_steps"]],
                    "target_label":step["label"],"target_kind":step["kind"],"target_expression":step["expression"],
                    "is_final":i==len(trace)-1,"license":row["license"],"partition":"train"}
                gz.write((json.dumps(record,ensure_ascii=False,separators=(",",":"))+"\n").encode())
                total+=1;counts[row["dataset"]]+=1
    if (n,total)!=(m["records"],m["steps"]):raise ValueError("package totals")
    info={"version":"p3.0.0","corpus_kind":"dependency_closed_training_only","steps_summary_sha256":q.digest(steps/"summary.json"),
          "graph_summary_sha256":m["graph_summary_sha256"],"configs":{"proofs":{"file":"proof-steps.jsonl.gz","rows":n,"sha256":q.digest(out/src.name)},
           "steps":{"file":"transitions.jsonl.gz","rows":total,"sha256":q.digest(out/"transitions.jsonl.gz")}},"transition_dataset_counts":dict(counts)}
    (out/"dataset_info.json").write_text(json.dumps(info,indent=2,sort_keys=True)+"\n")
    (out/"README.md").write_text(CARD)
    print(json.dumps(info,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--steps",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();package(a.steps,a.out)
