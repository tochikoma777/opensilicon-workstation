# CODEBUDDY.md

This file provides guidance to CodeBuddy Code when working with code in this repository.

> **文件名**：CODEBUDDY.md（固定，不带版本号）
> **当前版本**：v0.5 · **对应 tag**：`v0.1.0-m0` · **生成日期**：2026-12-20
> **维护方**：Agent · **上游文档**：`docs/执行手册.md` · `docs/设计方案.md`
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：在这个仓库里干活要守什么

## 0. 常用命令

| 目的 | 命令 |
|---|---|
| 恢复状态并开工 | `/start` |
| 阶段收尾 | `/end` |
| 环境漂移检查（M0，已实现） | `OSW_THREADS=4 .venv/bin/osw doctor runs/m0/m0-pass-r1/run_manifest.json --pdk-root pdk --threads 4` |
| 复算判定（M0，已实现） | `OSW_THREADS=4 .venv/bin/osw reproduce m0-pass-r1 --pdk-root pdk --threads 4` |
| 安装测试依赖 | `python -m pip install pytest` |
| 跑全部测试 | `python -m pytest tests/ -q` |
| 跑单个测试文件 | `python -m pytest tests/test_doc_headers.py -q` |
| 跑单个测试用例 | `python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q` |
| 冒烟 / 启动包文档校验 | `python tests/smoke_bootstrap.py` |
| 跑审查门禁 | `python -m pytest tests/test_stage_review_gate.py -q` |

> 上表 `osw doctor` / `osw reproduce` 已在阶段 1 M0 实现；`docker compose up` 仍是设计命令，未实现，不得当作可跑命令引用。
> 当前无构建或 lint 命令；前端构建用 `npm --prefix web/frontend run build`；PR CI 使用 Python 3.13，仅安装锁定依赖并运行单测与冒烟脚本。

## 1. 这个仓库是什么

> 阶段 1（M0）已实现 `orchestrator/`、`adapters/`、`osw/`、`web/`、`ci/`、`demo/uart_apb/`、`pdk_configs/`、`deploy/`；`agents/`、完整 9 屏 UI、FixLoop 回边、IHP full-chip 与 `docker compose up` 仍未实现（M1~M3）。

OpenSilicon Workstation（OSW）：100% 免费/开源工具链 + 可插拔开源 LLM 的人机协同数字芯片开发工作站；输入功能需求，产出开源 PDK 上 DRC/LVS 干净、时序收敛、带 IO pad ring 的完整 GDSII；全流程状态、日志、审查、迭代、证据与交互在 Web UI 完成。

架构骨架（L0~L5，详见 `docs/设计方案.md` §2）：L0 基础层（SQLite(WAL)/PostgreSQL + CAS + manifest + Docker/volare）→ L1 数据面 EDA 执行层（受限容器 Adapter）→ L2 Agent 层 → L3 控制面 Orchestrator（事件溯源状态机 + Criterion Evaluator + 诊断引擎）→ L4 API 层（FastAPI + WS/SSE）→ L5 UI 层（9 核心屏 + 3 抽屉 + ⌘K）。

三契约（详见 `docs/设计方案.md` §3）：`RunManifest`（输入快照与血缘）、`RunEvent`（append-only 事实源）、`EvidenceBundle`（`evidence.json` + 自包含 HTML）。

运行主链路：需求/RTL → S0~S15 静态 DAG + 5 个闸门；L3 Orchestrator 负责调度与状态转移，L2 Agent 负责生成/修复，L1 Adapter 在受限容器执行 EDA；事实写入 append-only RunEvent，产物写入 CAS，L4/L5 仅作投影，S15 输出 EvidenceBundle。

