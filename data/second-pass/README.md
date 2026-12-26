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

## Native Lean context replay pilot

The [pilot receipt](native-replay-pilot/summary.json) and
[per-record results](native-replay-pilot/results.jsonl) cover six explicitly
listed Mathlib modules. The runner substitutes exact archived proof text into
the pinned original module, retaining its imports and preceding declarations.
It compiles the rewritten source and checks each named declaration with
`#print axioms`. Only `propext`, `Classical.choice`, and `Quot.sound` are
accepted. A successful result establishes replay in this original context.
It does not establish a standalone script or prove that every v2 question
has been replayed. Unmatched source text remains unverified.

Use Lean 4.37.0 and a clean Mathlib checkout at
`e6a7f414813163f9588500eb7eb4fa0bce139429` with its pinned Lake
dependencies and cache. For the pilot modules, fetch the corresponding
`lake exe cache get` entries first. The runner checks the checkout and
dependency revisions.

```bash
python -m src.replay_lean_archive --project /path/to/mathlib4 \
  --archive data/processed/mathlib4.jsonl.gz --questions data/second-pass/questions-v2 \
  --module Mathlib/Data/Nat/Basic.lean --module Mathlib/Data/Bool/Basic.lean \
  --module Mathlib/Data/Int/Basic.lean --module Mathlib/Data/Fin/Basic.lean \
  --module Mathlib/Data/List/Basic.lean --module Mathlib/Data/Option/Basic.lean \
  --out /tmp/native-replay-pilot
```

The namespace mapping currently supports the six pilot modules. Expanding
coverage requires resolving declaration names in each additional module.

## Diagnosing unmatched native replay rows

The [variant receipt](native-replay-variants/summary.json) diagnoses the 150
unmatched pilot records. Eight exact source proofs had valid Lean names
containing `!` or `?` that the original name filter rejected. The variant
runner replayed them successfully. Fourteen archived proofs contained a
trailing command after the exact source proof prefix. The prefix was replayed
in the original module context and is exported as a separate
[repair view](native-replay-variants/repairs.jsonl), with parent IDs and hashes.
The original records retain their prior status.

The remaining 126 records match only after whitespace normalization of the
statement, and two have mismatched or ambiguous statements. They remain
unverified because Lean layout can affect meaning. See the
[per-record diagnostics](native-replay-variants/results.jsonl).

```bash
python -m src.replay_lean_variants --project /path/to/mathlib4 \
  --archive data/processed/mathlib4.jsonl.gz --questions data/second-pass/questions-v2 \
  --prior data/second-pass/native-replay-pilot --out /tmp/native-replay-variants
```
