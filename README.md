# AI4Science 形式化定理证明数据集仓库

面向 **AI for Science / 数学定理证明** 的数据集仓库，目标是建立一份跨
Lean / Coq / Isabelle / Metamath / HOL 的、可复现的**清洗后训练语料**。

整体路线分两阶段：

1. **检索现有数据集** —— 以 `configs/datasets.json` 作为注册表；`status` 标记核对状态：`seed`（待核对）、`verified`（已核对）、`excluded`（已排除）。
2. **二次清洗** —— 通过本仓库的管线把异构原始数据归一化到统一 schema，再经过去重 / 过滤 / 校验产出干净 JSONL。

筛选原则：**凡捆绑第三方项目、且许可证与捆绑源码不兼容的数据集，一律排除（`excluded`）并换成许可证干净的来源**（例如 CoqGym 因捆绑混合许可证的第三方项目被排除，改采 `coq-facts-props-proofs` 与 `mathcomp`）。

## 目录结构

```
.
├── configs/
│   └── datasets.json          # 数据集注册表（检索阶段的种子清单）
├── schema/
│   └── theorem.schema.json    # 统一数据 schema（跨 prover）
├── src/
│   ├── cli.py                 # 命令行入口
│   ├── pipeline.py            # 管线编排
│   ├── stages.py              # 清洗阶段：normalize / dedup / filter / validate
│   ├── schema.py              # schema 加载与轻量校验
│   ├── registry.py            # 注册表加载
│   └── adapters/              # 原始格式 -> 统一 schema
│       ├── base.py
│       ├── jsonl.py           # 通用 JSONL + field_map 映射
│       └── metamath.py        # Metamath .mm 解析
├── data/
│   ├── raw/                   # 原始数据（gitignore）
│   └── processed/             # 清洗后 JSONL（gitignore）
└── tests/                     # 样例数据 + 单元测试
```

## 统一 schema

每条记录的核心字段（完整定义见 `schema/theorem.schema.json`）：

| 字段 | 说明 |
| --- | --- |
| `id` | 稳定唯一 id（`<dataset>-<prover>-<hash>`） |
| `prover` | `lean3 / lean4 / coq / isabelle / metamath / hol-light / hol4 / other` |
| `dataset` | 来源数据集名（对应注册表） |
| `statement` | 形式化命题（目标/类型） |
| `proof` | 证明脚本 / 证明项；公理或仅命题的基准为 `null` |
| `statement_nl` | 可选的自然语言表述 |
| `imports` / `source` / `license` / `assertion_type` | 依赖、溯源、许可证、分类 |
| `raw` | 可选，保留原始记录以便回溯 |

## 用法

仅用标准库，无需安装依赖。

```bash
# 查看已注册数据集
python -m src list-datasets

# 清洗一个 JSONL 数据集（默认阶段顺序：normalize -> dedup -> filter -> validate）
python -m src clean --dataset minif2f --raw data/raw/minif2f.jsonl --out data/processed/minif2f.jsonl

# 仅命题、无证明的基准需要关闭 require-proof
python -m src clean --dataset minif2f --raw data/raw/minif2f.jsonl \
  --out data/processed/minif2f.jsonl --no-require-proof

# 清洗 Metamath set.mm（内置 .mm 解析器）
python -m src clean --dataset setmm --raw data/raw/set.mm --out data/processed/setmm.jsonl

# 校验已有输出
python -m src validate-file --file data/processed/minif2f.jsonl
```

常用选项（`clean`）：

- `--stages`：阶段顺序，默认 `normalize,dedup,filter,validate`
- `--require-proof / --no-require-proof`：是否丢弃无证明记录（默认要求有证明）
- `--min-statement-len N`、`--allowed-provers lean4,coq`、`--ascii-only`
- `--dedup-key prover,statement,proof`：精确去重键（默认 `prover,statement,proof`）
- `--on-error warn|drop|raise`：校验失败的处理方式

## 运行测试

```bash
python -m unittest discover -s tests -t .
```

## 如何新增数据集 / 适配器

1. 在 `configs/datasets.json` 增加一个条目；若原始数据是 JSONL，用 `adapter=jsonl` 并配置 `field_map`（右侧支持点路径）。
2. 若格式不同（如 CoqGym、PISA、HOL Light 的 TFRecord），在 `src/adapters/` 新增一个 `Adapter` 子类，并在 `get_adapter` 中注册。
3. 在 `src/stages.py` 新增清洗阶段函数，并加入 `_STAGES` 分发表即可被 `--stages` 调用。

## 上传到 Hugging Face

清洗产物在 `data/processed/`（gitignore）。用 `scripts/upload_to_hf.py` 将其发布到
Hugging Face 数据集仓库，只依赖 `huggingface_hub`：

```bash
pip install huggingface_hub

# 用 HF_TOKEN 环境变量，或先 huggingface-cli login 缓存 token
HF_TOKEN=hf_xxx python scripts/upload_to_hf.py --repo-id your-org/theorem-corpus

# 私有仓库 / 指定目录 / 不自动生成数据集卡片
python scripts/upload_to_hf.py --repo-id your-org/theorem-corpus --dir data/processed --private
python scripts/upload_to_hf.py --repo-id your-org/theorem-corpus --no-readme
```

脚本会自动创建 dataset 仓库、按 `configs/datasets.json` 推导许可证与 prover 生成
数据集卡片（README.md），然后上传目录内全部数据文件。token 读取顺序：
`--token` → `HF_TOKEN` 环境变量 → `huggingface-cli login` 缓存。

国内网络直连 `huggingface.co` 可能失败，可走镜像（`huggingface_hub` 原生支持）：

```bash
HF_ENDPOINT=https://hf-mirror.com python scripts/upload_to_hf.py --repo-id your-org/theorem-corpus
# 或等价地：python scripts/upload_to_hf.py --repo-id ... --endpoint https://hf-mirror.com
```

## 后续路线

- 完成「检索」阶段：核对注册表各条目的 URL、许可证、规模与字段，补充遗漏数据集。
- 补充适配器：LeanDojo / CoqGym / PISA / HOL Light（TFRecord）等。
- Metamath 压缩证明（RPN）解压、近似去重（归一化后 hash / 嵌入聚类）、基于真实编译器（`lean` / `coqc` 等）的语法编译校验。
- 输出 HuggingFace `datasets` 兼容格式与分片。
