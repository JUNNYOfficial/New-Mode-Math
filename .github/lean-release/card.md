---
pretty_name: Lean theorem questions and Mathlib4 source alignment
language:
- en
tags:
- lean
- theorem-proving
- mathematics
- formal-verification
configs:
- config_name: questions
  default: true
  data_files:
  - split: train
    path: lean-audit-52008058647/questions.parquet
- config_name: putnambench
  data_files:
  - split: test
    path: lean-audit-52008058647/putnambench.parquet
- config_name: bound
  data_files:
  - split: audit
    path: lean-audit-52008058647/bound.parquet
- config_name: coverage
  data_files:
  - split: audit
    path: lean-audit-52008058647/coverage.parquet
- config_name: modules
  data_files:
  - split: audit
    path: lean-audit-52008058647/modules.parquet
---

# Lean theorem questions and Mathlib4 source alignment

This revision separates question prompts from evaluation tasks and proof evidence.
The default view has **175,321 named Lean statements** from the training partition.
Keep PutnamBench for evaluation. The audit tables span the rebuilt Mathlib4 archive
and may overlap other partitions. Do not concatenate them with training prompts.

| Configuration | Split | Rows | Intended use |
| --- | --- | ---: | --- |
| questions | train | 175,321 | 47,899 Lean 3 and 127,422 Lean 4 statements, with source paths and proof status |
| putnambench | test | 672 | Lean 4 evaluation statements, without answers |
| bound | audit | 98,418 | Statements, proofs, source spans, hashes and direct constant references |
| coverage | audit | 192,614 | One status for each rebuilt candidate ID |
| modules | audit | 7,683 | Module status, shard, candidate count, bindings and term-only counts |

```python
from datasets import load_dataset

def view(name, split):
    return load_dataset("AperLumen/theorem-proving-corpus", name,
                        revision="lean-audit-52008058647", split=split)

questions = view("questions", "train")
evaluation = view("putnambench", "test")
coverage = view("coverage", "audit")
```

## How to interpret the evidence

[Run 52008058647](https://github.com/JUNNYOfficial/New-Mode-Math/actions/runs/52008058647)
**failed with partial coverage**. The 479 available shard reports cover 192,173
candidate rows. Of 7,683 modules, 7,522 completed, 129 failed and 32 were
unavailable after Elan installation returned HTTP 503 on shards 258 and 320.
The coverage view adds those 441 missing candidates to 5,586 reported unaudited
rows. It contains 98,418 bound, 88,169 unbound and 6,027 unaudited rows.
Unbound and unaudited do not imply a false theorem.

Exact binding compares source commands to the archived statement and proof in
the original module context. **No independent script replay or axiom certification
is claimed.** The 40,834 term-only bindings are included in the bound count.
Direct references total 4,072,746 in proofs and 1,941,861 in types. References
are counted per binding and are not a transitive dependency graph.

## Sources and limitations

The [structural second pass](https://github.com/JUNNYOfficial/New-Mode-Math/tree/97a628f069f4ce0c7977dd46de3e43c3aba5a990/data/second-pass)
classifies 1,243,902 historical rows. The questions view excludes ambiguous names,
questionable proof boundaries and detected normalized duplicates or evaluation
overlaps. Lexical filtering cannot rule out semantic leakage. Statements can
depend on surrounding definitions, local notation or solution placeholders.
The rebuilt archive uses a separate ID policy. Do not assume a one-to-one join
between questions and the native audit. Join bound and coverage by ID.

The extracted statements and proof material in this revision carry Apache-2.0
labels. See the included license texts and ATTRIBUTION.txt for source notices.
Changes include extraction, comment removal, filtering, partitioning, and the
addition of audit fields. This scope excludes the mixed-license archive.
Existing files inherited from the Hub base branch are outside this release.
The manifest gives SHA-256 digests for the versioned data and supporting files.

- [mathlib3](https://github.com/leanprover-community/mathlib3/tree/65a1391a0106c9204fe45bc73a039f056558cb83)
- [Mathlib4](https://github.com/leanprover-community/mathlib4/tree/e6a7f414813163f9588500eb7eb4fa0bce139429)
- [PutnamBench Lean 4](https://github.com/trishullab/PutnamBench/tree/5fb50bbcdc24954889e571005dee91c199384360/lean4)
