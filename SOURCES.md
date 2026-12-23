# 数据来源与许可（SOURCES）

本目录（`data/processed/`）中的清洗后数据来源于以下开源数据集。每条记录均带有 `license` 字段标明来源许可证。记录中的许可标签与上游声明并不等同于逐文件授权结论；未知、混合及例外来源必须独立核对。见 [LICENSE-DATA](LICENSE-DATA) 和 [固定版本上游证据](licenses/upstream/manifest.json)。

## 清洗后数据

| 数据集 | 记录数 | 许可证 | 来源 | 说明 |
| --- | --- | --- | --- | --- |
| mathlib4 | 183,731 | Apache-2.0 | <https://github.com/leanprover-community/mathlib4> | 从 `Mathlib/` 下 `.lean` 源码抽取 `theorem/lemma/example`（含 private/protected/nonrec），statement + proof。 |
| setmm | 48,587 | CC0-1.0（公有领域） | <https://github.com/metamath/set.mm> | Metamath 可证定理 `$p`，压缩证明已解压为完整 label 序列。 |
| minif2f | 489 | Apache-2.0（Lean 部分） | <https://github.com/openai/miniF2F> | 仅抽取 Lean 部分（`lean/src/*.lean`）；该部分是 statement 为主的基准，部分含真实证明。 |
| proofnet | 369 | MIT | <https://github.com/zhangir-azerbayev/ProofNet> | 自然语言 ↔ Lean 3 形式化对齐（autoformalization），`proof` 为自然语言证明。 |
| mathcomp | 16,054 | CeCILL-B | <https://github.com/math-comp/math-comp> | SSReflect 形式化数学库，从 `.v` 抽取 `Lemma/Theorem/Proposition/Corollary/Fact`（statement + `Proof…Qed`）。 |
| coq-facts-props-proofs | 165,978 | 逐记录（SPDX） | <https://huggingface.co/datasets/florath/coq-facts-props-proofs-gen0-v1> | 许可审计过的 Coq 语料，读 `props-proofs.parquet`（statement+proof），每条记录 `license` 为上游仓库 SPDX id（MIT/LGPL/CECILL/BSD/Apache/MPL/GPL/UniMath 混合）。 |
| afp | 283,056 | BSD-3-Clause 或 LGPL（逐条目） | <https://www.isa-afp.org/> | Archive of Formal Proofs，从 `.thy` 抽取 `theorem/lemma/corollary/proposition`（statement + `proof…qed`）。 |
| isetmm | 16,595 | CC0-1.0（公有领域） | <https://github.com/metamath/set.mm> | Intuitionistic Logic Explorer（iset.mm，位于 set.mm 仓库内），直觉主义/构造性数学。压缩证明已解压为 label 序列。 |
| mathlib | 70,448 | Apache-2.0 | <https://github.com/leanprover-community/mathlib> | Lean 3 数学库（mathlib4 的前身），从 `src/` 下 `.lean` 抽取 `theorem/lemma/example`（statement + proof）。 |
| naturalproofs | 27,588 | CC-BY-4.0 | <https://doi.org/10.5281/zenodo.4632538> | 自然语言定理语料（ProofWiki + Stacks + 教科书），无形式化系统（prover=other），statement/proof 均为自然语言。 |
| mizar-mml | 76,840 | GPL 和/或 CC-BY-SA（copyleft） | <https://mizar.uwb.edu.pl/system/> | Mizar 数学库（MML），从 `.miz` 抽取 `theorem`（statement + `proof…end`）。**copyleft 许可，使用前需复核**。 |
| lean-workbook | 140,214 | unknown（归档标签；待核对上游授权） | <https://huggingface.co/datasets/InternLM/Lean-Workbook> | Lean 4 问题集：自然语言表述 + `formal_statement` + 可选 tactic 证明（多数为 statement-only，`:= by sorry`）。字段来自 tags/NL 关键词。 |
| lean-github | 21,009 | unknown（按原仓库、文件核对） | <https://huggingface.co/datasets/InternLM/Lean-GitHub> | 147 个开源 Lean 4 仓库的定理+证明，按 (repo,file,theorem) 把 tactic 步骤聚合为 theorem 级（statement=初始 goal，proof=有序 tactics）。 |
| leandojo | 97,729 | unknown（代码许可证不等于提取数据许可） | <https://zenodo.org/records/10114157> | LeanDojo benchmark（Lean3 mathlib）的 `corpus.jsonl`：98.7k 定理签名（statement-only，无 tactic trace），含标准 random/novel_premises 划分。 |
| hol-light | 35,647 | BSD-2-Clause | <https://huggingface.co/datasets/phanerozoic/HOL-Light> | HOL Light 标准库的 statement + proof 抽取（parquet mirror），`type` 归一化为 theorem/definition/axiom。 |
| hol4 | 59,568 | BSD-3-Clause | <https://huggingface.co/datasets/phanerozoic/HOL4> | HOL4 标准库的 statement + proof 抽取（parquet mirror），`type` 归一化为 theorem/definition/axiom。 |

