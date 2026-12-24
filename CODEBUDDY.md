# CODEBUDDY.md

This file provides guidance to CodeBuddy Code when working with code in this repository.

> **文件名**：CODEBUDDY.md（固定，不带版本号）
> **当前版本**：v0.27 · **对应 tag**：`v0.5.0-m4` · **生成日期**：2026-12-24
> **维护方**：Agent · **上游文档**：`docs/执行手册.md` · `docs/设计方案.md`
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：在这个仓库里干活要守什么

> **新会话开工**：先读 `docs/状态.md`，用 `/start` 恢复、`/end` 收尾；无当前阶段任务卡或负责人授权不得自行进入下一阶段（阶段 8 已收尾，阶段 9「UI 优化与全芯片签核收口」待执行），不得提前打 `v1.0.0`（D22：门槛为 UI 优化达验收标准 + 全芯片签核真实结果或负责人书面接受边界）。

## 0. 常用命令

> 约定：未显式写 `.venv/` 的命令假定已激活 `.venv`（或使用系统 Python 3.11+）；依赖安装统一用 `python -m pip`。

| 目的 | 命令 |
|---|---|
| 恢复状态并开工 | `/start` |
| 阶段收尾 | `/end` |
| 安装锁定依赖（含测试） | `python -m pip install --constraint requirements.lock.txt -e '.[test]'` |
| 安装测试依赖（轻量） | `python -m pip install pytest` |
| 跑全部测试（当前基线 258 passed） | `python -m pytest tests/ -q` |
| 按阶段过滤测试（示例） | `python -m pytest tests/ -q -k m1` |
| 跑单个测试文件 | `python -m pytest tests/test_doc_headers.py -q` |
| 跑单个测试用例 | `python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q` |
| 冒烟 / 启动包文档校验 | `python tests/smoke_bootstrap.py` |
| 跑审查门禁 | `python -m pytest tests/test_stage_review_gate.py -q` |
| RTL 覆盖率（Verilator line/expr/branch/toggle + FSM 监控，替代 Python 代理） | `.venv/bin/python -m ci.run_rtl_coverage --output evidence/stage7/rtl-coverage/uart_apb.json` |
| 业务 line/cond 覆盖率采集（coverage.py，仅工程观测，不作 V1 依据） | `.venv/bin/python -m ci.run_coverage --output evidence/stage6/coverage.json` |
| IHP SG13G2 uart_apb 11 变体噪声标定 | `.venv/bin/python -m ci.run_noise_calibration --pdk ihp_sg13g2 --workers 2 --threads 2` |
| 环境漂移检查（M0，已实现） | `OSW_THREADS=4 .venv/bin/osw doctor runs/m0/m0-pass-r1/run_manifest.json --pdk-root pdk --threads 4` |
| 复算判定（M0，已实现） | `OSW_THREADS=4 .venv/bin/osw reproduce m0-pass-r1 --pdk-root pdk --threads 4` |
| CLI 模块入口 | `python -m osw.cli doctor ...` / `python -m osw.cli reproduce ...`（安装后可用 `osw`） |
| 许可 / 版本锁检查 | `python -m ci.license_check --json` |
| 拉取并校验 Sky130A | `python -m ci.fetch_pdk --pdk-root pdk` |
| 真实双跑 + R2 证据 | `OSW_THREADS=4 python -m ci.run_daily_r2 --base daily --pdk-root pdk --threads 4` |
| 前端安装依赖 | `npm --prefix web/frontend ci`（无锁文件更新场景可用 `npm --prefix web/frontend install`） |
| 前端开发 / 预览 | `npm --prefix web/frontend run dev` / `npm --prefix web/frontend run preview` |
| 前端生产构建（含 `tsc --noEmit` 类型检查） | `npm --prefix web/frontend run build` |
| M1 真实证据生成（fixture 接口测试，非 LLM） | `.venv/bin/python -m ci.run_m1_evidence` |
| 本地 LLM 评测（Ollama 真实探测 / fixture 接口测试） | `.venv/bin/python -m ci.evaluate_local_llm --provider ollama --output evidence/m1/local-llm-eval-ollama.json` |
| kepler-formal L1 评估（仅报告，不进硬验收） | `.venv/bin/python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json` |
| M2 真实证据（fixture NoiseProfile 非真实 T 标定） | `.venv/bin/python -m ci.run_m2_evidence` |
| 噪声标定输出 NoiseProfile | `.venv/bin/python -m ci.calibrate_noise --design uart_apb --pdk sky130a --profile-output evidence/m2/noise-profile.json <run-json...>` |
| OpenAI-compatible 端点评测（密钥仅环境变量） | `.venv/bin/python -m ci.evaluate_local_llm --provider openai_compatible --base-url http://127.0.0.1:8000/v1 --output evidence/m2/local-llm-eval-openai-compatible.json` |
| M3 证据生成（SBOM/离线包/Evidence/UI audit/V1~V8 诚实判定） | `.venv/bin/python -m ci.run_m3_evidence` |
| SBOM 与合规矩阵生成 | `.venv/bin/python -m ci.sbom` |
| 离线证据包校验 / 打包 | `.venv/bin/python -m ci.offline_bundle verify <bundle_dir>` / `pack <bundle_dir> --output <zip>` |
| V1~V8 验收判定 | `.venv/bin/python -m ci.v_checks --output evidence/m3/v-checks.json` |
| UI 验收/性能/无障碍审计 | `.venv/bin/python -m ci.ui_audit` |
| Playwright E2E 运行（未装依赖时如实 not_obtained） | `.venv/bin/python -m ci.run_e2e` |
| compose 配置/冒烟检查 | `.venv/bin/python -m ci.compose_smoke` |
| Web/API 一键启动（已实测，自动构建） | `docker compose -f deploy/docker-compose.yml up -d osw` |
| 本地启动后端（非 Docker，端口可换；若已构建 `web/frontend/dist` 则同时挂载 UI） | `OSW_EVENTS_DB=runs/events.sqlite3 OSW_EVIDENCE_DIR=evidence/exports .venv/bin/python -m uvicorn web.backend.app:app --reload --port 8000` |
| 真实 11 等价变体噪声标定（B-1） | `.venv/bin/python -m ci.run_noise_calibration --workers 2 --threads 2` |
| IHP SG13G2 full-chip（Chip flow，pad+seal ring） | `.venv/bin/python -m ci.run_ihp_fullchip` |
| M4 V9 spm × 3 PDK 自验（SKY130A/IHP 实跑，GF180 未获得 + 原因） | `.venv/bin/python -m ci.run_spm_3pdk --threads 2` |
| M4 第二 demo spm 11 变体噪声标定 | `.venv/bin/python -m ci.run_spm_noise_calibration --workers 2 --threads 2` |
| M4 社区化证据汇总（V9/V10/模板/多语言/WASM 边界） | `.venv/bin/python -m ci.run_m4_evidence` |
| Sky130A pad ring full-chip（Chip flow，sky130_fd_io） | `.venv/bin/python -m ci.run_sky130_fullchip` |
| 第二连通性 LVS（KLayout NetlistComparer，D21） | `.venv/bin/python -m ci.run_alt_lvs` |
| 全流程真实跑通（真实 API S0/S1 + 仿真/覆盖率/EDA） | `set -a; source .env; set +a; .venv/bin/python -m ci.run_full_flow` |
| 阶段 8 V1~V8 判定 | `.venv/bin/python -m ci.v_checks --evidence-dir evidence/stage8 --ui-audit evidence/m3/ui-audit.json --traceability evidence/m3/traceability.json --output evidence/stage8/v-checks.json` |


