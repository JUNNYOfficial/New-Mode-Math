# Native audit follow-up

## Checkpoint reuse

The full native witness workflow accepts an optional previous run ID. It downloads
the matching shard checkpoint when available. The runner validates receipts,
source bytes, bindings and toolchain identity before reuse. Missing or invalid
checkpoints are recomputed. Artifacts can expire. Keep the original run ID and
its artifacts available.

## Structural triage

Run `python3 -m src.lean_record_triage INPUT.jsonl.gz --output triage.jsonl`.
Categories are lexical review signals. A record requiring native verification
has not been certified complete or correct.

## Independent elaboration

In an isolated environment with trusted input and a prepared Mathlib project,
run `python3 -m src.lean_independent_replay INPUT.jsonl.gz --project PROJECT --output replay.jsonl`.
This constructs a fresh file importing Mathlib for each record. Missing local
namespaces, imports or dependencies can cause failures. Lean elaboration may
execute metaprograms, so use a sandbox without credentials or network access.
A successful result does not audit axioms or establish source alignment.
This command has not been validated against the full corpus.

## Remaining work

Full corpus replay, source acquisition and licensing for additional problems,
semantic duplicate detection, measured scheduling and storage optimization,
long-term artifact storage, and Hugging Face publication recovery require
separate implementation and validation. No publication is performed here.