> miniF2F 的完整许可证是**按 prover 拆分**的（Metamath=MIT、Lean/Isabelle=Apache-2.0、HOL Light=BSD-2-Clause）；本仓库只包含其 Lean 部分，故标注为 Apache-2.0。
>
> coq-facts-props-proofs 是**逐记录混合许可**：数据集本身不采用单一许可，每条记录按上游仓库标注 SPDX id（如 MIT / LGPL / GPL / CECILL）。用于训练前建议按 `license` 字段过滤（例如只保留宽松许可）。

## 统一 schema 关键字段

每条记录（JSONL 的一行）包含：

| 字段 | 说明 |
| --- | --- |
| `id` | 稳定唯一 id |
| `prover` | 形式系统（lean4 / lean3 / metamath / coq / hol-light / hol4 …） |
| `dataset` | 来源数据集名 |
| `statement` | 形式化命题（新版保留适配器输出；历史 HOL 归档曾折叠空白） |
| `proof` | 证明（Metamath 为 label 序列；Lean 为证明脚本；ProofNet 为自然语言证明） |
| `statement_nl` | 自然语言表述（若有） |
| `proof_len` / `num_steps` | 证明长度 / 步数统计 |
| `field` | 数学领域标签（algebra / analysis / topology / set_theory / logic / number_theory …） |
| `license` | 来源许可证 |
| `source` | 溯源信息（文件路径等） |
| `deps` / `deps_status` | 可选定理级直接前提标签及证据来源，不等同于 imports |

## 复现方式

已知固定版本见 `configs/datasets.json`；部分来源仍缺完整历史快照或依赖环境，不能保证全量原样复现。

> 或直接运行 `python3 -m src reproduce` 一键完成「下载 → 清洗 → 压缩 → stats → export-hf → split」全部步骤（`raw_path` 已记录在 registry 中）。

```bash
# 下载原始数据（含 afp tarball、coq-facts parquet 与 hol parquet）
python3 -m src download --dataset mathlib4 --dataset setmm --dataset isetmm --dataset minif2f --dataset proofnet --dataset mathcomp --dataset afp --dataset coq-facts-props-proofs --dataset mathlib --dataset hol-light --dataset hol4

# 清洗（默认阶段：normalize -> enrich -> dedup -> filter -> validate）
python3 -m src clean --dataset mathlib4 --raw data/raw/mathlib4/Mathlib --out data/processed/mathlib4.jsonl
python3 -m src clean --dataset setmm    --raw data/raw/setmm/set.mm       --out data/processed/setmm.jsonl
python3 -m src clean --dataset isetmm   --raw data/raw/isetmm/iset.mm     --out data/processed/isetmm.jsonl
python3 -m src clean --dataset minif2f  --raw data/raw/minif2f/lean/src   --out data/processed/minif2f.jsonl --no-require-proof
python3 -m src clean --dataset proofnet --raw data/raw/proofnet/benchmark --out data/processed/proofnet.jsonl
python3 -m src clean --dataset mathcomp --raw data/raw/mathcomp           --out data/processed/mathcomp.jsonl
python3 -m src clean --dataset afp      --raw data/raw/afp                --out data/processed/afp.jsonl
python3 -m src clean --dataset coq-facts-props-proofs --raw data/raw/coq-facts-props-proofs/data --out data/processed/coq-facts-props-proofs.jsonl
python3 -m src clean --dataset mathlib  --raw data/raw/mathlib/src        --out data/processed/mathlib.jsonl
python3 -m src clean --dataset hol-light --raw data/raw/hol-light        --out data/processed/hol-light.jsonl
python3 -m src clean --dataset hol4     --raw data/raw/hol4              --out data/processed/hol4.jsonl

# 压缩以纳入版本库
gzip -9 -kf data/processed/*.jsonl

# 下游导出
python3 -m src stats && python3 -m src export-hf && python3 -m src split
```

> 版本固定：`mathlib4/mathcomp/minif2f/proofnet/setmm/isetmm/mathlib` 用 `commit`（git SHA）；`afp` 用 `release`（`afp-2026-12-12.tar.gz`）；`coq-facts-props-proofs` 用固定 HF SHA；HOL 镜像原登记为 `main`；现已通过历史归档重放固定为完整 SHA，见下方回执。

## 许可与合规说明

- 本仓库代码遵循[LICENSE-CODE](LICENSE-CODE)（原 GPL v2 全文）；`data/processed/` 下的数据遵循各自上游许可证，与代码许可证相互独立。
- 因许可证不兼容或存在使用限制而**排除/标记**的数据集（详见 `configs/datasets.json`）：
  - `coqgym`：**excluded**（捆绑 123 个第三方 Coq 项目，许可证不兼容，arxiv 2403.12627 §3）。
  - `proverbench`：**flagged**（DeepSeek Model License 有使用场景限制，使用前需人工复核）。

## LeanDojo v2 精确抽取（本地升级，可选）

当前 mathlib4 用的是轻量 Lean 源码解析器（statement + proof）。如需 **tactic 级轨迹**（`state_before / state_after / tactic / premises`），需在有 Lean 工具链 + GPU 的本地机器上跑 LeanDojo v2：

