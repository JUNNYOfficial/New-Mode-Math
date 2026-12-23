---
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