代码级不变量：
- append-only `events` 表是事实源，`run_seq` 单调、`last_seq` 回放、幂等键、先 intent 再 result；WS/SSE 只是投影。
- 产物按 sha256 内容寻址（CAS），旧版本永不覆盖；重跑创建 `retry_of` 新 Run。
- 批准绑定 `(revision_digest, dag_revision, policy_revision)`，上游变化自动 `ApprovalExpired`。
- 13 态状态集合；`INCONCLUSIVE` / `unevaluated` / `within_noise` / `WAIVED` / `SKIPPED` 不得显示为通过。
- 三重判据 = 几何摘要一致（+ XOR 漂移检查）∧ LVS 唯一匹配 ∧ 关键指标在 T 内；禁止用 GDS sha256 判定版图等价。
- 任何「改善/退化」声明必须附相对实测噪声阈值 T 的位置；T 未标定禁展示「优于/劣于」；FixLoop 在噪声内不自动触发。
- LLM 生成代码视为不可信：沙箱基线 + 工具边界（JSON Schema / 路径白名单 / 命令 allowlist / HITL）不得绕过。
- E3 断言不进验收硬指标与 SBOM 确定字段；推演标「推演」，未获得写「未获得 + 原因」。

## 2. 权威顺序与冲突

对 Agent（只用于范围/粒度/验收标准）：
`任务卡 > CODEBUDDY.md > docs/执行手册.md > docs/设计方案.md > docs/决策台账.md > 其他文档`

对决策：`负责人当场拍板 > 决策台账已定条目 > 设计方案 > Agent 推演`。

冲突即停：两份文档互斥 / 高优先级内部矛盾 / 高优先级与代码现状矛盾 → 停下、引双方原文 + 倾向、等负责人裁决，回写文档与任务卡后再开工；不得自行选一份执行。高优先级没说、低优先级有规定 → 按低优先级执行并在报告注明来源。

本项目已裁决：`原始需求-版本2.md` 与 `原始需求-版本1.md` 冲突时一律以版本2 为准，版本1 仅补不冲突项（决策台账 D13）。

## 3. 红线

主题列表，条文见 `docs/执行手册.md` §4：协作与两方模型；一次只做一件事、待确认项 ≤1；数据与证据诚实（不编造、失败保留、非空真实运行证据、估算与实测分列）；提交与命名（显式 git add、禁 `git clean -fd`、删除先确认、tag 只由代码里程碑触发）；全开源与零付费；M 级依赖准入；安全沙箱与凭据外置；UI 与证据链不得降级。

文档定稿另守 `docs/执行手册.md` §5.1：定稿须做语义消歧、需求事实核验、方案正确性核验；七道门禁（变更溯源、问题真实性、需求事实核验、方案正确性核验、正优化判定、独立复核、拦截规则）不依赖 Agent 自觉，由 `tests/test_stage_review_gate.py` + 负责人裁决判定；推演未裁决不得进入定稿结论；任一门禁失败即停下出冲突报告。

## 4. 模块地图与「改哪跑什么」

> 目录规格见 `docs/设计方案.md` §7；启动阶段不建实现空壳，实际目录由阶段 1（M0 地基）按卡建立。

| 改动模块 | 必须覆盖的测试范围 |
|---|---|
| `orchestrator/`（状态机、事件溯源、Criterion Evaluator） | 事件回放与幂等、13 态转移、批准失效、噪声内不触发回边（`tests/` 内对应单测 + 冒烟） |
| `adapters/`（adapter.yaml + parser + 锚点） | 每 adapter 独立 smoke test（§5.3 准入第 3 条）、指标 schema 与 exit criteria 校验 |
| `agents/`（提示词、上下文预算、SVA 闭环） | schema 校验、工具边界拒绝、Token 治理与审计记录 |
| `web/frontend/`（9 屏、噪声感知层） | 16 条 UI 验收、E2E-1~10、WCAG 2.2 AA 与 P95 预算 |
| `web/backend/`（REST/WS/SSE） | 断线 `last_seq` 补齐、幂等键、SSE 回放兜底 |
| `pdk_configs/` / `deploy/` | `signoff_deck_inventory()`、license-check、SBOM、copyleft 源码获取方式 |
| `ci/` | V1~V10 验收脚本、噪声标定、每日哨兵、evidence 生成器 |
| `docs/` 任一文档 | `python -m pytest tests/ -q` + `python tests/smoke_bootstrap.py`，并核对文档维护日志版本 / tag |
| 定稿门禁 / 变更溯源 | `python -m pytest tests/test_stage_review_gate.py -q`；变更溯源记录每条含来源 / 真实性证据 / 正优化判定 / 裁决状态；任一失败即停下 |
| `.codebuddy/commands/` | `/start` / `/end` 边界（无卡→停、挂起→停、失败→停、未开始下一阶段）不得删 |

