# Direct premise sidecar (P4)

The receipt records the actual full P4 index build, for all 65,162 published
targets. Generate local files per split; no existing JSONL or Parquet overwritten.

```bash
python -m src.premise_deps --partition train --out /tmp/p4-train-deps
```

Join with the corresponding P4 split by ID. A dependency label belongs to
its source Metamath database (setmm or isetmm). Direct assertion labels include
theorems and axioms, not local hypotheses. Do not combine held-out sidecars with
training data. HOL upstream deps have status upstream_declared and are not
native verified. Empty deps does not mean proof independence; missing/null is
unknown. Receipt gzip checksums apply to the generated local files, not newly
uploaded corpus artifacts; the command is the supported way to generate them.
