# 证明验证报告

全量状态统计见 [summary.json](summary.json)，逐条编译记录见各 JSONL gzip 文件。核验对象为 1,243,902 条清洗后记录。

## Metamath

- 原始数据库版本：`metamath/set.mm@e2dd60be005e44d7f2cd549e22eaf711c4c32b04`。
- 原始数据库 Git blob SHA：set.mm `d4bf8b77920d4e9fce09ef3d618317fb0361cf29`，iset.mm `fceeb211a75edb48ff06f99142199c95d1416d48`。
- 官方验证器：Metamath 0.200.pre（17-Aug-2026），源代码来自 `metamath/metamath-exe` 的固定提交，`580b4bd5ae6f2a0d746398b0033cddccba1b418b`。
- 以原始库为上下文，将每条清洗后的平坦证明序列替换到同名、同语句的 `$p` 定理，保留活动假设和不相交变量约束；运行 `VERIFY PROOF *`，确认全库验证通过。

重跑（需安装官方 Metamath 可执行文件并下载上述固定版本的原始库）：

```bash
python3 -m src.verify_metamath --dataset setmm --source data/raw/setmm/set.mm \
  --source-blob-sha d4bf8b77920d4e9fce09ef3d618317fb0361cf29 \
  --out data/verification/setmm
python3 -m src.verify_metamath --dataset isetmm --source data/raw/isetmm/iset.mm \
  --source-blob-sha fceeb211a75edb48ff06f99142199c95d1416d48 \
  --out data/verification/isetmm
```

## Lean

使用 Lean 4.12.0 核心环境重建仅含简单可信策略的声明，关闭自动隐式变量，检查编译诊断及公理报告。记录 12,115 次核心环境检查，48 条通过、12,067 条未通过。失败可能源自未导入 Mathlib 或缺少命名空间、上下文，不能视为源项目证明无效。Lean 3、Coq、Isabelle、HOL、Mizar 的完整依赖环境尚未具备，未执行实际编译。

```bash
python3 -m scripts.verify_lean_core --lean lean
python3 -m scripts.verification_summary
```

`verified` 表示官方 Metamath 验证命令确认全库通过。`verified_core` 表示局部 Lean 核心环境编译成功。其他状态均未确认形式证明正确性。自然语言证明和缺失证明单独计数。

## 数据修复

set.mm 的 `acycgr1v` 原证明引用非活动假设 `acycgrv.1`。从固定版本重新展开证明，恢复活动假设引用。修复前后定理、记录 ID、证明分组及切分统计保持不变。修复后重新验证全库并重新导出 Parquet。
