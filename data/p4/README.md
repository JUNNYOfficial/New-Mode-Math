# New-Mode-Math P4.0.0 — dependency-ordered Metamath

A versioned CC0-1.0 subset of New-Mode-Math, derived from pinned set.mm
(classical ZFC) and iset.mm (intuitionistic set theory) databases, with previously
native-verified theorem proofs. Source revision: e2dd60be005e44d7f2cd549e22eaf711c4c32b04.
[Upstream CC0 license](https://github.com/metamath/set.mm/blob/e2dd60be005e44d7f2cd549e22eaf711c4c32b04/LICENSE).
The two source file headers also declare CC0. This release is not the entire
mixed-license corpus.

| Split | Records |
|---|---:|
| train | 58,644 |
| validation | 3,259 |
| test | 3,259 |

All 65,182 archive theorem IDs are assigned to the new partitions; 20 nominal
training targets with detected near matches to the new evaluation sets are
excluded from the published examples. The 36 omitted original-library
theorems are accounted for as source context and not published targets.
Exact token groups and strongly connected dependency components are kept
together. Dependency ordering prevents train/validation references into
later partitions, including paths through source context. Validation and
test are not IID random samples; they intentionally select later components.
This is not a guarantee of semantic independence, and the original P0
and official MiniF2F/ProofNet benchmarks remain unchanged.

This folder contains only formal theorem/proof target files and release
metadata. Load explicitly to avoid combining with other versions. For the
Hugging Face release on branch p4:

```python
from datasets import load_dataset

base = "hf://datasets/AperLumen/theorem-proving-corpus@p4/p4"
ds = load_dataset("json", data_files={
    "train": f"{base}/train-*.jsonl.gz",
    "validation": f"{base}/validation-*.jsonl.gz",
    "test": f"{base}/test-*.jsonl.gz",
})
```

The existing dataset main branch and root card are not modified by publication.
The summary and audit provide SHA-256 checksums and the counts.
