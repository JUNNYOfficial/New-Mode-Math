# AI4Science 形式化定理证明数据集仓库

面向 **AI for Science / 数学定理证明** 的多证明器统一语料归档与验证管线。Lean / Coq / Isabelle / Metamath / HOL 等来源具有统一格式，但原生验证覆盖不均；当前只有 Metamath 具备完整的候选逐条原生验证和已验证依赖图。未经筛选的归档不是训练就绪数据。

整体路线分两阶段：

1. **检索现有数据集** —— 以 `configs/datasets.json` 作为注册表；`status` 标记核对状态：`seed`（待核对）、`verified`（已核对）、`excluded`（已排除）。
2. **二次清洗** —— 通过本仓库的管线把异构原始数据归一化到统一 schema，再经过去重 / 过滤 / 校验产出干净 JSONL。

筛选原则：**凡捆绑第三方项目、且许可证与捆绑源码不兼容的数据集，一律排除（`excluded`）并换成具有可追溯许可信息的候选来源**（例如 CoqGym 因捆绑混合许可证的第三方项目被排除，改采 `coq-facts-props-proofs` 与 `mathcomp`）。

## 当前验证覆盖与版本状态（重建回执）

最新 [P1–P4 重建最终回执](data/provenance/rebuild-51531814313/final-status.json)（[GitHub Actions #51531814313](https://github.com/JUNNYOfficial/New-Mode-Math/actions/runs/51531814313)）记录 16 个来源、**1,254,297 条候选**。下方 1,243,902 条归档、旧分区及 P1–P5 表格是已保存的历史快照，不能与本次候选统计混用。重建工作流整体结论为 failure（Lean 3 原生构建缺少完整回执）；已完成的独立任务及远端回读证据仍有效。

| 验证层级 | 实测覆盖 / 限制 |
|---|---|
| 候选逐条原生验证 | Metamath 65,182 条（48,587 set.mm + 16,595 iset.mm），约占全部候选 5.20%；其他证明器本轮未获得逐条认证 |
| 候选 `verified` 训练视图 | 41,794 条，约占全部候选 3.33%；不同于全部原生验证记录 |
| 候选 `clean` / `near_dedup` / `all_formal` | 523,068 / 522,684 / 895,547 条；清洗、形式证明存在与已编译是不同条件 |
| Lean4 | 固定版本 mathlib4 原始项目 `lake build Mathlib` 成功，未请求 mathlib 缓存；不证明清洗后的记录边界或独立脚本可重放。历史 Lean core 48 条通过、6 模块 272 条 trace 试点，不计入新版逐条认证。 |
| Lean3 | 固定源码构建未取得完整成功回执，不能声称通过 |
| Coq / Isabelle / HOL / Mizar | 尚无本轮候选逐条认证；词法引用或源码镜像可得不等于已验证依赖图或原生编译 |

**对外发布范围：** [独立 HF 重建分支](https://huggingface.co/datasets/AperLumen/theorem-proving-corpus/tree/rebuild-51531814313/rebuild-51531814313)，commit `4f0628c241be2095ad528dd8499dd933af101e2b`，实际回读 65,181 条 CC0 Metamath（58,663 train / 3,259 validation / 3,259 test）。HF main 未替换，全量混合许可候选未发布。

Lean 原生对齐试点：[工作流](.github/workflows/native-lean-binding.yml) 使用固定源码、重建候选归档 SHA-256 与原生 elaboration 的声明字节边界，要求语句、证明及来源行严格匹配才输出独立证据，并提取 kernel 表达式直接常量引用。未匹配、无 tactic 事件或歧义记录不升级验证状态。直接常量不是完整传递依赖或公理审计，原项目 elaboration 也不同于抽取后独立重放。11 模块试点已成功（[运行 #51563931776](https://github.com/JUNNYOfficial/New-Mode-Math/actions/runs/51563931776)，[版本化回执](data/provenance/mathlib4-native-binding-51563931776.json)）：568 条候选、267 条精确绑定（47.01%）、5,363 条证明直接常量引用和 2,505 条类型直接常量引用。其余 301 条候选未获得绑定证据，不推定证明错误；267 条也不计入独立脚本重放的 verified 视图。

**P0 全量原生对齐扩展**：[分片工作流](.github/workflows/native-lean-rollout.yml) 按固定归档 SHA-256 确定性分配 7,683 个源文件、192,614 条候选至 481 个分片（每片最多 16 文件）；先执行 0–5 号分片，计划 96 个模块、12,170 条候选。新版额外采集 term InfoTree 证据，覆盖非 tactic 的证明候选；每个模块保留原生证据与原始源码，严格重新绑定，合并验证 Git blob、哈希及 ID。每轮将已绑定、未绑定、未审计分开汇总到 `data/provenance/lean-native-rollout/`；失败不隐瞒。支持通过 `start_shard` / `shard_count`（最多 48 片）分批执行，以及 `resume_run_id` 复用同版本已核对的模块回执。后续批次和独立证明重放仍未完成；不得将计划视作实际验证结果。

## 数据与来源

- [GitHub 发布版本与变更记录](CHANGELOG.md)
- [Hugging Face 数据集](https://huggingface.co/datasets/AperLumen/theorem-proving-corpus)
- [数据目录、加载方法与 Git ignore 策略](data/README.md)


清洗后的数据以 gzip 压缩的 JSONL 形式放在 `data/processed/*.jsonl.gz` 和 `data/processed/*.jsonl.partNNNN.gz`（原始 `.jsonl` 未纳入版本库，可用管线一键复现）。**每条记录都带 `license` 字段**标明其来源许可证；各数据集的具体来源、许可证与清洗方式详见 [SOURCES.md](SOURCES.md)。

历史全量归档（包含 Benchmark 和隔离记录）的 HuggingFace `datasets` 兼容 Parquet 已发布到 `data/hf/`，共 16 个来源、1,243,902 条记录。较大的来源分片存储，使用 [dataset_info.json](data/hf/dataset_info.json) 中的文件清单加载，可避免读取重复数据：

```python
import json
from pathlib import Path
from datasets import load_dataset

root = Path("data/hf")
info = json.loads((root / "dataset_info.json").read_text(encoding="utf-8"))
files = [
    str(root / name)
    for entry in info["splits"].values()
    for name in (entry.get("file_names") or [entry["file_name"]])
]
corpus = load_dataset("parquet", data_files=files, split="train")  # HF 默认分区名；全量归档
```

运行 `python3 -m src.export_hf` 可在本地重新导出各来源及合并的 `all.parquet`（合并文件超过 GitHub 单文件限制，未纳入版本库）。在无法安装 PyArrow 时，也可使用 `npm install --prefix scripts` 后运行 `node scripts/export_parquet.mjs data/processed data/hf-local`。该导出器按批写入 GZIP Parquet，并全量回读校验内容哈希。

各数据集的记录数、领域分布、许可证分布、证明长度统计见 `data/stats.json`（运行 `python3 -m src.stats` 重新生成）。

训练/验证/测试切分：`python3 -m src split` 采用 benchmark_isolation_v2 策略。MiniF2F 和 ProofNet 保留固定上游版本的 valid/test 分区；与其规范化语句直接匹配的记录，以及旧 Lean 提取中疑似含其他声明的证明，全部移入隔离集。其余记录按证明器和合并空白后的定理语句分组，做约 90/5/5 切分。全量归档不适合直接作为训练集。

| 文件 | 记录数 |
|---|---:|
| `data/splits/train-*.jsonl.gz` | 1,075,365 |
| `data/splits/valid.jsonl.gz` | 59,774 |
| `data/splits/test.jsonl.gz` | 59,651 |
| `data/splits/benchmark_valid.jsonl.gz` | 428 |
| `data/splits/benchmark_test.jsonl.gz` | 430 |
| `data/splits/quarantine-*.jsonl.gz` | 48,254 |

P0 基础分区加载方式（推荐优先使用下方 P1 质量视图筛选训练数据）：

```python
from datasets import load_dataset
ds = load_dataset("json", data_files={
    "train": "data/splits/train-*.jsonl.gz",
    "validation": "data/splits/valid.jsonl.gz",
    "test": "data/splits/test.jsonl.gz",
})
```

运行 `python3 -m src.audit_splits` 校验分区覆盖、ID 唯一性、定理分组和直接 Benchmark 重叠。详见 [P0 审计](data/splits/meta.json)。仅检查规范化文本及去 Lean 声明名后的重叠，不保证语义等价、变量重命名或跨系统翻译的污染已经清除。清洗时可用 `--drop-trivial` 剔除单一步骤的平凡证明。

> 注意：本仓库**代码**遵循[LICENSE-CODE](LICENSE-CODE)（原 GPL v2 全文）；`data/processed/` 下的**数据**分别遵循其上游许可证。请按记录和来源核对，尤其是 AFP 的逐条目许可和 Coq 的混合许可。当前统计中 lean-github、lean-workbook、leandojo 标为 `unknown`，不能据此推定已获授权。详见 [LICENSE-DATA](LICENSE-DATA)、[许可分布](data/stats.json) 和 [固定版本上游证据](licenses/upstream/manifest.json)。代码许可不覆盖第三方数据，不作统一授权或企业法务清关保证。

归档许可标签包括 BSD-2-Clause（38,151）、BSD-3-Clause（62,570）、CECILL-B / CeCILL-B（20,218）、MPL-2.0（9,175），以及 Apache-2.0、MIT、CC0-1.0、CC-BY-4.0 和多种 GPL/LGPL、CECILL 版本与 UniMath（10,527）。混合 BSD-3-Clause 或 LGPL 标签另有 283,056 条；unknown 有 258,952 条。以上为归档标签计数，不是逐条法律核验。

### P1：质量分级与近似重叠审计（历史快照）

`data/quality/summary.json` 记录逐来源、逐分区的质量计数；`matches.tsv.gz` 保留最佳训练内和评测匹配证据（ID、Jaccard、方法、类别）。质量索引按 P0 分片顺序每条一字节，并以 SHA-256 绑定原文件与索引。原始分区、Parquet 全量归档及官方评测集不被修改。

| 训练视图 | 记录数 | 筛选规则 |
|---|---:|---|
| `clean` | 447,147 | 形式证明非空、无可疑占位符、有明确声明的许可及来源线索、无检测到的评测重叠、无训练内精确 token 重复 |
| `near_dedup` | 443,446 | 在 clean 基础上排除训练内近似匹配 |
| `verified` | 41,717 | 实际通过原生 Metamath 或 Lean core 检查，且无可疑占位符、评测命中及精确训练重复；仍需独立核对许可 |
| `all_formal` | 841,321 | 有形式证明、无可疑占位符及评测命中；不要求许可明确或已编译 |

本次扫描覆盖全部 1,075,365 条训练记录与 120,285 条评测记录（含 2 条补充 ProofNet 题目），检测到 14,793 条评测匹配（10,319 精确 token、4,474 近似）及 125,810 条训练内重复候选（113,565 精确、12,245 近似）。另审计 48,254 条隔离记录的质量，但不参与匹配。全量许可分类：614,591 条明确声明、370,359 条混合或需逐条核查、258,952 条未知。

运行 `python3 -m src.audit_quality --splits data/splits --quality data/quality` 可检查所有索引、匹配 ID、视图计数及哈希。

本地生成训练数据（不重复存储全部训练数据）：

```bash
python3 -m src.corpus_quality export --splits data/splits --quality data/quality --view clean --out data/train-clean
```

`load_dataset("json", data_files="data/train-clean/train-*.jsonl.gz", split="train")` 即可加载。复现索引需 C++17 编译器和已发布的验证记录：

```bash
c++ -std=c++17 -O3 scripts/corpus_lsh.cpp -o /tmp/corpus_lsh
python3 -m src.corpus_quality build --splits data/splits --verification data/verification --out data/quality-new --helper /tmp/corpus_lsh
```

策略为区分大小写的 Unicode token 三元组集合、16 个 MinHash、8 个 LSH band、Jaccard ≥ 0.85，并要求近似候选的数字和数学操作符序列一致。Lean 3/4 在评测匹配时使用共同 family；训练内仅同 prover。短文本仅做精确匹配，超过 64 条的 LSH 桶跳过并计数。命中是文本相似而非数学等价；未命中也不保证无污染。训练内排序优先真实验证、非占位形式证明、明确声明许可、来源线索，匹配对象未必最终保留。许可声明不代表法律核验；占位符识别为保守文本启发式，可能误报。完整记录仍可追溯。索引位从低至高为：形式证明、明确许可声明、来源线索、真实验证、评测匹配、训练内精确匹配、训练内近似匹配、可疑占位符。

### P2：来源溯源、补充验证与独立 Parquet

- [来源审计](data/provenance/summary.json) 覆盖全部 1,243,902 条记录、1,339 个来源分组；详细分组见 `data/provenance/groups.jsonl.gz`，实际取得的上游证据见 [provenance_evidence.json](configs/provenance_evidence.json)。
- Lean-GitHub：144 个仓库固定版本逐一尝试获取根目录许可证；54 个版本成功取得文件（11,258 条记录），90 个版本未取得（9,751 条）。候选许可类型、commit、文件路径与 blob SHA 均有记录。根目录许可不能代替逐文件核对，未取得也不证明无许可证。
- AFP：1,048 个条目独立分组；三个条目的当前/开发网页有 BSD 声明（17,347 条记录），但未绑定归档版本 2026-12-12，不能自动改写历史许可。AutoCorres2 示例文件的 SPDX 为 BSD-2-Clause，说明不能统一覆盖为 BSD-3-Clause。
- Coq：135 个项目的已有逐行许可证标签组内一致，未重新取得每个上游原始许可证文件。Lean Workbook 上游数据卡声明 Apache-2.0，已记录固定页面及原始文件 SHA-256；本地原始文件不在，无法核对归档来源。LeanDojo 按 mathlib / Lean 依赖路径区分，源版本待核查。
- [复杂度统计](data/provenance/complexity.json) 按证明器统计证明文本长度及现有步骤数分位数、领域标签分布。是文本规模代理指标，不是数学难度评级。
- 修复后续 Coq 提取不再把 Admitted/Abort 当作有效证明，并保留终止符；Lean-GitHub 按仓库、commit、文件、定理名分组，避免跨版本拼接证明。现有归档因原始输入缺失没有重新清洗。

补充 Lean core 验证：在不含隔离集且未进行过 core 检查的 16,120 条安全子集中，4 条通过，16,116 条未通过缺少项目上下文的检查，不等于原证明无效。在原 65,230 条真实验证记录基础上增加至 65,234 条；P1 索引不变，补充报告 [lean-core-extra-summary.json](data/verification/p2/lean-core-extra-summary.json) 独立保存。

| Parquet 训练视图 | 记录数 | 发布状态 |
|---|---:|---|
| `verified_p2` | 41,720 | 3 个 Parquet 分片，含 3 条新增通过筛选的证明 |
| `clean` | 447,147 | 本地已生成并全量回读验证；按命令生成，避免重复上传大语料 |

使用 [verified_p2/dataset_info.json](data/hf-quality/verified_p2/dataset_info.json) 中的分片列表加载，勿重复读取合并本地文件：

```python
from datasets import load_dataset
ds = load_dataset("parquet", data_files="data/hf-quality/verified_p2/verified_p2-*.parquet", split="train")
```

复现任意 P1 Parquet 视图（已有 Node 导出器会逐分片及合并文件全量回读并校验内容哈希）：

```bash
npm install --prefix scripts
python3 -m src.export_quality_parquet --splits data/splits --quality data/quality --view clean --out data/hf-quality-local/clean
python3 -m src.export_quality_parquet --splits data/splits --quality data/quality --view verified --extra-verification data/verification/p2 --out data/hf-quality-local/verified_p2
python3 -m src.provenance --splits data/splits --evidence configs/provenance_evidence.json --out data/provenance-local/summary.json
python3 -m src.audit_p2 --splits data/splits --quality data/quality --provenance data/provenance --evidence configs/provenance_evidence.json --verification data/verification/p2 --prior data/verification/lean-core.jsonl.gz --parquet data/hf-quality/verified_p2
```

复现补充验证需安装 Lean 4.12 core（`python3 -m scripts.verify_lean_p2 --splits data/splits --prior data/verification/lean-core.jsonl.gz --out data/verification-p2-local --lean lean`）。它不下载或执行外部项目代码。完整 Mathlib、Coq、Isabelle、HOL、Mizar 原生环境与原始固定源码仍需配置后才能真正全量编译。

### P3：定理依赖、形式步骤与课程学习

[依赖图](data/graph/summary.json) 基于两个固定版本的 Metamath 数据库及已有原生验证记录。数据库内标签按声明顺序编号；每条 theorem→assertion 引用边记录出现次数，也记录假设引用、最大栈深和依赖深度。构建时对 86,236,370 个已展开证明标签进行栈元数和前向引用检查，原生验证证据仍来自 P0/P2。

| 项目 | 数量 |
|---|---:|
| 数据库标签节点（含公理、假设） | 153,832 |
| 已验证定理节点 | 65,182 |
| 定理→断言引用边（每条证明内唯一标签） | 1,924,808 |
| 定理→假设引用边（每条证明内唯一标签） | 506,648 |
| P0 Metamath 训练记录 | 58,635 |
| 直接引用 P0 评测定理的训练记录 | 30,540 |
| 直接或传递引用 P0 评测定理的训练记录 | 58,064 |
| 祖先包含未入档定理的训练记录 | 49,776 |
| 严格依赖视图（P1 verified train，无上述引用或不完整祖先） | 268 |

依赖风险计数可能重叠。原库中有 36 个未入档的定理，导致部分祖先不完整；这不意味着原证明无效。随机定理切分存在库依赖交叉，是否构成评测泄漏取决于任务是否允许预先访问完整库。严格视图仅保证已记录的 P0 分区依赖隔离，不保证语义隔离，也不是对全部 P1 筛选条件的传递闭包。**完整依赖图包含评测和非训练节点，不应直接作为训练集。**

[HF-ready P3 数据包](data/hf-p3/README.md) 包含两种配置：268 条 theorem–proof–steps 记录，以及 4,446 条独立形式过渡记录；两个配置来源相同，勿重复计算为独立样本。中间表达式由原有标签证明的代入及栈重放得到，最终表达式与定理语句核对一致，不是生成的自然语言推理。原生验证负责额外的 disjoint-variable 约束。

```python
from datasets import load_dataset
proofs = load_dataset("json", data_files="data/hf-p3/proof-steps.jsonl.gz", split="train")
transitions = load_dataset("json", data_files="data/hf-p3/transitions.jsonl.gz", split="train")
```

[课程索引及对齐候选](data/curriculum/summary.json) 仅基于 P0 train：447,147 条 P1 clean 记录按证明器内部的证明字符数与近似步骤数分位数（p25/p75）分级；取两项中较高的长度级别。

| 长度级别（非数学难度） | 记录数 |
|---|---:|
| short | 107,203 |
| medium | 223,232 |
| long | 116,712 |

支持按证明器、现有领域标签和级别选取，或同时要求 near_dedup、verified、closed。course 中 verified_p2 与 P1 clean 交集为 41,706 条，near_dedup 为 443,446 条。另有 26,017 对**待审对齐候选**：Lean 3/4 token 一致 8,138 对，set.mm/iset.mm 标签与语句一致 11,102 对，跨不同正式证明器末级名称相同 6,777 对。没有发现符合条件的跨 prover 完全一致自然语言配对。末级名称是弱候选信号，两种 Metamath 逻辑体系也不自动等价；所有候选标为 unverified，不直接作为语义等价训练标签。

```bash
python3 -m src.curriculum export --splits data/splits --course data/curriculum --tier short --near-dedup --out data/course-short
python3 -m src.curriculum export --splits data/splits --course data/curriculum --closed --out data/course-closed
python3 -m src.audit_p3 --splits data/splits --quality data/quality --verification data/verification --graph data/graph --course data/curriculum --hf data/hf-p3 --extra data/verification/p2
```

复现依赖图需取 [验证报告](data/verification/summary.json) 所记固定版本原始 set.mm/iset.mm，命令（不要用更新版源码替代）：

```bash
python3 -m src.metamath_graph --splits data/splits --quality data/quality --verification data/verification --setmm /path/to/set.mm --isetmm /path/to/iset.mm --out data/graph-local
python3 -m src.metamath_steps --splits data/splits --graph data/graph-local --out data/steps-local
python3 -m src.hf_p3 --steps data/steps-local --out data/hf-p3-local
python3 -m src.curriculum build --splits data/splits --quality data/quality --graph data/graph-local --extra data/verification/p2 --out data/curriculum-local
```

P3 不重写 P0 分区、P1 索引或 P2 原生验证结果。P3 版本化 JSONL 包保存在 GitHub；其完整包未独立上传 Hub。后续 P4 的独立 CC0 Metamath Parquet 已外部发布（见下文）。

### P4：依赖感知切分、完整复核及 Hugging Face 发布

独立替代分区位于 [data/p4](data/p4/README.md)，仅覆盖 set.mm/iset.mm 的 65,182 条原生已验证定理。原 P0、官方 MiniF2F/ProofNet、P1/P2/P3 完全保留。恢复 36 条未入档原库定理的精确压缩证明引用（仅用于溯源上下文，不作为训练样本），将两个数据库的精确 token 同组，并对合并依赖图的强连通分量进行拓扑分区。最大分量包含 33,738 条语料，不能随意拆开。训练/验证均不依赖后续分区（包含经原库上下文的传递依赖）；目标 90/5/5。重新执行文本近似审计，20 条训练命中不发布。

| P4 分区 | 分配记录数 | 发布目标数 |
|---|---:|---:|
| train | 58,664 | 58,644 |
| validation | 3,259 | 3,259 |
| test | 3,259 | 3,259 |

[独立审计](data/p4/audit.json) 检查了 1,126,162 条定理→定理依赖边、全部原始 1,243,902 条记录的绑定、精确 token 分组、36 条原库上下文及输出哈希。跨向后续分区依赖边为 0、跨分区精确 token 分组为 0；LSH 近似检测不保证数学语义隔离。新评测非随机 IID，并不是官方 Benchmark。P4 的 20 条近似匹配仅为原库上下文，不发布为目标样本。

[完整检查报告](data/p4/round-check.json) 记录 P0、P1、P2、P3、P4 审计结果以及本地 37 项测试通过、1 项 PyArrow 测试跳过。Hugging Face 发布仅使用原库 CC0 子集：`AperLumen/theorem-proving-corpus` 的独立 `p4` 分支及 `p4/` 目录，不覆盖原 main 文件或配置。工作流使用仓库 Secret `HF_TOKEN`，GitHub 保留 JSONL；外部发布会逐行转换为 Parquet 并完整回读校验内容（避免超长 JSON 证明的 Arrow 解析容量限制），实际通过 datasets 加载后才上传。上传后下载逐文件 SHA-256 核对，并再次加载远端记录。**发布成功**：[AperLumen/theorem-proving-corpus（p4 分支）](https://huggingface.co/datasets/AperLumen/theorem-proving-corpus/tree/p4/p4)，Hub commit `e21bca28e57701a35a8a1feb6fd8ec4258829c47`。[发布回执](data/p4/hf-release.json) 记录 12 个文件的远端校验、58,644/3,259/3,259 加载计数以及 main 未改动；[发布工作流](https://github.com/JUNNYOfficial/New-Mode-Math/actions/runs/51380311645) 已成功。

```bash
python3 -m src.dependency_split --splits data/splits --graph data/graph --setmm /path/to/set.mm --isetmm /path/to/iset.mm --out data/p4-local --helper /tmp/corpus_lsh
python3 -m src.audit_p4 --splits data/splits --graph data/graph --p4 data/p4
```

#### P4 其他证明器候选及独立验证配对

[data/p4-candidates](data/p4-candidates/summary.json) 新增 Lean 3/4、Coq、Isabelle 非隔离源文件内唯一标识符引用审计：260,476 条记录、443,388 条待审引用边。仅根据证明文本显式提及同文件、唯一声明名建立；未检查语言完整语义、遮蔽、嵌套注释或证明上下文，因此不是已认证依赖图，不参与 P4 分区或外部训练发布。另有 12,342 对 set.mm/iset.mm 同标签同语句在不同基础逻辑中各自通过原生验证；分区同组（train 11,864，validation 320，test 158），不是跨证明器语义等价证明。只有 Metamath 拥有已验证依赖边；其他证明器原生图和真正跨系统语义对齐仍待完整环境。

```bash
python3 -m src.audit_p4_candidates --splits data/splits --quality data/quality --p4 data/p4 --graph data/graph --candidates data/p4-candidates
```


### P5：全量验证覆盖与结构化评测视图

[详细报告](data/p5/README.md)｜[覆盖清单](data/p5/coverage.json)｜[原生重跑回执](data/p5/native-replay.json)｜[评测清单](data/p5/evaluation.json)。

本轮重新执行固定库 Metamath 原生验证，归档 65,182 条全部通过；对 P0 的 1,243,902 条逐记录归类，
区分原生验证、Lean 核心验证、失败尝试、缺少环境、无证明及非形式化证明。P4 上新增保守的
类型化变量改名结构筛查，保留 2,914 条验证和 3,055 条测试目标，以训练证明步数分位数分层。
这不是完整语义等价验证或独立评测集；其他证明器的完整原生重放仍待恢复固定项目环境。
P5 自动审计纳入 CI，变更输入时要求重建，不覆盖 P0/P4 或 Hugging Face 原有数据。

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
│   ├── processed/             # 压缩 JSONL 归档；未压缩 .jsonl 忽略
│   ├── hf/                    # 分来源 Parquet 与清单；all.parquet 本地生成
│   ├── splits/                # P0 固定分区
│   └── README.md              # 数据目录、审计和复现说明
└── tests/                     # 样例数据 + 单元测试
```

## 溯源与保留不同表述

* [统计清单](data/stats.json) 和 [Parquet 文件清单](data/hf/dataset_info.json) 均已纳入 Git 版本控制。
  [归档元数据回执](data/provenance/archive-metadata.json) 对全部 1,243,902 条正式分区记录重新核对来源、证明是否为空及许可证标签计数，并绑定源分片与两份清单的 SHA-256。
  `data/raw/` 和未压缩 `data/processed/*.jsonl` 被忽略，不代表压缩归档或统计被忽略。
  GitHub 归档总量与 Hugging Face `main` 数据不能自动视为一致；[P4 回执](data/p4/hf-release.json) 仅对应独立 P4 分支。
* [真实 HOL4 完整样例](data/provenance/hol4-example.json) 保留原有全部字段；`raw` 与 `statement_nl` 是可选字段，不能凭空补值。
  [来源及版本说明](SOURCES.md) 区分上游源代码 commit 与 HF 镜像 revision；[HOL 最终重放回执](data/provenance/hol-source-verified.json) 说明 94/12 条历史规范化重复，以及显式折叠空白后 95,215 条完整记录哈希全部匹配；首轮无折叠回放失败亦有留档。
  [HF 数据卡更新回执](data/provenance/hf-card-release.json) 确认外部主分支仅更新 README。
* 新清洗默认 `verbatim_v2`，对适配器输出的 prover、statement、proof、statement_nl 原值做 JSON 编码哈希，不合并内部空白、不同证明或自然语言表述。
  已有 ID 和 P0–P5 版本不重写；`legacy_v1` 用于复现历史数据（历史策略有空白折叠风险）。
  适配器本身可能仍会规范化文本，不能称为原始文件字节级保留。
* `python -m src near-dedup --input INPUT --out OUTPUT` 现在默认 Jaccard ≥ 0.95，仅输出审查候选 sidecar 并保留全部输入记录。
  相似性不是语义等价。历史 P1 的 clean / near_dedup / verified 是可选质量视图，不应作为 autoformalization 唯一语料；优先使用保留训练内不同表述的 all_formal 或 P0 归档中的训练分区（仍须核查许可、证明和评测污染）。
  历史 P1/P4 匹配阈值与数据不重写。

### 定理级前提（premise retrieval）

新增可选 `deps` 字段（源库内直接断言标签）和 `deps_status`（证据类型）。
新版 HOL 适配器保留上游 deps，标记为 `upstream_declared`，不是原生认证依赖。
缺失/null 表示未知；空列表仅表示对应证据没有报告直接前提标签。
已发布的历史 JSONL/Parquet 不覆写，历史 HOL 重放仍保留旧字段集合。

基于已原生验证的 Metamath 图生成 P4 分区独立索引（默认不混合训练和评测）。[生成回执](data/deps/summary.json) 包含全部 65,162 条目标和 1,924,102 条直接断言引用记录：

```bash
python -m src.premise_deps --partition train --out /tmp/p4-train-deps
```

用 `id` 连接原记录；`dataset` 区分 set.mm / iset.mm 的标签作用域。
包含直接引用的定理和公理，不包含局部假设；不可把空 deps 当成独立证明。
PyArrow 新导出包含可空 deps JSON 字符串及状态；Node 导出可加 `--include-deps`，
未加则不导出 deps 列；需要历史列布局时另加 `--legacy-schema`（含 trace 的记录会拒绝该模式）。避免将 evaluation sidecar 混入训练。

## 统一 schema

每条记录的核心字段（完整定义见 `schema/theorem.schema.json`）：

| 字段 | 说明 |
| --- | --- |
| `id` | 稳定唯一 id（历史 `<dataset>-<prover>-<hash>`；新生成 `<dataset>-<prover>-v2-<hash>`；含结构 trace 的新记录为 `v3`） |
| `prover` | `lean3 / lean4 / coq / isabelle / metamath / mizar / hol-light / hol4 / other` |
| `dataset` | 来源数据集名（对应注册表） |
| `statement` | 形式化命题（目标/类型） |
| `proof` | 证明脚本 / 证明项；公理或仅命题的基准为 `null` |
| `statement_nl` | 可选的自然语言表述 |
| `imports` / `source` / `license` / `assertion_type` | 文件级引入、溯源、许可证、分类 |
| `deps` / `deps_status` | 可选定理级直接前提标签及证据来源（见下文） |
| `tactics` | 可选，保持上游顺序的 tactic 字符串数组 |
| `premises` | 可选，带 `step_index` 和原始 `premise` 描述的前提出现记录；不是完整依赖图 |
| `proof_states` | 可选，每 tactic 一项 `{step_index, before, after}`，保留原始多行状态 |
| `proof_steps` | 可选，上游 trace 原对象；保留 annotated_tactic 等元数据 |
| `raw` | 可选，保留原始记录以便回溯 |

### Lean 结构化轨迹（新清洗）

- LeanDojo：已有的 `corpus.jsonl` 是文件内声明目录，不把文件级 premises 当作已用前提；若声明含 `traced_tactics` 则保留。显式传入 LeanDojo 的 theorem split JSON 可读取其原始 tactic、annotated_tactic 和 state_before/state_after；须使用对应 Lean 版本的 dataset entry（独立实验注册表 `configs/lean-trace-datasets.json` 中的候选 `leandojo-lean4`，尚未归档，许可待查）。该格式可能只有初始 goal，`source.statement_kind=initial_goal`，拼接 tactic 不等于可编译脚本。
- Lean-GitHub：保留按位置排序的 tactic、前后状态和可用位置；上游无 premise 注解时为 null。Lean Workbook 保留原始 tactic 数组，不推测 proof state。
- Mathlib / mathlib4 的 .lean 文件仍走 lexical adapter；没有原生 trace 时字段缺失/null，不按换行伪造 tactic、premise 或状态。
- 空数组表示上游明确提供空列表，null/缺失表示未提供。前提对象是观察到的引用，不保证穷尽依赖。
- 新 trace 记录使用 v3 内容标识，去重纳入四个结构字段，非 trace 仍用 v2。旧归档、旧 ID 和 P0–P5 不重写。
- PyArrow 和 Node 新 Parquet 导出保留四个可空 UTF8 JSON 数组列（`json.loads` 解码，null 保持 null）；历史 Parquet 不含这些列。请输出到新目录，不混用新旧列布局。
- 显式 benchmark split JSON 记录保留原分区与策略并进入 P0 隔离，不可视为训练数据；新来源与既有训练集的跨语料泄漏仍需另行评估。

```bash
# 已取得固定版本 LeanDojo Lean4 分区 JSON 后，单独生成评测/审计数据
python -m src clean --registry configs/lean-trace-datasets.json --dataset leandojo-lean4 --raw /path/to/test.json \
  --out /tmp/leandojo-audit/leandojo-lean4.jsonl --on-error raise
```

### 固定 Mathlib4 原生 trace 试点（P0）

历史 Mathlib4 归档对应上游 commit `e6a7f414813163f9588500eb7eb4fa0bce139429`，
其 `lean-toolchain` 为 `leanprover/lean4:v4.37.0`。
新 [原生提取器](scripts/lean_native/Extract.lean) 从 Lean elaborator InfoTree
读取真实 tactic 前后状态、源文件 UTF-8 字节范围与已解析的常量引用；
保留所有嵌套事件及语法类别，投影数组只收集已知 Lean tactic parser 节点，
不是完整执行时序/完整依赖集合。没有把常量引用伪装成完整定理依赖，也不按行拆 proof。

[试点工作流](.github/workflows/native-lean-trace.yml) 固定上游提交、工具链和 Lake manifest，
只取 `Mathlib/Data/Nat/Basic.lean` 所需缓存，原生 elaboration 成功后生成
独立的 `events.jsonl`、`records.jsonl` 和 `receipt.json`，包含校验哈希及上游许可文本。
本地 Core 4.12 smoke 与远端 Mathlib4 4.37 单模块追踪均已成功，[固定运行回执](data/provenance/mathlib4-native-pilot.json) 记录 11 条定理、195 个事件、45 个投影 tactic 与 74 个常量引用。全量提取、完整依赖图和许可证复核尚未完成。
新增独立 Parquet pilot 导出及逐行回读校验，保持四个结构字段和原始源信息；[11 条真实记录的 Parquet 回执](data/provenance/mathlib4-native-parquet-pilot.json) 已核验，第二次独立提取的 records SHA-256 与首次一致。不覆盖历史 Parquet。
试点的 statement 是已 elaborated 的类型而非旧 archive 原文；proof 为 null，
原生事件在 proof_steps 中。它不能证明历史 archive 的具体证明脚本全部可重放。
试点只作审计；不得混入训练集或自动发布 HF，P0 会隔离此类记录。

```bash
# 已有对应 commit 的干净 Mathlib4 checkout，且目标文件依赖缓存已安装
python -m src.native_lean_trace --project /path/to/mathlib4 \
  --file Mathlib/Data/Nat/Basic.lean --module Mathlib.Data.Nat.Basic \
  --commit e6a7f414813163f9588500eb7eb4fa0bce139429 --out /tmp/mathlib-native-pilot
```

### Mathlib4 分模块批处理（P2）

[固定批次计划](configs/mathlib4-native-batch.json) 先将 6 个实际源文件分为 2 个连续分片，
每个模块绑定原始 Git blob SHA；计划与提取器、Python 投影、schema、身份策略、Lean 版本和 Lake manifest 一同绑定到 checkpoint。
[批处理工作流](.github/workflows/native-lean-batch.yml) 实际运行两个分片，每个成功模块原子写出
events / records / receipt。失败或超时不影响其他模块；成功无投影 tactic 的文件明确记录
`no_projected_tactics`，不同于失败。恢复时重新校验源 SHA、回执、数据哈希、结构和原生事件，
不重复运行已验证模块；损坏的结果拒绝覆盖，需由人工保全证据后另建 checkpoint。
分片不完整、模块缺失或 ID 冲突时拒绝合并；合并产物仍只供审计，保留上游许可通知。

```bash
# 在固定 Mathlib4 checkout 生成全库模块目录（只规划，不执行）。
python -m src.native_lean_batch plan --project /path/to/mathlib4 \
  --prefix Mathlib --shard-size 8 --out /tmp/mathlib4-module-plan.json

# 从小规模固定计划单独提取分片；先按 files 列出的模块恢复 Lake cache。
python -m src.native_lean_batch files --manifest configs/mathlib4-native-batch.json --shard 0
python -m src.native_lean_batch run --project /path/to/mathlib4 \
  --manifest configs/mathlib4-native-batch.json --shard 0 --out /tmp/trace-shard-0 --timeout 240
# 同命令可恢复；只有显式 --retry-failed 才重试失败且没有原子产物的模块。
# 完成 shard 1 后合并（目录必须是新目录）。
python -m src.native_lean_batch merge --manifest configs/mathlib4-native-batch.json \
  --checkpoint /tmp/trace-shard-0 --checkpoint /tmp/trace-shard-1 --out /tmp/mathlib-batch
```

GitHub Actions 手动运行可指定先前 run ID 和 attempt，从同一仓库的 checkpoint 附件续跑；
只有完全相同的计划和提取环境才允许恢复。默认附件保留 30 天。
[6 模块批次回执](data/provenance/mathlib4-native-batch.json) 已验证：272 条定理、2,510 个原生事件、612 个投影 tactic、578 次常量引用；两次 checkpoint 验证共复用 6 个模块且未重复提取。
[全库模块目录回执](data/provenance/mathlib4-native-full-plan.json) 仅从固定 Git tree 盘点出 8,788 个模块，按 8 个/片规划 1,099 片，不执行全库编译。
全库分片提取、完整依赖图和重新发布 Parquet 尚未完成。

## 用法

核心 JSONL 清洗与部分审计只用 Python 标准库；Parquet 导入/导出需要 PyArrow（或 Node 导出工具），P1 相似度扫描需要 C++17，原生证明验证需要相应证明器及工程上下文。

```bash
# 查看已注册数据集
python -m src list-datasets

# 清洗一个 JSONL 数据集（默认阶段顺序：normalize -> enrich -> dedup -> filter -> validate）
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

- `--stages`：阶段顺序，默认 `normalize,enrich,dedup,filter,validate`
- `--require-proof / --no-require-proof`：是否丢弃无证明记录（默认要求有证明）
- `--min-statement-len N`、`--allowed-provers lean4,coq`、`--ascii-only`
- `--dedup-key prover,statement,proof`：精确去重键（默认 `prover,statement,proof,statement_nl`，有 trace 时自动包含四个结构字段；旧版复现用 `--identity-policy legacy_v1`，HOL 历史归档用 `legacy_hol_archive`）
- `--on-error warn|drop|raise`：校验失败的处理方式

使用 `--shard-lines` 时请将输出路径设为 `名称.jsonl`，在空目录中生成从 `.part0000` 开始的连续分片。统计、切分与导出会按来源合并读取，也支持逐片 gzip 压缩（如 AFP）。请勿混放同名整文件与分片，重新生成时请使用新目录以免残留旧分片。

## 运行测试

```bash
python -m unittest discover -s tests -t .
```

## 如何新增数据集 / 适配器

1. 在 `configs/datasets.json` 增加一个条目；若原始数据是 JSONL，用 `adapter=jsonl` 并配置 `field_map`（右侧支持点路径）。
2. 若是尚未支持的新格式（例如额外 TFRecord 来源；须先核对许可），在 `src/adapters/` 新增一个 `Adapter` 子类，并在 `get_adapter` 中注册。
3. 在 `src/stages.py` 新增清洗阶段函数，并加入 `_STAGES` 分发表即可被 `--stages` 调用。

## 当前实现与后续路线

| 功能 | 当前状态 |
|---|---|
| 数据注册表、统一 schema 与 16 个已归档来源 | 已实现；部分来源许可/历史版本仍待核查 |
| 已实现适配器 | JSONL、Metamath（set.mm / iset.mm）、NaturalProofs、Mizar、Lean（mathlib / mathlib4）、LeanDojo、Lean Workbook、Lean-GitHub、Coq、Coq Facts、Isabelle、PISA、HOL |
| Lean4 结构化 trace | LeanDojo / Lean-GitHub / Workbook 中实际存在的结构字段保留；已完成 6 模块原生 trace 试点及新版候选 Parquet 重建；全量原生对齐/重放尚未完成 |
| PISA | 适配器已实现，不等于 PISA 已归档 |
| HOL4 / HOL Light | 已实现 Parquet 适配器，95,215 条历史归档可从固定镜像重放；未原生编译 |
| CoqGym | 明确排除，不在待接入清单；采用 Coq Facts 与 MathComp |
| Metamath 压缩证明解码、原生校验、依赖审计 | 已完成归档 65,182 条原生验证；P4 65,162 条已发布 |
| Parquet / Hugging Face datasets 导出 | 已实现，GitHub 分来源 Parquet 已发布；HF P4 独立分支已发布并回读 |
| 非破坏性近似候选筛查 | 已实现；不等于语义等价或完全无泄漏 |
| 定理级前提索引、P5 评测视图 | 已实现 Metamath 直接依赖；其他证明器依赖证据仍不完整 |

下一步优先推进：

1. 恢复固定版本的 Lean / Coq / Isabelle / HOL 等原生工程，逐条重放实际归档证明。
2. 完成未知、混合及逐文件许可复核；保持历史审计证据与数据版本绑定。
3. 研究跨证明器经形式化验证的语义等价、依赖提取及评测泄漏检测。
4. 扩展经许可审核且有明确版本的新来源。
5. 完善增量审计、版本发布及独立评测；不覆盖已发布的固定数据版本。

## 格式、分类与编译检查

清洗阶段保留适配器输出的 `statement` 原文。去重、历史 v1 ID 和切分规则曾折叠空白，字符串内部空白有意义时可能误合并；新版清洗的 verbatim_v2 不折叠证明或自然语言，历史分区不重写。AFP 按条目目录和理论文件名中的关键词推断领域，未匹配时保留 `other`。需要重新清洗并运行 `python3 -m src.stats` 才能更新历史统计。Parquet 导出按批同时写入单来源和合并文件，默认每批最多 4096 条，累计达到 800 万字符也会触发写入。

在已配置依赖和 Lean 版本的项目目录运行 `python3 -m src.verify Example.lean --timeout 30`。仅对可信完整文件运行，外部语料请在隔离环境中执行。每个文件输出一行 JSON，任一文件未通过则退出码为 1。警告视为错误。占位符、axiom 和声明检测采用文本匹配，注释也可能触发。compiled 仅表示文件编译成功，未检查所有依赖公理，也不表示已逐条验证 JSONL 证明。


## 证明校验覆盖率

历史 [验证报告](data/verification/summary.json) 对所有记录进行了状态统计。Metamath 使用原始固定版本作为上下文，把清洗后的实际证明序列写回对应定理后运行官方 `VERIFY PROOF *`。set.mm 48,587 条、iset.mm 16,595 条全部通过。编译发现的一条失效引用（`setmm-metamath-acycgr1v`）已经从固定版本修复，并同步到 JSONL、验证集和 Parquet。Lean 4.12 核心环境中另有 48 条简单证明通过。未提供证明、自然语言证明、环境/上下文缺失的记录仍保留未验证状态。

参见 [验证方法及重跑命令](data/verification/README.md)。不要把未编译的记录用于已验证子集。


## Lean 声明提取边界

新版词法提取器（`src/adapters/lean.py`）保留嵌套注释和字符串的边界、区分顶层命令与缩进内证明、处理 Lean 3 的 begin/end 块，并记录 imports 及来源行号。该提取器仍需要原项目中的 elaboration 校验。此前历史归档仅隔离疑似边界问题；[全量重洗 #51464476308](data/provenance/reclean-all-51464476308.json) 已重新取得固定版本 mathlib / mathlib4 原始仓库并生成候选记录，仍采用词法提取而非逐条 elaboration。后续原生对齐只接受有实际证据的记录，不把词法提取结果直接标为已验证。

ProofNet 的旧记录缺少来源文件，使用固定上游版本的 [官方 ID 分区清单](configs/proofnet_splits.json) 还原；新 JSONL 提取保留来源文件。当前归档包含 ProofNet 官方 371 题中的 369 题；另外两道无自然语言证明的题目随分区清单的 `missing_from_cleaned_corpus` 提供，仅作为评测补充，不计入全量归档或训练集。污染检查也包括这两题。


### Mathlib4 具名记录的公理依赖检查

在固定的 Mathlib4 检出目录中准备 Lean 4.37.0 和对应模块的编译缓存。输入为已完成源码对齐的 named.jsonl.gz，每行需要唯一的 id、完整声明名 full_name 和 source.file。请使用可信的本地编译产物和全新的输出目录。

```bash
python -m src.audit_native_axioms /path/to/mathlib4 /path/to/named.jsonl.gz /tmp/axioms --size 1200
```

按模块分组，逐条确认 Lean 环境中的声明为定理且所属模块与源码一致，再用 Lean.collectAxioms 获取传递依赖。all.jsonl.gz 保存逐条结果，report.json 记录输入和输出摘要及覆盖范围。缺少模块、重复 ID、归属错误、漏行或使用 propext、Quot.sound、Classical.choice 以外的公理都会使命令失败。只在命令成功且报告条数符合预期时使用结果。检查会导入目标模块，不能代替独立脚本重放。

### 校对 Lean 4 导入列表

在固定版本的 Mathlib4 根目录执行下列命令，REPO 指向本仓库。输出保留显式导入的顺序、可见性、meta 和 all 标志，不添加隐式 Init。与数据集 imports 对比时使用每个条目的 module 字段。模块依赖可帮助准备重放环境，仍须重建命名空间、变量及同文件前置声明。

```bash
git ls-tree -r --name-only HEAD Mathlib | grep '\.lean$' > /tmp/mathlib-source-files.txt
lean --run "$REPO/scripts/lean_native/ReadImports.lean" /tmp/mathlib-source-files.txt > /tmp/mathlib-imports.jsonl
```