> 前端没有独立 lint 脚本；`run build` 先执行 `tsc --noEmit` 再做 Vite 构建，类型检查即门禁。

> 上表 `osw doctor` / `osw reproduce` 已在阶段 1 M0 实现；`docker compose -f deploy/docker-compose.yml up -d osw` 已在 M3 实测（`/health` 返回 200，见 `evidence/m3/compose-smoke.json`），自动 build、无需手动构建步骤。
> PR CI（`.github/workflows/pr-smoke.yml`）使用 Python 3.13 + Node 20，安装锁定依赖与前端依赖、构建前端、安装 Playwright Chromium，跑全部单测 + 审查门禁 + 冒烟 + license-check，并生成/上传 M1/M2/M3/M4 证据；每日 CI（`.github/workflows/daily-r2.yml`）安装锁定依赖、拉取 Sky130A PDK 与不可变 LibreLane 镜像、执行 R2 双跑并上传证据。
> `tests/test_stage_review_gate.py` 会校验 `python -m pip install pytest`、`python -m pytest tests/ -q`、`python -m pytest tests/test_doc_headers.py -q`、`python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q`、`python tests/smoke_bootstrap.py`、`python -m pytest tests/test_stage_review_gate.py -q` 在 `CODEBUDDY.md` / `README.md` / `CONTRIBUTING.md` 三处逐字一致，改命令表时须同步三处。