## 5. 每阶段收尾

`/end` 是唯一收尾入口：前置校验 → 最后一遍实测（含审查门禁脚本非空结论，任一失败即停下）→ 打 tag（代码里程碑，纯文档阶段不打）→ 刷新状态 / 维护日志 / CODEBUDDY / README / CONTRIBUTING / CHANGELOG → 写下一阶段任务卡 → 归档旧卡到 `tmp/` → 收尾自检（变更溯源覆盖、门禁结论非 Agent 自审）→ 八段验收报告归档且会话同文 → 给出下一阶段难度评估与执行主体能力档位建议及理由 → 停下，不执行 `/clear` / `/init` / `/start`。

## 6. 文档体系

| 位置 | 内容 | 维护 |
|---|---|---|
| `docs/参考/原始需求.md` | 原始诉求转录 + 已定决策清单 | 负责人只读，派生由 Agent |
| `docs/决策台账.md` | 为什么这么定、代价、推翻判据 | Agent |
| `docs/设计方案.md` | 系统长什么样、为什么 | Agent |
| `docs/执行手册.md` | 流程、红线、DoD、八段验收、任务卡骨架 | Agent |
| `docs/文档维护日志.md` | 版本 ↔ tag | Agent |
| `docs/状态.md` | 现在到哪、下一步、去哪找 | Agent |
| `docs/任务卡/` | 这一阶段做什么、做到什么算完 | Agent（收尾时写下一张） |
| `docs/记录/` | 数据源手册 / 开发日志 / 成本预算 / 经验固化 / 功能总览 / 验收报告 | Agent（占位等真实数据） |
| `docs/记录/变更溯源.md` | 本轮改动来源、真实性证据、正优化判定与裁决状态 | Agent |
| `docs/参考/协作规程.md`、`输出规范.md`、`经验库/` | 负责人提供的通用输入，只读继承 | 负责人（只读）；经验库按章节查，禁止全读；与现行文件冲突时以现行文件为准 |
| `README.md` / `CONTRIBUTING.md` / `CHANGELOG.md` | 人读入口、提交规范、tag 交付记录 | Agent |
| `.codebuddy/commands/` | 恢复与收尾唯一入口，`/init` 不重写该目录 | Agent |

修改 `CODEBUDDY.md` 时须保留文档头八要素，并同步 `docs/文档维护日志.md` 的版本、日期与 tag；`tests/test_doc_headers.py` 会直接校验这些约束。

## 7. 空态登记

- `—`：代码 tag 已产生 `v0.1.0-m0` · 业务签核覆盖率 · 噪声阈值 T（延后 M2）· 本项目实测数据已回填部分，未测项仍留空 · 后续阶段 `/end` 验收报告（阶段 -1/0/1 已归档）· 成本账单。
- 可跑测试包括 M0 契约、状态机、Adapter、沙箱、CLI、UI 投影、证据/许可/M0 流程测试及启动包骨架测试；`.github/workflows/pr-smoke.yml` 跑全部单测 + 门禁 + 冒烟，`.github/workflows/daily-r2.yml` 跑每日 R2/证据（远端定时运行尚未观测）。
- 占位文档清单见 `docs/状态.md` §7；每阶段收尾核对一次。
