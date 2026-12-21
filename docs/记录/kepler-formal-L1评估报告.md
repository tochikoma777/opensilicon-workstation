# kepler-formal L1 评估报告（M1）

> **文件名**：kepler-formal-L1评估报告.md（固定，不带版本号）
> **当前版本**：v0.1 · **对应 tag**：`v0.4.0-m3` · **生成日期**：2026-12-20
> **维护方**：Agent · **上游文档**：`docs/决策台账.md` D9 · `docs/设计方案.md` §8 / §10
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：kepler-formal L1 评估的真实运行结果、边界与采用/不采用理由

## 1. 评估范围

- 目标：按 M1 任务卡与决策台账 D9，对 kepler-formal 做 L1 评估并公开报告；**不进入 M0/M1 主链路与硬验收**，不改变 V1~V8 口径。
- 脚本：`python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json`。

## 2. 真实运行结果

- 命令：`.venv/bin/python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json`
- 证据文件：`evidence/m1/kepler-formal-eval.json`
- 探测结果（2026-12-20，Python 3.13.13）：
  - `kepler-formal`：`found=false`、`status=not_installed`；
  - `sby`：`found=false`、`status=not_installed`；
  - `yosys`：`found=false`、`status=not_installed`；
  - Python 模块 `kepler_formal` / `keplerform`：均不存在（`false`）。
- 未执行任何形式等价/形式验证命令，未产生形式验证通过/失败结论。未编造任何运行结果或指标。

## 3. 决策与理由

- 决策：`not_adopted`（当前不采用为 M0/M1 依赖或硬验收项）。
- 理由：**未获得 + 原因**：本地环境未安装 kepler-formal（`which kepler-formal` 为空）；按决策台账 D9，kepler-formal 降为 M1 评估项，不满足 M 级依赖准入前不得进入主链路；同时不引入未锁定镜像/工具。
- 硬验收影响：`hard_acceptance=false`、`m0_m1_gate_impact=none`。
- 后续再评估信号：若 M2 需要形式层（S2'/S5b）或独立环境提供固定不可变版本的 kepler-formal，须先补许可证/来源记录、锁定版本、复跑真实样例并另行裁决。

## 4. 边界

- 本报告只记录真实环境探测结果与采用/不采用理由；不声称具备形式验证能力，不改变 M0 已验收测试与证据链。
- 本报告不进入验收硬指标与 SBOM 确定字段；E3 声明不进入定稿结论。