## 1. 这个仓库是什么

> 阶段 1（M0）已实现 `orchestrator/`、`adapters/`、`osw/`、`web/`、`ci/`、`demo/uart_apb/`、`pdk_configs/`、`deploy/`；阶段 2（M1）已实现 `agents/`、输入映射矩阵与 S0 双模式、结构化审查批注/Review 屏、Agent 活动屏 v1 与本地 LLM/kepler-formal 评估脚本；阶段 3（M2）已实现 FixLoop 受控回边/预算与事件、噪声纪律/Criterion Evaluator、Compare 噪声带、Diagnostics 引擎与屏、Layout v1 投影与屏、S2'/S5b 独立编码、OpenAI-compatible provider 与 M2 证据脚本；阶段 4（M3）已实现 PDKAdapter/IHP 配置（锁定 IHP-Open-PDK `c4b8b4...`）、SBOM/合规矩阵、compose up 实测、离线包、Evidence/Traceability 屏、KLayout 真实服务端瓦片、Playwright E2E-1~10（10/10）、B-1 真实 11 变体标定（Sky130A T=[0,0]）、IHP full-chip GDS（83 pads + seal ring）与 `evidence/m3/`（run_id=`m3-evidence-002`，V1~V8 5/8：V2/V3/V4/V5/V6）；阶段 5（M4，已完成）已实现自建 `demo/spm` 与 V9 逐 PDK 自验（SKY130A/IHP pass、GF180MCU 未获得 + 原因）、第二 demo spm 11 变体真实 T 标定（T=[0,0]）、V10 外部贡献者 not_obtained + 原因、WASM 版图 adapter 原型、RFC/贡献模板、英文 README/CONTRIBUTING、社区演示材料与 M4 证据脚本；阶段 6 V7 IHP NoiseProfile 已真实标定通过，V1~V8 现 6/8（V1/V8 未通过，边界见 `docs/状态.md` §7/§8）。

- 当前最新代码里程碑 tag 为 `v0.5.0-m4`（阶段 5 M4 已完成，待负责人验收）；阶段 6 已完成并由负责人 `/end` 收尾（无阶段 tag，报告 `docs/记录/验收报告/阶段6-—-2026-12-22.md`）；阶段 7 已完成并由负责人 `/end` 收尾（无阶段 tag，代码提交 `2cbdd41f2f89cd53de1ab3b847ac98ed49d18d99`，报告 `docs/记录/验收报告/阶段7-—-2026-12-23.md`）；阶段 8 已完成并由负责人 `/end` 收尾（无阶段 tag，代码提交 `627429f932ec6be49d1b8b3e974e449117b8b078`，报告 `docs/记录/验收报告/阶段8-—-2026-12-24.md`）；阶段 9 任务卡 `docs/任务卡/任务卡-阶段9-UI优化与全芯片签核收口.md` 待执行（D22 发布门槛，UI 优化 + full-chip 未覆盖签核项前提验证/全芯片签核）；Agent 不得自行进入结项/下一阶段、不得提前打 `v1.0.0`。
- `agents/` 为 M1 正式实现（外置提示词 + JSON Schema + 工具边界 + 四层上下文预算 + AgentInvocation/事件审计）；`tests/test_project_skeleton.py` 校验其提示词与 schema 存在；M2 `OpenAICompatibleProvider` 密钥仅经环境变量读取、不写报告/不入库（阶段 7 起默认 `OSW_LLM_API_KEY`/`OSW_LLM_BASE_URL`/`OSW_LLM_MODEL`，`.env` 不进仓库）。
- 阶段 8 已完成并由负责人 `/end` 收尾（无阶段 tag，代码提交 `627429f932ec6be49d1b8b3e974e449117b8b078`）：Sky130A `sky130_fd_io` pad ring GDS（83 pad 实例，`evidence/stage8/sky130-fullchip.json`，fullchip DRC/LVS/filler 等跳过为记录边界，转阶段 9 L-7）；第二连通性 LVS KLayout NetlistComparer MATCH（`evidence/stage8/second-lvs.json`，D21 替代方案）；真实 API 全流程 `fullflow-20261223-real`（S0/S1 `deepseek-flash` 成功、仿真 PASS、RTL 覆盖率 line+branch+cond 91.36 pass、LibreLane Classic 综合/P&R/STA/DRC/LVS/几何摘要全通过，`evidence/stage8/fullflow/evidence.json`）；`ci.v_checks` 聚合证据 V1~V8 8/8 pass（`evidence/stage8/v-checks.json`）；V8 按 D20/D21 接受外部 API 评测并明确本地零外联为缺口/延期项；D22 决定 `v1.0.0` 门槛为 UI 优化 + 全芯片签核，阶段 9 先做 full-chip 未覆盖签核项前提验证（不重跑 M0 核心流程）；`v1.0.0` 未打、未进入结项/下一阶段。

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