```bash
curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh
pip install lean-dojo-v2
pip install git+https://github.com/stanford-centaur/PyPantograph
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126
export GITHUB_ACCESS_TOKEN=<token>
```

```python
from lean_dojo_v2.database import DynamicDatabase
DynamicDatabase().trace_repository(
    url="https://github.com/leanprover-community/mathlib4",
    commit="<固定 commit sha>",
    build_deps=False,
)
```

再用 `lean_dojo_v2.lean_dojo.data_extraction.dataset` 转成 JSONL 后接入本仓库的 `clean` 管线。

## P2 许可证证据审计

见 [来源分组汇总](data/provenance/summary.json) 与 [固定版本证据清单](configs/provenance_evidence.json)。未取得原始文件和归档哈希的来源仍标为待核查，不自动授予许可；根目录许可证并非逐文件授权证明。

## HOL 来源链：区分源代码与镜像 revision

[归档元数据审计](data/provenance/archive-metadata.json) 已从全部 P0 分区重建并核对：

| 来源 | 原始代码仓库固定 commit（每条记录 source.commit） | 归档条数 |
|---|---|---:|
| HOL4 | [ab6450c497d986a09043c9e930c36841ba93fbdb](https://github.com/HOL-Theorem-Prover/HOL/tree/ab6450c497d986a09043c9e930c36841ba93fbdb) | 59,568 |
| HOL Light | [87433ef35d8404ef3e336b8bdef8eddd09c768ff](https://github.com/jrh13/hol-light/tree/87433ef35d8404ef3e336b8bdef8eddd09c768ff) | 35,647 |

镜像分别为 [phanerozoic/HOL4](https://huggingface.co/datasets/phanerozoic/HOL4) 和
[phanerozoic/HOL-Light](https://huggingface.co/datasets/phanerozoic/HOL-Light)。源代码 commit 不等于 HF 镜像 commit。
早期下载未记录镜像 SHA，无法单凭 59,662 与 59,568 的差额推断 94 条的真实原因。
`python -m scripts.audit_hol_source` 从 HF 固定候选镜像快照重新执行历史 legacy_v1 规则，
记录文件 SHA、原始证明非空数、精确重复（分有无证明）、空语句和无证明数量，并按完整记录哈希多重集合比对 P0。
只有完整匹配才可认定该镜像版本能够复现归档；并不等同于证明它就是早期下载时的镜像版本。

### 首次固定镜像重放结果（计数吻合，完整记录尚未复现）

[首次重放回执](data/provenance/hol-source-replay.json)：

| 镜像 | 固定候选镜像 SHA | 原始记录 | 原始非空证明 | 有证明精确重复 | 保留 |
|---|---|---:|---:|---:|---:|
| HOL4 | `14c9a6bfe42ce57fdb7190ce41e7c171925b1780` | 73,143 | 59,662 | 94 | 59,568 |
| HOL Light | `0130160f71456413fd6caf320055721cafbd6682` | 38,435 | 35,659 | 12 | 35,647 |

非空证明差额在候选快照中均由历史规范化三元组精确去重产生（不是近似去重）。
完整记录多重集合比对未通过：HOL4 有 56,536 条、HOL Light 有 22,415 条未找到完全相同的归档记录。
因此不将候选镜像 SHA 写成已经认证的历史下载版本；需进一步检查匹配 ID 的逐字段差异。
脚本已固定上述候选版本并输出字段差异计数。镜像文件 SHA-256 见回执。


### 第二轮逐字段诊断

[逐字段回执](data/provenance/hol-source-diagnostic.json)：HOL4 和 HOL Light 的归档 ID 全部一一对应，
缺失及额外 ID 均为 0；唯一不同字段为 statement（分别 56,536 和 22,415 条），proof/source 等字段均匹配。
历史 `normalize` 实现曾折叠 statement 的空白。本轮新增历史归档模式的显式归一化回放，
同时保留原始适配器输出的逐字段比对；必须通过完整记录哈希才视为可复现。

### 第三轮：完整历史归档重放通过

[最终重放回执](data/provenance/hol-source-verified.json)：两个固定镜像使用历史空白折叠规则后，
95,215 条归档记录的完整 JSON 内容哈希多重集合完全一致，缺失及额外记录均为 0。
因此注册表 `configs/datasets.json` 已固定为上方的两个镜像 SHA。
这证明当前固定版本可以重建历史归档，不证明它就是当初下载时的版本，也不证明 HOL 原生编译已完成。
现代无损清洗仍保留 adapter 输出；仅显式选择 `--identity-policy legacy_hol_archive` 才会折叠历史 HOL statement。

```bash
python -m src download --dataset hol4 --dataset hol-light
python -m src clean --dataset hol4 --raw data/raw/hol4/train.parquet --out /tmp/hol4.jsonl --identity-policy legacy_hol_archive
python -m src clean --dataset hol-light --raw data/raw/hol-light/train.parquet --out /tmp/hol-light.jsonl --identity-policy legacy_hol_archive
python -m scripts.audit_hol_source
```
