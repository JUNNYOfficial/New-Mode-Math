# Structural second pass

The original archive and partitions remain unchanged. The audit sidecars are
position- and ID-aligned with the original split files. Each source and sidecar
is bound by SHA-256 in the summary. Structural completeness is a lexical
classification and does not establish mathematical truth, elaboration, or
proof replay. Unsupported syntax remains in review. Proof boundary
contamination is recorded separately from statement completeness.

The ranking is inspired by SelfClean, described in Gröger et al.,
[Intrinsic Self-Supervision for Data Quality Audits](https://proceedings.nips.cc/paper_files/paper/2024/hash/a7ce9b6a4db012cdaac28dd48989a17d-Abstract-Datasets_and_Benchmarks_Track.html)
(NeurIPS 2024). The paper uses learned image representations and distances.
This implementation uses coarse structural neighborhoods and counts residual
neighbors after excluding incomplete, review, and boundary-contaminated
records. Rarity is a review signal, never a deletion rule. It does not
reproduce the learned SelfClean encoder or establish semantic equivalence.

Generate the audit from the checked-in splits.

```bash
python -m src.second_pass --splits data/splits --out /tmp/second-pass-audit
python -m src.second_pass_views --splits data/splits --audit /tmp/second-pass-audit \
  --putnam data/second-pass/putnambench/putnambench-lean4.jsonl.gz --out /tmp/second-pass-views
```

The views preserve every source row by original partition and structural class.
The optional training question view is restricted to structurally complete
Lean statements with a present, non-placeholder, non-contaminated proof.
It removes exact normalized statement overlaps with non-training partitions
and PutnamBench, and deduplicates the training statements. These checks do
not rule out semantic or cross-language leakage. Proofs remain unverified.

PutnamBench questions are evaluation-only. The pinned Lean 4 source is
[PutnamBench](https://github.com/trishullab/PutnamBench/tree/5fb50bbcdc24954889e571005dee91c199384360/lean4)
at revision `5fb50bbcdc24954889e571005dee91c199384360`, licensed Apache-2.0.
Only formal statements and source imports are exported. No solutions are
generated. The included license applies to this imported view. Rebuild from
a clean checkout of that revision using `python -m src.putnam_questions
--project /path/to/PutnamBench --out /tmp/putnam-questions`.

## Named-declaration questions (v2)

The original question view also includes contextual Lean goals and records
whose license label needs review. The v2 view in `questions-v2/` requires a
named theorem or lemma with an explicit outer type, excludes embedded
assignments and placeholders, and requires a declared license label.
This conservative rule also excludes legitimate declarations containing
`:=` in their types. Imports and local context may still be needed.

Token fingerprints remove declaration names, comments, and formatting while
preserving string literals. They are used for exact token overlap checks
against non-training partitions and PutnamBench. They cannot establish
semantic equivalence. No native proof replay has been performed.

```bash
python -m src.refine_questions --splits data/splits \
  --first-pass data/second-pass/questions \
  --putnam data/second-pass/putnambench/putnambench-lean4.jsonl.gz --out /tmp/questions-v2
python -m src.check_question_views data/second-pass/questions
python -m src.check_question_views data/second-pass/questions-v2 --refined
```