状态恢复与当前进度：以 `docs/状态.md` 为准（§2 当前阶段与下一步、§7 空态登记、§8 遗留项与阻塞项台账）；文档/记忆与它冲突时按现状核对后再行动。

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

### 4.1 当前已实现代码地图（M0~M4，tag `v0.5.0-m4`）

| 路径 | 职责与关键入口 |
|---|---|
| `orchestrator/engine.py` | `Orchestrator.handle(command, run_id, payload, idempotency_key)`；16 条命令：`create_run` / `start_run` / `schedule_node` / `start_node` / `record_intent` / `record_result` / `skip_node` / `open_gate` / `submit_review` / `cancel_run` / `invalidate_node` / `change_revision` / `record_noise_profile` / `evaluate_criterion` / `request_back_edge` / `record_diagnosis` |
| `orchestrator/input_mapping.py` | M1 输入映射矩阵：S0 `generate` / `validate` / `validate_degraded` / `extract_minimal` / `SKIPPED`，S1 `rtl_gen` / `review` / `SKIPPED`；用户原文只读语义与 `skipped_nodes` 编码 |
| `orchestrator/reviews.py` | 结构化批注锚点（`line_range` / `node`）、`@agent` 指令提取排序、Agent 回应配对与校验 |
| `orchestrator/event_store.py` | SQLite(WAL) append-only `events` 表 + trigger 禁止 UPDATE/DELETE；`run_seq` 严格 +1；`idempotency_keys` / `command_results` 幂等；`list_events(run_id, last_seq)` 回放 |
| `orchestrator/state.py` / `orchestrator/states.py` | `RunState.apply(event)` 读模型；13 个 `StageStatus` 与 `ALLOWED_TRANSITIONS`；先 intent 再 result；批准失效 / STALE 级联；保存 `input_mapping` |
| `orchestrator/dag.py` | `default_dag()` 线性静态流程：S0→G1→S1→G2→S2→S2'→S3→S4→G3→S5→S5b→G4→S6→G5→S7→S8→S9→S10→S11→S12→S13→S14→S15；仅 S0 / S1 / S2' / S5b 可 skip |
| `orchestrator/contracts/` | `RunManifest` / `RunEvent` / `EvidenceBundle` 校验、canonical JSON + sha256；`ContractError{code, message, detail}`；schema 在 `orchestrator/schemas/`，golden 在 `orchestrator/golden/` |
| `orchestrator/approvals.py` / `orchestrator/recovery.py` | 批准绑定与按失效拆分（`split_approvals_by_expiry`）；待定 intent 对账的恢复计划（`recovery_plan`） |
| `orchestrator/noise.py` | `validate_noise_profile` / `evaluate_criterion` 六态与 `clear/detectable/noise` 分档；T 未标定一律 `unevaluated` 且禁止优劣声明 |
| `orchestrator/diagnostics.py` | `diagnose_failure` L1/L2/L3 诊断、建议操作二次确认、日志尾部 50 行、噪声内不判回归与 T 来源 |
| `orchestrator/formal.py` | `formal_layer_projection`：S2'/S5b 独立 `SKIPPED`/`not_enabled`/`inconclusive` 编码与形式工具准入边界 |
| `agents/` | M1 Agent 层：外置提示词加载 `prompts.py` + `prompts/*.yaml`、契约 `contracts.py`、输出 schema `schemas/*.json`、四层上下文预算 `context.py`、工具边界 `tool_boundary.py`、`providers.py`（Ollama 真实本机路径 + 明确标注非 LLM 的 fixture + M2 OpenAI-compatible）、`runner.py`/`pipeline.py` 事件审计（`AgentContextBuilt` / `ContextTrimmed` / `ModelInvoked` / `ToolCalled` / `SchemaValidated`） |
| `adapters/base.py` | Adapter 生命周期 `prepare → run → collect → metrics → evidence` |
| `adapters/config.py` / `adapters/expr.py` | `adapter.yaml` 声明式加载与必填字段校验；exit-criteria 三值安全表达式求值（`pass`/`fail`/`unevaluated`） |
| `adapters/librelane/` | 锁定版 LibreLane 3.0.17 容器 adapter（`adapter.yaml` + parser + progress anchors）；未填 `version_pin` / `image_digest` 会拒绝执行 |
| `adapters/sandbox.py` | 无 shell 的 Docker 沙箱命令（non-root、read-only root、default-deny seccomp `deploy/sandbox/seccomp.json`）、路径 / 命令 / env 白名单、敏感 env 拒绝、HITL 高风险动作闸门 |
| `osw/` | `python -m osw.cli doctor\|reproduce`；`doctor.py` 环境漂移；`reproduce.py` R1–R4 与自证等级 S0–S3；`degradation.py` `choose_execution_mode()`（LLM 不可用时 `agent`/`manual`/`blocked` 降级，`agents/runner.py` 使用，`test_sandbox_v6.py` 覆盖） |
| `ci/` | `m0_pipeline.py` 真实 `uart_apb` × SKY130A 双跑；`m0_flow.py`、`v2_check.py`、`run_daily_r2.py`、`evidence.py`（自包含 bundle，禁止覆盖历史）、`noise.py` / `calibrate_noise.py`（`calibrate_noise_profile` + `--profile-output`）、`r2_sentinel.py`、`license_check.py`、`fetch_pdk.py`、`klayout_geometry_digest.py`；M1：`run_m1_evidence.py`、`evaluate_local_llm.py`（ollama/openai_compatible/fixture）、`evaluate_formal.py`；M2：`run_m2_evidence.py`；M3：`run_m3_evidence.py`、`sbom.py`、`offline_bundle.py`、`compose_smoke.py`、`run_e2e.py`、`ui_audit.py`、`v_checks.py`、`dual_pdk_compare.py`、`klayout_tile_render.py`、`run_noise_calibration.py`、`triple_criterion.py`、`run_ihp_fullchip.py`、`traceability_demo.py` |
| `web/backend/app.py` | `create_app(db_path)` FastAPI；`/health`、`/api/v1/runs/{id}/{flow,logs,events,artifacts,stream,input-mapping,review,agent,compare,diagnostics,layout}`、`POST /api/v1/input-mapping`、`POST /api/v1/runs/{id}/reviews`、`/ws/runs/{id}`；若存在 `web/frontend/dist` 则挂载到 `/` |
| `web/backend/projection.py` | 只读投影：Flow（含 `input_mapping`/S0/S1 mode、M2 回边已启用与 FixLoop 摘要）、Logs、Artifacts、Review（批注/指令/回应配对/绑定）、Agent（上下文/裁剪/工具/Token/降级）、Compare（噪声带/可比键/Markdown）、Diagnostics（自动+记录诊断）；3 条回边 M2 已启用受控执行 |
| `web/frontend/` | React 18 + strict TypeScript + Vite；`FlowView` / `ReviewView` / `LogsView` / `ArtifactsView` / `AgentView` v1（M2/M3 屏见下方 Compare/Diagnostics/Layout/Evidence/Traceability 行）；`App.tsx` 为路由/通知/状态恢复/⌘K 入口，`api.ts` 为 REST/WS/SSE 客户端 |
| `web/backend/layout.py` | Layout 投影：`.lyp` 解析与 PDK→project→session 覆盖、µm 几何 DRC 校验（拒绝像素键）、网表交叉引用、tile 懒加载计划（cache key=`geometry_digest`）；真实瓦片渲染见 `layout_tiles.py` |
| `web/frontend/src/{CompareView,DiagnosticsView,LayoutView}.tsx` | M2 新增屏；App 增加通知/状态恢复/分组迷你视图，Logs 断线自动重连 `last_seq` 补齐 |
| `deploy/copyleft_sources.yaml` / `ci/license_whitelist.yaml` | copyleft 承重件源码获取方式与许可白名单；`license_check` 强制台账 / 版本锁一致 |
| `adapters/pdk.py` | `PDKAdapter`：`signoff_deck_inventory()`、`can_compare()`；`pdk_configs/ihp_sg13g2/pdk.yaml` digest 未获得显式标注 |
| `ci/dual_pdk_compare.py` | `compare_pdk_runs`：跨 PDK 仅并排与各自 NoiseProfile 签核，禁止优于/劣于 |
| `ci/sbom.py` / `ci/offline_bundle.py` / `ci/compose_smoke.py` | SBOM+合规矩阵（E3 不进确定字段）、离线包 pack/verify、compose 配置冒烟 |
| `ci/klayout_tile_render.py` + `web/backend/layout_tiles.py` | 锁定 LibreLane 容器内 KLayout headless 瓦片栅格化；`/api/v1/runs/{id}/layout/tiles/{layer}/{z}/{x}/{y}.png`；内存缓存 key=`geometry_digest` |
| `web/backend/evidence.py` | Evidence 四段式卡片/SR 徽标/ci-bot 可见/离线导出（失败 Run 可导出不可发布）、`traceability_projection()`、`/api/v1/runs/{id}/evidence`、`/traceability` |
| `ci/ui_audit.py` / `ci/run_e2e.py` / `web/frontend/e2e/` | 16 条 UI 验收、9 屏+3 抽屉+⌘K、对比度/包体/API P95 审计；Playwright E2E-1~10 规格与如实 unavailable 报告 |
| `ci/v_checks.py` / `ci/run_m3_evidence.py` | V1~V8 逐项 honest 判定、M3 运行时证据生成（不伪造 IHP/T/LLM/E2E） |
| `ci/run_noise_calibration.py` / `ci/triple_criterion.py` | 11 个等价 uart_apb 变体（文件顺序/模块与内部信号重命名）真实 LibreLane 运行标定 NoiseProfile（支持 `--pdk sky130a|ihp_sg13g2`）、R1/R2 三重判据；`ci/run_coverage.py` 业务 Python line/branch 覆盖率采集（仅工程观测）；`ci/run_rtl_coverage.py` 锁定容器内 Verilator RTL line/expr/branch/toggle + 注入式 FSM 监控，产出 `kind=rtl_coverage` 证据（D20/L-3，V1 覆盖率口径） |
| `ci/run_ihp_fullchip.py` + `demo/uart_apb/ihp_chip/` | IHP SG13G2 full-chip：83 pad wrapper + SDC + Chip flow 配置；锁定 IHP-Open-PDK `c4b8b4...`（含 pycell4klayout-api/pypreprocessor 子模块） |
| `ci/traceability_demo.py` | 从 demo spec/RTL/TB + M0 证据派生真实需求追踪边（实现/测试/覆盖边界/审批） |
| `ci/run_spm_3pdk.py` / `ci/run_spm_noise_calibration.py` | M4 V9 spm（自建第二 demo）在 SKY130A/IHP SG13G2 真实 LibreLane 运行并逐项记录 DRC/LVS/STA/T；GF180MCU 缺 PDK 写未获得；11 变体 T 标定 |
| `ci/run_m4_evidence.py` | M4 证据汇总：V9 逐 PDK、V10 外部贡献者未获得 + 原因、WASM 原型边界、RFC/模板/多语言/社区材料检查 |
| `docs/rfcs/` / `docs/contribution-templates/` / `docs/community/` | RFC 模板（动机/证据等级/兼容影响/验收脚本改动）、新 adapter/PDK/demo 模板、社区演示日与反馈台账 |
| `web/frontend/src/wasmLayoutAdapter.ts` | 实验性浏览器端 WASM 版图 adapter 原型；不与 KLayout 服务端权威渲染器耦合、不落像素持久化 |
| `deploy/docker-compose.yml` / `deploy/Dockerfile` | compose 一键启动（自动 build，无手动构建步骤）；python/node 基础镜像均固定 @sha256 digest；worker 使用锁定 LibreLane digest |
| `web/frontend/src/{EvidenceView,TraceabilityView,CommandPalette}.tsx` | M3 新增 Evidence/Traceability 屏、⌘K 命令面板、Stage/通知/证据/追踪抽屉 |
| `ci/run_sky130_fullchip.py` + `demo/uart_apb/sky130_chip/` | Sky130A `sky130_fd_io`（`sky130_ef_io`）GPIO pad wrapper + LibreLane Chip/PadRing 配置；产出含 pad ring 的 GDS 与面积/引脚/GDS 检测报告（`evidence/stage8/sky130-fullchip.json`） |
| `ci/run_alt_lvs.py` | D21 第二连通性 LVS：KLayout NetlistComparer 比较 Magic 真实布局抽取网表 vs 参考门级网表，并核对 Netgen MATCH（`evidence/stage8/second-lvs.json`） |
| `ci/run_full_flow.py` | 阶段 8 全流程真实跑通：真实 API S0 spec_review/S1 rtl_gen → 仿真（iverilog + tb_uart.v）→ RTL 覆盖率 → LibreLane Classic EDA → GDS/证据（`evidence/stage8/fullflow/evidence.json`） |

