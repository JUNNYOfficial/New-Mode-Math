# 数据目录与复现

本仓库包含版本控制的归档与审计材料，也有仅在本地生成的大文件。
请勿把 .gitignore 理解成整个 `data/` 都未发布。

| 路径 | Git 版本控制策略 | 用途 |
|---|---|---|
| `data/raw/` | 忽略 | 上游下载；按注册表和来源证据取得，不直接提交 |
| `data/processed/*.jsonl` | 忽略未压缩整文件 | 清洗中间产物 |
| `data/processed/*.jsonl.gz`、`*.jsonl.partNNNN.gz` | 已发布压缩归档 | 16 个来源的统一记录 |
| `data/hf/` | 分来源 Parquet 和清单已发布 | 用清单加载归档，不重复读取合并文件 |
| `data/hf/all.parquet` | 忽略 | 合并本地导出，超过 GitHub 单文件限制 |
| `data/stats.json`、`data/hf/dataset_info.json` | 已发布 | 记录数、许可标签、分片文件及哈希 |
| `data/splits/` | 已发布 | P0 train/valid/test、正式 benchmark 与隔离记录 |
| `data/quality/`、`data/provenance/`、`data/verification/` | 已发布 | P1/P2 质量和来源、验证证据 |
| `data/graph/`、`data/curriculum/`、`data/p4/`、`data/p5/`、`data/deps/` | 已发布的索引/回执及数据子集 | 按各目录说明生成派生视图；部分前提索引需本地重建 |

## 规模与加载

全量 GitHub 归档为 1,243,902 条，含 benchmark、隔离记录及未验证证明，
**不是全部可训练/可再分发的语料**。先阅读 [许可索引](../LICENSE-DATA)、
[数据来源](../SOURCES.md) 和 [P0 分区清单](splits/meta.json)。

- [全量统计](stats.json)
- [Parquet 分片清单](hf/dataset_info.json)
- [归档元数据回执](provenance/archive-metadata.json)
- [P5 验证覆盖](p5/coverage.json)
- [HOL 固定版本重放](provenance/hol-source-verified.json)

外部 [Hugging Face P4 分支](https://huggingface.co/datasets/AperLumen/theorem-proving-corpus/tree/p4/p4)
独立发布 65,162 条 CC0 Metamath 目标，非全量 GitHub 归档。
[固定发布回执](p4/hf-release.json) 记录 Hub commit、分区计数和校验信息。

```python
from datasets import load_dataset

base = "hf://datasets/AperLumen/theorem-proving-corpus@e21bca28e57701a35a8a1feb6fd8ec4258829c47/p4"
ds = load_dataset("parquet", data_files={
    "train": f"{base}/train-*.parquet",
    "validation": f"{base}/validation-*.parquet",
    "test": f"{base}/test-*.parquet",
})
```

## 复现与核验

从仓库根目录运行：

```bash
python -m src.audit_release_metadata
python -m src.audit_licenses
python -m src.premise_deps --partition train --out /tmp/p4-train-deps
```

原始语料下载需要网络及上游版本；特定原生证明器须恢复工程环境。
历史归档有独立的身份策略；新清洗默认 verbatim_v2，不会重写旧 ID。
Parquet 需要 PyArrow 或 Node 工具；导出请先写到新空目录，避免与固定版本混合。
