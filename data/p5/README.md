# P5 验证覆盖、结构化泄漏筛查与评测视图

P5 是 P0/P4 的独立索引与审计层，不重写任何既有数据或 Hugging Face 发布。
本轮使用 GitHub 实际发布的 25 个 P0 分片（包括隔离集）。

## P5.1 原生重跑及验证覆盖

* [native-replay.json](native-replay.json) 与两份原生日志：在固定上游数据库中替换为 P0 归档实际证明后重新执行 Metamath `VERIFY PROOF *`。set.mm 48,587 条、iset.mm 16,595 条全通过；ID 集与此前的原生验证回执完全一致。
* [coverage.json](coverage.json)：1,243,902 条逐记录状态归类，按数据集、分区、源分片聚合，并记录顺序状态账本哈希。
* 65,182 条原生验证；52 条 Lean 核心验证；28,183 条核心检查失败（不表示原工程证明错误）；897,129 条待原生重跑；225,399 条无证明；27,957 条非形式化证明。
* Lean 3/4、Coq、Isabelle、HOL、Mizar 等原生工程/版本/上下文尚未恢复；全量跨证明器重跑未完成，不能将核心环境校验代替上游项目重放。

从固定上游源码和可信原生 Metamath 可执行文件重跑：

```bash
python -m scripts.replay_metamath_p5 --splits data/splits --prior data/verification \
  --setmm /path/to/set.mm --isetmm /path/to/iset.mm \
  --metamath /path/to/metamath --out /tmp/metamath-p5
```

## P5.2–P5.4 结构化筛查及长度分层

[evaluation.json](evaluation.json) 和 [evaluation-index.jsonl.gz](evaluation-index.jsonl.gz)
基于 P4 发布目标、原库上下文及已验证图。保留常量、变量类型以及重复变量身份，
按首次出现重命名变量，连同有序必要假设计算结构哈希。
检查所有较早分区（包括未发布、仅上下文节点），再对每个评测分区的相同结构保留一个稳定 ID。

| 分区 | 原 P4 | 较早分区结构碰撞 | 同分区结构碰撞 | P5 选中 |
|---|---:|---:|---:|---:|
| validation | 3,259 | 1 | 344 | 2,914 |
| test | 3,259 | 3 | 201 | 3,055 |

使用 P4 训练集中各数据库的原生证明步数 p25/p75 划分 short/medium/long，
不使用评测分布设阈值；这是长度代理并非难度校准。P5 是 P4 的评测视图，不是独立
IID 或官方基准；评测 ID 对应 P4 数据，不能直接用于训练。结构相同仅是
审查候选（未纳入 disjoint-variable 条件）；不证明语义等价，也不能保证无数学语义泄漏。
真正跨证明器的形式化等价仍待原生环境及经验证的翻译。

## P5.5 自动审计

```bash
python -m src.p5 audit --splits data/splits --verification data/verification \
  --extra data/verification/p2 --registry configs/datasets.json \
  --p4 data/p4 --graph data/graph --out data/p5
```

CI 在输入/代码变更时完整重建并检查三个核心产物，核对回执及原生日志哈希。
`--previous-coverage PATH` 比较源分片、注册表和验证证据，提示是否必须全量重建。
`--require-native-complete` 是严格的可选发布门槛，存在待重放形式证明时非零退出
（当前应失败）。本轮未自动上传 P5 到 Hub，因为只是审计/评测索引且跨证明器验证未完成。