### 4.2 测试文件职责

- `test_contracts_{manifest,events,evidence}.py`：三契约 schema / golden / 边界校验
- `test_orchestrator.py`：13 态、DAG、回放、幂等、intent→result、STALE / `ApprovalExpired`
- `test_librelane_adapter.py` / `test_sandbox_v6.py`：adapter 生命周期、沙箱与工具边界、恢复计划（`recovery_plan`）
- `test_doctor_reproduce.py` / `test_noise_r2.py`：R1–R4、噪声纪律、doctor 漂移
- `test_m0_flow.py` / `test_evidence_bundle.py`：M0 workspace / manifest、自包含证据包与防覆盖
- `test_web_projection.py`：Flow / Logs / Artifacts、SSE / WS `last_seq` 回放
- `test_license_check.py` / `test_project_skeleton.py`：许可、包骨架与 `agents/` 提示词/schema 存在断言
- `test_doc_headers.py` / `test_stage_review_gate.py`：文档头八要素、维护日志登记、命令三处一致、任务卡自包含结构
- `tests/fixtures/`：测试用静态夹具目录（非测试用例）
- M1：`test_m1_input_mapping.py`、`test_m1_agents.py`、`test_m1_review_agent.py`、`test_m1_e2e.py`：输入映射/S0 双模式、Agent schema/工具边界/上下文预算/审计、Review 与 Agent 投影、端到端证据链
- M2：`test_m2_core.py`、`test_m2_projections.py`、`test_m2_e2e.py`：噪声纪律/Criterion、受控回边/预算/STALE/ApprovalExpired、诊断引擎/二次确认、Compare 噪声带、Layout `.lyp`/µm DRC/像素拒绝、形式层独立编码、OpenAI-compatible provider、M2 证据与 REST 回放最小 E2E
- M3：`test_m3_pdk.py`、`test_m3_sbom.py`、`test_m3_evidence.py`、`test_m3_layout_tiles.py`、`test_m3_release.py`：PDKAdapter/双 PDK、SBOM/离线包/compose、Evidence/追踪矩阵、KLayout 瓦片、UI audit/V1~V8/M3 证据生成
- M4：`test_m4_spm.py`、`test_m4_community.py`：V9 spm × 3 PDK 自验（SKY130A/IHP pass、GF180MCU unavailable 诚实边界）、RFC/贡献模板、英文文档、WASM 原型边界、V10 外部贡献者未获得 + 原因与 11 变体标定规格
- 阶段 6：`test_stage6_coverage.py`：coverage.py line/branch 汇总与 V1 覆盖率/V1 不放行边界；`test_stage6_v7.py`：IHP uart_apb 标定目标与 profile 聚合
- 阶段 7：`test_rtl_coverage.py`：Verilator .dat 解析、FSM 监控注入/解析、V1 读取 RTL 覆盖率证据（不回退 Python 覆盖率）

