"""Update only the Hugging Face main README; preserve frontmatter and data files."""
from __future__ import annotations
import json
import os
from pathlib import Path
from src import corpus_quality as q

REPO = "AperLumen/theorem-proving-corpus"
CODE = "https://github.com/JUNNYOfficial/New-Mode-Math"
START = "<!-- new-mode-math-reproducibility:start -->"
END = "<!-- new-mode-math-reproducibility:end -->"


def block(root):
    stats = json.loads((root / "stats.json").read_text())
    info = json.loads((root / "hf/dataset_info.json").read_text())
    if stats["total_records"] != info["total_num_rows"]:
        raise ValueError("archive totals mismatch")
    if set(stats["datasets"]) != set(info["splits"]):
        raise ValueError("archive sources mismatch")
    lines = [START, f"**Code & reproducibility:** [{CODE}]({CODE})",
             "", "## Auditable source archive (GitHub)", "",
             f"The GitHub archive contains {stats['total_records']:,} records across {len(stats['datasets'])} sources. "
             "These are archive counts, not a claim about the contents of this Hub main branch or a fully verified training set.",
             "", f"[Statistics]({CODE}/blob/main/data/stats.json) · "
             f"[Parquet inventory]({CODE}/blob/main/data/hf/dataset_info.json) · "
             f"[Source and license notes]({CODE}/blob/main/SOURCES.md) · "
             f"[Code license]({CODE}/blob/main/LICENSE-CODE) · [Data license index]({CODE}/blob/main/LICENSE-DATA) · "
             f"[Provenance audit]({CODE}/blob/main/data/provenance/summary.json)", "",
             "| Source | Prover | Records | Declared license labels (counts) |",
             "|---|---|---:|---|"]
    for name, d in sorted(stats["datasets"].items()):
        if d["records"] != info["splits"][name]["num_examples"] or sum(d["license"].values()) != d["records"]:
            raise ValueError("archive count mismatch: " + name)
        labels = "; ".join(f"{k} ({v:,})" for k, v in sorted(d["license"].items()))
        lines.append(f"| {name} | {d['prover']} | {d['records']:,} | {labels} |")
    sample = json.loads((root / "provenance/hol4-example.json").read_text())
    lines += ["", "The code license is GPL v2; data retain upstream terms. License labels are not independent legal clearance; unknown or mixed labels require source review. See the pinned upstream notices linked in the data license index.",
              "", "Complete actual GitHub archive record (HOL4; source extraction, not native proof replay):",
              "", "```json", json.dumps(sample, ensure_ascii=False, indent=2), "```",
              f"[Record provenance]({CODE}/blob/main/data/provenance/hol4-example.json). Optional fields absent in the original row are not fabricated.",
              "", "## Verified P4 release (separate branch)", "",
              f"[P4 Parquet files](https://huggingface.co/datasets/{REPO}/tree/p4/p4) — "
              "65,162 CC0 Metamath targets (58,644 train / 3,259 validation / 3,259 test). "
              f"[Release receipt]({CODE}/blob/main/data/p4/hf-release.json). "
              "P4 uses a different split and schema from the full archive.", "",
              "Complete actual P4 JSON record (as exported; P4 intentionally omits raw and other full-archive fields):",
              "", "```json"]
    row = next(q.rows(root / "p4/train-000.jsonl.gz"))
    lines += [json.dumps(row, ensure_ascii=False, indent=2), "```", "",
              "Use the [schema](" + CODE + "/blob/main/schema/theorem.schema.json) for the archive; "
              "not all fields exist in every row. Optional deps are direct premise labels with a separate evidence status; historical files may omit them. New cleaning keeps distinct formal statements, proofs and natural-language variants. The standalone similarity review uses Jaccard >= 0.95 by default, writes candidates only, and never deletes a record based on statement similarity. Historical P1/P4 quality views retain their original thresholds and are not universal deduplication rules.",
              END]
    return "\n".join(lines)


def insert_card(existing, content):
    if existing.count(START) != existing.count(END) or existing.count(START) > 1:
        raise ValueError("malformed managed block")
    if START in existing:
        start, end = existing.index(START), existing.index(END) + len(END)
        if end <= start:
            raise ValueError("malformed managed block")
        return existing[:start] + content + existing[end:]
    # Preserve YAML front matter byte-for-byte, insert immediately after it.
    lines = existing.splitlines(keepends=True)
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            raise ValueError("unclosed card frontmatter")
        return "".join(lines[:end + 1]) + "\n" + content + "\n\n" + "".join(lines[end + 1:])
    return content + "\n\n" + existing


def publish(root=Path("data")):
    from huggingface_hub import HfApi, hf_hub_download, CommitOperationAdd
    token = os.environ["HF_TOKEN"]
    api = HfApi(token=token)
    before = api.repo_info(REPO, repo_type="dataset", revision="main").sha
    files = set(api.list_repo_files(REPO, repo_type="dataset", revision=before))
    if "README.md" not in files:
        raise ValueError("existing README not found; refusing to invent card")
    old = Path(hf_hub_download(REPO, "README.md", repo_type="dataset", revision=before, token=token)).read_bytes().decode()
    updated = insert_card(old, block(root))
    if updated != old:
        result = api.create_commit(REPO, repo_type="dataset", revision="main", parent_commit=before,
                                   operations=[CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=updated.encode())],
                                   commit_message="Link code, archive provenance and verified P4 sample")
        after = result.oid
    else:
        after = before
    read = Path(hf_hub_download(REPO, "README.md", repo_type="dataset", revision=after, token=token)).read_bytes().decode()
    if read != updated or set(api.list_repo_files(REPO, repo_type="dataset", revision=after)) != files:
        raise ValueError("remote card verification failed")
    print("HF_CARD_VERIFIED " + json.dumps({"repo": REPO, "before": before, "after": after,
                                          "changed_path": "README.md", "files_unchanged": True}), flush=True)


if __name__ == "__main__":
    publish()