### 4.3 环境与产物边界

- Python：`pyproject.toml` 要求 >=3.11，CI 使用 3.13；前端需 Node 18+（依赖以 `package-lock.json` 锁定，首次运行先 `npm --prefix web/frontend ci`）；真实 LibreLane 流程需 Docker 与 `pdk/`。
- `runs/`、`evidence/`、`pdk/`、`tmp/`、`.venv/`、`web/frontend/dist/` 等为本地 / 忽略产物；不要提交或清理 `tmp/`。
- PDK 根目录解析顺序：`--pdk-root` → 环境变量 `OSW_PDK_ROOT` → 当前目录 `pdk/`。
- 项目根 `原始需求-版本1.md`、`原始需求-版本2.md`、`从0到1开发流程与规范.md` 为只读本地输入，不入库。
- API 凭据：本地 `.env`（`.gitignore` 忽略、权限 600）由负责人填写 `OSW_LLM_API_KEY`/`OSW_LLM_BASE_URL`/可选 `OSW_LLM_MODEL`；Agent 不写入、不打印、不回显值；代码不读 `.env`，命令需显式 `set -a; source .env; set +a` 注入环境；密钥不进报告/日志/仓库。真实 LLM 评测用 `.venv/bin/python -m ci.evaluate_local_llm --provider openai_compatible --output evidence/stage7/local-llm-eval-api.json`（默认读 `OSW_LLM_API_KEY`/`OSW_LLM_BASE_URL`/`OSW_LLM_MODEL`）。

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
| `docs/licenses.md` | 依赖 / 工具许可台账（含锁定版本与承重件源码获取方式）；新依赖必须登记 | Agent |
| `docs/质量检查清单.md` | 关键节点（S0~S15/G1~G5）质量检查清单初稿；按 D20 执行，后期与负责人正式版合并 | Agent |
| `docs/rfcs/`、`docs/contribution-templates/`、`docs/community/` | RFC 流程与模板、新 adapter/PDK/demo 贡献模板、社区演示与反馈台账 | Agent |
| `docs/参考/协作规程.md`、`输出规范.md`、`经验库/` | 负责人提供的通用输入，只读继承 | 负责人（只读）；经验库按章节查，禁止全读；与现行文件冲突时以现行文件为准 |
| `README.md` / `CONTRIBUTING.md` / `CHANGELOG.md` | 人读入口、提交规范、tag 交付记录 | Agent |
| `.codebuddy/commands/` | 恢复与收尾唯一入口，`/init` 不重写该目录 | Agent |

修改 `CODEBUDDY.md` 时须保留文档头八要素，并同步 `docs/文档维护日志.md` 的版本、日期与 tag；版本号与日期由 `/end` 统一刷新，禁止与维护日志脱节；`tests/test_doc_headers.py` 会直接校验这些约束。前端相关验证用 `npm --prefix web/frontend run build`（含 `tsc --noEmit` 类型检查），无独立 lint 命令。

## 7. 空态登记

- `—`：代码 tag 已产生 `v0.1.0-m0` / `v0.2.0-m1` / `v0.3.0-m2` / `v0.4.0-m3` / `v0.5.0-m4` · 噪声阈值 T（Sky130A×uart_apb、Sky130A×spm、IHP×uart_apb 实测 T=[0,0]；IHP×spm 未标定）· 本项目实测数据已回填部分，未测项仍留空 · 后续阶段 `/end` 验收报告（阶段 -1/0/1/2/3/4/5/6/7/8 已归档；阶段 6/7/8 无 tag）· 成本账单 · V10 外部贡献者/试用者记录 · GF180MCU PDK · full-chip DRC/LVS/天线/密度签核（阶段 8 仅记录跳过边界，转阶段 9 L-7 前提验证；`v1.0.0` 未打，D22 门槛）。
- 可跑测试包括 M0 契约、状态机、Adapter、沙箱、CLI、UI 投影、证据/许可/M0 流程测试，M1 输入映射、Agent 契约/治理/工具边界、Review/Agent 投影、M1 e2e，M2 核心/投影/最小 E2E，M3/M4 测试，阶段 6 coverage/V7 测试及阶段 7 RTL coverage 测试（当前 258 passed；阶段 8 聚合证据 V1~V8 8/8 pass，`evidence/stage8/v-checks.json`；V8 按 D20/D21 外部 API 真实评测并标本地零外联缺口）；PR CI（`.github/workflows/pr-smoke.yml`）安装锁定依赖后跑全部单测 + 门禁 + 冒烟 + license-check + 覆盖率采集 + M1/M2/M3/M4 证据生成（远端运行尚未观测），`.github/workflows/daily-r2.yml` 跑每日 R2/证据（远端定时运行尚未观测）。
- 占位文档清单见 `docs/状态.md` §7；每阶段收尾核对一次。
