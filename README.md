<div align="center">

<h1>OpenSilicon Workstation（OSW）</h1>

<p><strong>开源、证据优先的数字芯片开发工作站</strong><br/>
从自然语言需求，到开源 PDK 上可追溯、可复现、带 IO pad ring 的 GDSII</p>

<p>
  <img src="https://img.shields.io/badge/release-v1.0.0-2563eb?style=flat-square" alt="release v1.0.0"/>
  <img src="https://img.shields.io/badge/license-Apache--2.0-blue?style=flat-square" alt="Apache-2.0"/>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+"/>
  <img src="https://img.shields.io/badge/node-18%2B%20%28CI%2020%29-5FA04E?style=flat-square&logo=nodedotjs&logoColor=white" alt="Node 18+"/>
  <img src="https://img.shields.io/badge/tests-262%20passed-brightgreen?style=flat-square" alt="tests 262 passed"/>
  <img src="https://img.shields.io/badge/V1--V8-8%2F8%20pass-16a34a?style=flat-square" alt="V1-V8 8/8 pass"/>
  <img src="https://img.shields.io/badge/full--chip%20signoff-not%20passed-d97706?style=flat-square" alt="full-chip signoff not passed"/>
</p>

<p>
  <a href="#为什么是-osw">为什么是 OSW</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#架构与数据流">架构</a> ·
  <a href="#界面预览">界面预览</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#实测结果与诚实边界">实测结果</a> ·
  <a href="#文档">文档</a> ·
  <a href="#贡献">贡献</a>
</p>

</div>

---

OSW（OpenSilicon Workstation）把「自然语言功能需求 → 开源 PDK 上 DRC/LVS 干净、时序收敛、带 IO pad ring 的 GDSII」压缩到「一个人 + 一套 100% 免费/开源工具链 + 一个浏览器界面」。它不把“跑通一次”当成结论：每阶段 exit criteria 可程序化判定，每条结论沿证据链回溯到原始报告与产物 digest，可复现性按 R1~R4 与**实测噪声阈值 T** 分层判定，审查、迭代、证据与交互统一在一个 Web 工作台完成。

> **先看边界**：`v1.0.0` 已发布，但 **full-chip 签核未通过**（KLayout DRC 1367 违例全在 pad 环带、Netgen LVS 顶层 pin matching 失败、Magic DRC/Density/Filler/Antenna 与 KLayout LVS deck 超止损、Magic-vs-KLayout XOR=89）。该边界由负责人 D25 书面接受、D26 确认发布；**不宣称签核通过或商业 sign-off 等价**。完整事实见 [阶段 10 L-7 复测记录](docs/记录/阶段记录/阶段-10-L-7签核复测记录.md) 与 [结项总结报告](docs/记录/结项总结报告.md)。

**适合谁**：想用 100% 开源工具链走通 130/180nm 数字芯片流程、并需要可追溯证据链的工程师 / 研究教学团队 / 开源 EDA 贡献者；需要把审查、诊断、证据导出与 UI 交互做成闭环的平台构建者。

**不适合谁**：需要商业 sign-off 等价、先进工艺、模拟/混合信号、DFT 主链路或直接付费流片交付的场景（详见下方「已知问题与边界」与「已裁决不做」）。

## 为什么是 OSW

| 你的困惑 | OSW 的做法 |
|---|---|
| 开源 EDA 工具零散，每一步都在手工拼命令 | 静态 DAG（S0~S15 + 5 个闸门）由 Orchestrator 统一调度；Flow、日志、审查、迭代、证据都在一个浏览器工作台 |
| “跑通一次”但结果不可复现 | R1~R4 分层 + 同条件双跑 + ≥11 等价变体标定实测噪声阈值 T；T 未标定一律 `unevaluated`，禁止“优于/劣于” |
| 结论无法回溯，不知道数字从哪来 | append-only `events` 表为事实源 + 内容寻址 CAS + 三契约（`RunManifest` / `RunEvent` / `EvidenceBundle`）；UI 只做投影 |
| 商业 EDA 昂贵且有 NDA | 100% 免费/开源工具链（LibreLane / OpenROAD / Yosys / KLayout / Magic / Netgen / Verilator / iverilog），零项目付费支出 |
| LLM 生成的 RTL/脚本不敢直接跑 | LLM 输出视为不可信：受限容器沙箱、seccomp、路径/命令/env 白名单、JSON Schema 校验、工具边界与高风险 HITL 闸门 |
| UI 只是“附属页面” | UI 是核心亮点：9 核心屏 + 3 抽屉 + ⌘K，唯一核心 KPI 是**决策延迟**（失败后多久知道发生了什么、为什么、下一步点哪里） |

**当前状态**：`v1.0.0`（2026-12-25，annotated tag `0b9e944...` 指向代码提交 `ba590a7...`）；V1~V8 8/8 pass（阶段 8/9 证据）；结项收尾已完成（D27）；负责人 2026-12-28 D28 授权重开 L-7 全芯片签核，现行任务卡为阶段 13 `docs/任务卡/任务卡-阶段13-全芯片签核收口.md`（待执行），维护卡保留挂起；full-chip 签核未通过事实保留、不宣称签核通过。详见 [`docs/状态.md`](docs/状态.md) 与 [`docs/记录/结项总结报告.md`](docs/记录/结项总结报告.md)。回归基线：262 passed · 门禁与文档头 88 passed · smoke 24/24 · license-check pass · 前端构建通过。

## 核心能力

| 能力 | 说明 |
|---|---|
| 端到端阶段编排 | 默认静态 DAG：`S0 → G1 → S1 → G2 → S2 → S2' → S3 → S4 → G3 → S5 → S5b → G4 → S6 → G5 → S7 → S8 → S9 → S10 → S11 → S12 → S13 → S14 → S15`；13 态状态机、审批绑定 `(revision_digest, dag_revision, policy_revision)`、上游变化触发 `ApprovalExpired` / `STALE` 级联；S2'/S5b 形式层默认显式 `SKIPPED/not_enabled` |
| 事件溯源与三契约 | `RunManifest`（输入快照与血缘）、`RunEvent`（append-only 事实源，`run_seq` 单调、`last_seq` 回放、幂等键、先 intent 再 result）、`EvidenceBundle`（`evidence.json` + 自包含 HTML）；SQLite(WAL) trigger 禁 UPDATE/DELETE |
| 可复现与噪声纪律 | 三重判据 = 几何摘要一致（+ XOR 漂移检查）∧ LVS 唯一匹配 ∧ 关键指标在 T 内；Criterion Evaluator 六态（`pass` / `fail` / `within_noise` / `waived` / `unevaluated` / `error`）；T 未标定禁展示“优于/劣于”；禁止用 GDS sha256 判版图等价 |
| 受控迭代（FixLoop） | 3 类受控回边（S9→S5、S10/S11→S6、S2/S3→S1）+ 预算；回边必须满足“差异在实测 T 外 + 允许类别 + 预算未耗尽 + 人工确认”；噪声内不自动触发 |
| 诊断引擎 | L1/L2/L3 诊断、建议操作与二次确认、日志尾部 50 行、噪声内不判回归、T 来源透明；失败后回答“发生了什么、可能原因、下一步” |
| 人机协同 Agent | 外置提示词 YAML、JSON Schema 输出校验、四层上下文预算与裁剪审计、工具边界、provider 抽象（Ollama / OpenAI-compatible / 明确标注非 LLM 的 fixture）、模型不可用时 `agent/manual/blocked` 降级 |
| 安全沙箱 | 无 shell 的 Docker 沙箱命令（non-root、只读根、默认拒绝 seccomp、路径/命令/env 白名单、敏感 env 拒绝、高风险 HITL），全部基线纳入 V6 自动化测试 |
| 证据与离线 | 四段式结论卡（声明 → 依据 → 验证 → 边界）、自包含离线证据包、SHA-256 校验、失败 Run 可导出不可发布、`ci-bot` 批准可见、需求追踪矩阵、KLayout 服务端真实瓦片（µm 坐标，不落像素持久化） |
| 全开源合规 | 许可证白名单 + 锁定版本/镜像 digest + SBOM/合规矩阵（E3 断言不进确定字段）+ copyleft 源码获取台账；PDK 不重分发 |
| 界面核心亮点 | 9 核心屏（Flow / Review / Logs / Layout / Compare / Diagnostics / Traceability / Evidence / Agent）+ Artifacts 辅助屏 + 3 抽屉 + ⌘K；16 条 UI 验收 + E2E-1~10 + US-1 真实路径 |

## 架构与数据流

```mermaid
flowchart TB
  subgraph L5["L5 UI · React 18 + TypeScript + Vite"]
    UI["9 核心屏 + 3 抽屉 + ⌘K"]
  end
  subgraph L4["L4 API · FastAPI"]
    API["REST / WS / SSE · last_seq 回放"]
  end
  subgraph L3["L3 控制面 · Orchestrator"]
    ORCH["事件溯源状态机 · Criterion Evaluator · 诊断引擎"]
  end
  subgraph L2["L2 Agent 层"]
    AG["提示词 / 契约 / 上下文预算 / 工具边界 / provider 抽象"]
  end
  subgraph L1["L1 EDA 执行层 · 受限容器 Adapter"]
    EDA["LibreLane 3.0.17 · OSS EDA · 沙箱"]
  end
  subgraph L0["L0 基础层"]
    BASE["append-only events · CAS · Manifest · SQLite/PostgreSQL · Docker/volare"]
  end
  UI --> API --> ORCH
  ORCH --> AG --> EDA
  ORCH --> BASE
  EDA --> BASE
```

**一条 Run 的流转**：

```text
需求 / RTL / TB 输入
  → RunManifest（快照 + 血缘）
  → S0~S15 静态 DAG（5 个闸门：G1~G5）
      L3 Orchestrator 调度与状态转移
      L2 Agent 生成 / 修复（工具边界 + 上下文预算）
      L1 Adapter 在受限容器执行 EDA
  → RunEvent（append-only 事实源：run_seq 单调 / 幂等 / intent → result）
  → CAS 产物（sha256 内容寻址，旧版本永不覆盖；重跑创建 retry_of 新 Run）
  → Criterion Evaluator（噪声 T / 六态 / 三重判据）
  → S15 EvidenceBundle（evidence.json + 自包含 index.html）
```

代码级不变量：`events` 表只追加不修改；`run_seq` 严格 +1；WS/SSE 只是投影；批准绑定三元组；`INCONCLUSIVE` / `unevaluated` / `within_noise` / `WAIVED` / `SKIPPED` 不得显示为通过；任何“改善/退化”声明必须附相对 T 的位置；E3 断言不进验收硬指标与 SBOM 确定字段。

## 界面预览

<p align="center">
  <img src="docs/资源/readme/flow.png" alt="OSW Flow 屏：S0~S15 阶段 DAG、5 个闸门、受控回边与实时状态" width="100%"/>
</p>

<p align="center"><sub><b>Flow</b>：S0~S15 阶段 DAG、5 个闸门、受控回边与实时状态（可展开阶段详情与日志）</sub></p>

| Review：结构化批注与 @agent 回应配对 | Evidence：四段式结论卡与 S/R 徽标 |
|---|---|
| <img src="docs/资源/readme/review.png" alt="Review 屏：批注、@agent 指令配对与审查决策" width="100%"/><br/><sub>结构化批注、`@agent` 指令与 Agent 回应配对、闸门审查决策</sub> | <img src="docs/资源/readme/evidence.png" alt="Evidence 屏：四段式结论卡、自证 S0 与可复现 R1 徽标" width="100%"/><br/><sub>四段式结论卡、自证 S0 / 可复现 R1 徽标、离线证据包导出</sub> |

| Compare：噪声带与判定（within_noise / unevaluated） | Diagnostics：噪声结论、可能原因与下一步操作 |
|---|---|
| <img src="docs/资源/readme/compare.png" alt="Compare 屏：baseline/current/delta 与噪声带 T 位置" width="100%"/><br/><sub>baseline / current / delta 与噪声带 T 位置；T 内差异灰显，T 未标定不展示优劣</sub> | <img src="docs/资源/readme/diagnostics.png" alt="Diagnostics 屏：噪声结论、故障原因与修复建议、日志尾部" width="100%"/><br/><sub>噪声结论、可能原因概率、建议操作与日志尾部；T 来源可追溯</sub> |

| Traceability：需求—测试—证据双向追踪 | Logs：append-only 事件流与 last_seq 补齐 |
|---|---|
| <img src="docs/资源/readme/traceability.png" alt="Traceability 屏：需求/测试/追踪边与双向断链" width="100%"/><br/><sub>需求 / 测试 / 追踪边与双向断链检查，支持 CSV 导出</sub> | <img src="docs/资源/readme/logs.png" alt="Logs 屏：事件序列、级别过滤与断线重连补齐" width="100%"/><br/><sub>append-only 事件流、级别过滤、断线重连按 `last_seq` 补齐</sub> |

<p align="center">
  <img src="docs/资源/readme/command-palette.png" alt="⌘K 命令面板：快速切换屏幕与刷新当前 Run" width="72%"/>
</p>

<p align="center"><sub>⌘K 命令面板：全局快捷切换屏幕与刷新投影</sub></p>

> 截图来自本地演示运行（US-1 路径 `ui-fixture` 与 M2 证据运行 `m2-evidence-001`），用于展示交互与数据可视化；`ui-fixture` 阶段不是 LLM/EDA 签核证据。界面为深色默认主题，代码与样式见 `web/frontend/`。

## 快速开始

**环境要求**：Python 3.11+（CI 使用 3.13）· Node.js 18+（CI 使用 20）· 真实 EDA/全芯片流程需要 Docker 与锁定 PDK（`python -m ci.fetch_pdk --pdk-root pdk`）。纯测试、文档校验与 UI fixture 演示不需要 Docker。

```bash
# 1. 安装（推荐在项目根目录使用 .venv）
python3.11 -m venv .venv
.venv/bin/python -m pip install --constraint requirements.lock.txt -e '.[test]'

# 2. 构建前端
npm --prefix web/frontend ci
npm --prefix web/frontend run build

# 3. 启动本地后端（同时挂载已构建的 web/frontend/dist 到 /）
OSW_EVENTS_DB=runs/events.sqlite3 OSW_EVIDENCE_DIR=evidence/exports \
  .venv/bin/python -m uvicorn web.backend.app:app --reload --port 8000
# 打开 http://127.0.0.1:8000

# 或 Docker 一键部署（自动 build，无需手动构建步骤）
docker compose -f deploy/docker-compose.yml up -d osw
```

**跑一遍最小验证**（以下命令假定已激活 `.venv`）：

```bash
python -m pip install pytest
python -m pytest tests/ -q
python tests/smoke_bootstrap.py
python -m pytest tests/test_stage_review_gate.py -q
```

```text
# 预期结果（2026-12-27 实测）
262 passed, 1 warning
[smoke] PASS 启动包骨架完整，证据非空
88 passed
```

> `docker compose -f deploy/docker-compose.yml up -d osw` 已实测 `/health` 返回 200（见 `evidence/m3/compose-smoke.json`）。真实 EDA 流程命令见下方「工作流与常用命令」。

## 工作流与常用命令

### 1) 恢复状态与阶段收尾（人机协作入口）

| 目的 | 命令 |
|---|---|
| 恢复状态并开工 | `/start` |
| 阶段收尾 | `/end` |

`/start` 读取 `docs/状态.md` → `CODEBUDDY.md` → 当前任务卡（只读卡 §0 点名章节），复述后开工；`/end` 是唯一收尾入口：复跑验证 → 打/校验 tag → 刷新文档 → 归档任务卡 → 输出八段验收报告。当前任务卡为阶段 13 `docs/任务卡/任务卡-阶段13-全芯片签核收口.md`（D28 授权重开 L-7）；维护卡 `docs/任务卡/任务卡-阶段12-维护.md` 保留挂起，仅处理已复现缺陷、文档事实不一致、安全/凭据风险。

### 2) 真实环境自证与复现（M0/M3/M4）

```bash
# 拉取并校验 Sky130A PDK
.venv/bin/python -m ci.fetch_pdk --pdk-root pdk

# 同条件真实双跑 + 证据（R2 可复现）
OSW_THREADS=4 .venv/bin/python -m ci.run_daily_r2 --base daily --pdk-root pdk --threads 4

# 环境漂移检查 & 复算判定（已实现 M0）
OSW_THREADS=4 .venv/bin/osw doctor runs/m0/m0-pass-r1/run_manifest.json --pdk-root pdk --threads 4
OSW_THREADS=4 .venv/bin/osw reproduce m0-pass-r1 --pdk-root pdk --threads 4

# 真实 11 等价变体噪声标定（T 标定）
.venv/bin/python -m ci.run_noise_calibration --workers 2 --threads 2
.venv/bin/python -m ci.run_noise_calibration --pdk ihp_sg13g2 --workers 2 --threads 2
```

### 3) RTL 覆盖率与证据生成

```bash
# RTL 覆盖率（锁定容器 Verilator line/expr/branch/toggle + 注入式 FSM 监控）
.venv/bin/python -m ci.run_rtl_coverage --output evidence/stage7/rtl-coverage/uart_apb.json

# 业务 Python line/branch 覆盖率（仅工程观测，不作 V1 依据）
.venv/bin/python -m ci.run_coverage --output evidence/stage6/coverage.json

# M1/M2/M3/M4 证据生成
.venv/bin/python -m ci.run_m1_evidence
.venv/bin/python -m ci.run_m2_evidence
.venv/bin/python -m ci.run_m3_evidence
.venv/bin/python -m ci.run_m4_evidence
```

### 4) 真实 API 全流程与全芯片签核

```bash
# 真实 API 全流程：真实 S0/S1 + 仿真 + RTL 覆盖率 + LibreLane + GDS/证据
# 密钥纪律：.env 由负责人填写（gitignore、600），Agent 不打印/不回显；代码不读 .env
set -a; source .env; set +a; .venv/bin/python -m ci.run_full_flow

# Sky130A pad ring full-chip / IHP SG13G2 full-chip / 第二连通性 LVS
.venv/bin/python -m ci.run_sky130_fullchip
.venv/bin/python -m ci.run_ihp_fullchip
.venv/bin/python -m ci.run_alt_lvs

# V1~V8 逐项 honest 判定
.venv/bin/python -m ci.v_checks --evidence-dir evidence/stage8 \
  --ui-audit evidence/m3/ui-audit.json --traceability evidence/m3/traceability.json \
  --output evidence/stage8/v-checks.json

# 阶段 10 L-7 受控预算复测（有边界/止损）
.venv/bin/python -m ci.run_fullchip_premise --timeout 60
```

### 5) UI 证据、E2E 与验收

```bash
.venv/bin/python -m ci.run_e2e --output evidence/stage9/e2e-report.json
.venv/bin/python -m ci.ui_audit --e2e-report evidence/stage9/e2e-report.json --output evidence/stage9/ui-audit.json
```

### 6) 命令速查（单测 / 门禁 / 文档校验）

| 目的 | 命令 |
|---|---|
| 安装测试依赖 | `python -m pip install pytest` |
| 跑全部测试（基线 262 passed） | `python -m pytest tests/ -q` |
| 跑单个测试文件 | `python -m pytest tests/test_doc_headers.py -q` |
| 跑单个测试用例 | `python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q` |
| 冒烟 / 启动包文档校验 | `python tests/smoke_bootstrap.py` |
| 跑审查门禁 | `python -m pytest tests/test_stage_review_gate.py -q` |
| 安装锁定依赖（含测试） | `python -m pip install --constraint requirements.lock.txt -e '.[test]'` |
| 许可证 / 版本锁检查 | `python -m ci.license_check --json` |
| CLI 模块入口 | `python -m osw.cli doctor ...` / `python -m osw.cli reproduce ...`（安装后可用 `osw`） |
| 前端开发 / 预览 | `npm --prefix web/frontend run dev` / `npm --prefix web/frontend run preview` |
| 前端生产构建（含 `tsc --noEmit`） | `npm --prefix web/frontend run build` |

> 前端没有独立 lint 脚本；`run build` 先执行 `tsc --noEmit` 类型检查再 Vite 构建。常用命令在 `CODEBUDDY.md` / `README.md` / `CONTRIBUTING.md` 三处必须逐字一致（`tests/test_stage_review_gate.py` 校验）。

<details>
<summary><b>更多命令：证据、SBOM、离线包、双 PDK 与部署</b></summary>

```bash
.venv/bin/python -m ci.sbom
.venv/bin/python -m ci.offline_bundle verify <bundle_dir>
.venv/bin/python -m ci.offline_bundle pack <bundle_dir> --output <zip>
.venv/bin/python -m ci.compose_smoke
.venv/bin/python -m ci.run_spm_3pdk --threads 2
.venv/bin/python -m ci.run_spm_noise_calibration --workers 2 --threads 2
.venv/bin/python -m ci.evaluate_local_llm --provider ollama --output evidence/m1/local-llm-eval-ollama.json
.venv/bin/python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json
```

- 离线证据包：`evidence.json` + 自包含 `index.html`，断网可打开、SHA-256 可校验；失败 Run 可导出但禁止发布。
- `.env` 仅用于显式注入环境（`OSW_LLM_API_KEY` / `OSW_LLM_BASE_URL` / 可选 `OSW_LLM_MODEL`）；密钥不进仓库 / 日志 / 报告。
- `npm --prefix web/frontend ci` 使用锁文件；Node 20 环境见 `.github/workflows/pr-smoke.yml`。

</details>

## 实测结果与诚实边界

| 维度 | 实测结果 | 边界 / 证据 |
|---|---|---|
| 锚点 demo `uart_apb` × SKY130A | DRC=0、Netgen LVS MATCH、STA 收敛、R2 双跑一致 | 核心流程（无 pad ring/full-chip 签核）；见 `docs/记录/验收报告/阶段-1-v0.1.0-m0-2026-12-20.md` |
| RTL 覆盖率（阶段 7/8 证据） | line 92.59% / branch 90.0% / condition 92.86% / combined 91.36%（≥90% pass）；toggle 33.19%、FSM state 100% / transition 80% | `evidence/stage7/rtl-coverage/uart_apb.json`；toggle/FSM 缺口如实保留 |
| 噪声阈值 T（≥11 等价变体） | Sky130A×uart_apb、Sky130A×spm、IHP×uart_apb 实测 T=[0,0] | IHP×spm 未标定（V9 IHP pairing `unevaluated`）；`evidence/m3/noise-profile.json`、`evidence/stage6/noise-profile-ihp_sg13g2.json` |
| V1~V8 验收 | **8/8 pass**（阶段 8/9 证据） | V3/V4/V5/V7 沿用 M3/阶段 6 真实证据并在 v-checks 记录来源；`evidence/stage8/v-checks.json`、`evidence/stage9/v-checks.json` |
| V9 spm × 3 PDK | SKY130A/IHP SG13G2 真实 pass；GF180MCU 未获得 + 原因 | `evidence/m4/spm-3pdk.json` |
| V10 社区目标 | 外部贡献者与 3 名外部试用者 0/3 未获得 + 原因（D21 补强非阻断） | `evidence/m4/v10-community.json`、`evidence/stage7/external-trials.json` |
| UI / US-1 | Playwright 19 passed（E2E-1~10 + US-1 质量 + US-2~8）；ui-audit 16/16；首屏可交互 102ms、失败决策延迟 109ms（测试环境实测） | `evidence/stage9/e2e-report.json`、`evidence/stage9/ui-audit.json`、`evidence/stage9/ui-browser-metrics.json`；`axe-core` 未获得 |
| 全流程真实跑通 | 真实 API（`deepseek-flash`）S0/S1 + 仿真 + RTL 覆盖率 + LibreLane Classic → GDS/证据 | `evidence/stage8/fullflow/evidence.json`；外部 API 非本地零外联（D20/D21） |
| full-chip 签核 | **未通过/未收口**（详见下方） | `docs/记录/阶段记录/阶段-10-L-7签核复测记录.md`、`evidence/stage10/` |

### 已知问题与边界（发布声明必须保留）

- **full-chip 签核未通过**：KLayout DRC 1367 违例（全部位于 pad 环带，核心区 0 条；1279 条 wide/huge-metal 间距规则）、Netgen LVS 顶层 pin matching 失败（layout 81 pin vs source 83 port，缺 VDD/VSS，65 pin mismatch）、Magic DRC/Density/Filler/Antenna 与 KLayout LVS deck 仍超止损、Magic-vs-KLayout XOR=89（非 0）、阶段 8 保留 max slew 29 / max cap 16 违例、seal ring 仅 100×100µm 小样未并入 full-chip GDS。
- **其他遗留 / 未获得**（详见 [`docs/状态.md`](docs/状态.md) §8 台账，均保留不删除）：本地零外联 LLM 缺口（使用负责人 API 完成真实评测；本地无 7B+ 离线模型）、GF180MCU PDK 未获得、IHP×spm NoiseProfile 未标定、V10 外部贡献/试用 0/3、`axe-core` 未获得（以浏览器 WCAG 自动检查替代并标注）、kepler-formal 未安装（S2'/S5b 显式 `SKIPPED/not_enabled`）。L-1（远端 pr-smoke 实跑，run `52320875274` success）与 L-6（补全 `demo/uart_apb/spec.md` 并重跑全流程 pass）已于 2026-12-28 维护批次解决。
- **已裁决不做（v1.0 之前）**：先进工艺（130/180nm 为主）、商业 sign-off 等价 / 商业 LEC / 商业工具接入、模拟与混合信号、DFT 主链路（仅实验性扩展点）、LLM 功能正确性担保、GDS 字节级可复现承诺、多用户与权限系统、移动端适配、分布式调度、跨版本字节级一致承诺。
- **数据流向**：真实 API 评测使用负责人提供的 OpenAI-compatible 端点（当前 `deepseek-flash`），设计数据会离开本机，费用由负责人承担并逐次确认；本地默认零付费支出。
- 四种“免费”分别声明：工具链零费用零 NDA；PDK 免费获取（IHP-Open-PDK Apache-2.0 含署名义务）；本地 LLM 零费用零外联（当前为缺口）；**流片通道不是免费**（Tiny Tapeout €70/tile；IHP Open-Silicon MPW 为低价通道），需用户自行核对面积下限、批次截止与商业条款，不写“保证可流片”。

## 项目结构

| 路径 | 作用 |
|---|---|
| `orchestrator/` | 事件溯源状态机（16 条命令 / 13 态）、静态 DAG、三契约、审批与恢复、噪声与 Criterion Evaluator、诊断引擎、形式层投影 |
| `agents/` | 外置提示词 YAML、JSON Schema、四层上下文预算、工具边界、provider 抽象（Ollama / OpenAI-compatible / fixture）、调用审计 |
| `adapters/` | Adapter 生命周期与 `adapter.yaml` 加载、exit-criteria 三值表达式、LibreLane 3.0.17 容器 adapter、无 shell Docker 沙箱、PDKAdapter |
| `osw/` | CLI（`osw doctor` / `osw reproduce`）、环境漂移、R1~R4 复现判定、降级策略 |
| `ci/` | 证据生成、噪声标定、RTL/业务覆盖率、V1~V8 判定、SBOM/离线包/compose 冒烟、E2E/UI 审计、全流程/全芯片/双 PDK 脚本 |
| `web/backend/` | FastAPI 应用与只读投影（Flow / Logs / Artifacts / Review / Agent / Compare / Diagnostics / Layout / Traceability / Evidence）+ WS/SSE |
| `web/frontend/` | React 18 + strict TypeScript + Vite：9 核心屏 + 3 抽屉 + ⌘K；Playwright E2E |
| `pdk_configs/` / `demo/` | SKY130A / IHP SG13G2 配置与 deck inventory；锚点 `uart_apb` 与第二 demo `spm`、芯片配置 |
| `deploy/` | docker-compose / Dockerfile、seccomp、copyleft 源码获取台账、离线证据包 |
| `docs/` | 文档导航（`docs/README.md`）、需求转录、决策台账、设计方案、执行手册、状态、验收报告、提案、贡献模板、社区材料、`docs/资源/readme/` 截图 |
| `tests/` | 契约 / 状态机 / Adapter / 沙箱 / 投影 / 噪声 / 覆盖率 / 文档头 / 审查门禁等 262 个测试 |

## 文档

| 想回答的问题 | 入口 |
|---|---|
| 现在到哪、下一步、遗留项 | [`docs/状态.md`](docs/状态.md) |
| 我要什么、哪些已拍板 | [`docs/参考/原始需求.md`](docs/参考/原始需求.md) |
| 为什么这么定、代价、何时推翻 | [`docs/决策台账.md`](docs/决策台账.md)（D1~D27） |
| 系统长什么样、为什么 | [`docs/设计方案.md`](docs/设计方案.md) |
| 怎么干活、红线、DoD、验收模板 | [`docs/执行手册.md`](docs/执行手册.md) |
| 结项总结与维护模式 | [`docs/记录/结项总结报告.md`](docs/记录/结项总结报告.md) · [`docs/记录/功能总览.md`](docs/记录/功能总览.md) |
| 阶段验收报告与索引 | [`docs/记录/验收报告/README.md`](docs/记录/验收报告/README.md) · [`阶段 11 报告`](docs/记录/验收报告/阶段-11-v1.0.0-2026-12-25.md) |
| full-chip 复测与边界 | [`docs/记录/阶段记录/阶段-10-L-7签核复测记录.md`](docs/记录/阶段记录/阶段-10-L-7签核复测记录.md) |
| 可迁移原则 / 按时间事实 | [`docs/记录/经验固化.md`](docs/记录/经验固化.md) · [`docs/记录/开发日志.md`](docs/记录/开发日志.md) |
| 每个 tag 交付了什么 | [`CHANGELOG.md`](CHANGELOG.md) |
| 版本 ↔ tag | [`docs/文档维护日志.md`](docs/文档维护日志.md) |
| 许可证 / 合规台账 | [`docs/许可证台账.md`](docs/许可证台账.md) · [`deploy/copyleft_sources.yaml`](deploy/copyleft_sources.yaml) |
| 在仓库里干活守什么 | [`CODEBUDDY.md`](CODEBUDDY.md) |
| 参与贡献 / RFC | [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`docs/提案/`](docs/提案/README.md) |

<details>
<summary><b>常见问题（FAQ）</b></summary>

**没有 Docker 能跑什么？**
文档校验、纯 Python 测试、前端构建与 UI fixture 演示可运行；真实 EDA / LibreLane / 全芯片流程需要 Docker 与锁定 PDK（`python -m ci.fetch_pdk --pdk-root pdk`）。

**为什么 README 截图里显示 `ui-fixture` / `非 EDA/LLM 签核`？**
阶段 9 起的 UI Run 创建/执行/审批调用使用显式标注的 `ui-fixture` 阶段执行器，用来在无 EDA/API 环境下验证完整交互与证据链；真实 EDA 与真实 API 证据来自 `ci.run_full_flow`、`ci.run_sky130_fullchip` 等脚本与 `evidence/stage8/`，不混用口径。

**为什么 full-chip 未通过还能发布 v1.0.0？**
按 D22 发布门槛为「UI 优化达标 + 全芯片签核有真实结果或负责人书面接受边界」。阶段 10 D24 受控复测产出真实边界与根因分类后，负责人 D25 书面接受当前 L-7 边界（不宣称签核通过），D26 确认追加 `v1.0.0` tag；事实与再评估信号保留在 [`docs/状态.md`](docs/状态.md) §8（L-7）。

**本地 LLM 零外联怎么办？**
本机 8GB 显存无法部署非量化 7B 模型，当前使用负责人提供的 OpenAI-compatible API（`deepseek-flash`）完成真实评测并如实标注数据去向；本地零外联作为已登记缺口，有 7B+ 离线模型时按 D20/D21 恢复评测。

**证据在哪里、怎么复算？**
`evidence/` 按阶段存放结构化 JSON 与报告；`osw reproduce` 可按 `RunManifest` 复算 M0 运行；每个结论卡可沿 `evidence.json` 下钻到事件 `run_seq` / 文件 / digest。

**如何只跑一个测试用例？**
见上方「命令速查」：`python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q`。

</details>

## 贡献

欢迎通过 GitHub Issues / Pull Request 参与（`origin`：`https://github.com/tochikoma777/opensilicon-workstation.git`）：

- **问题反馈**：附环境信息（OS / Python / Node / Docker / PDK / provider）、复现命令、期望与实际结果；涉及运行数据请附 run_id 或错误摘要，勿粘贴密钥 / `.env` 值。
- **提交 PR**：先读 [`CONTRIBUTING.md`](CONTRIBUTING.md)、[`CODEBUDDY.md`](CODEBUDDY.md) 与 [`docs/执行手册.md`](docs/执行手册.md) §4 红线；按路径显式 `git add`，一个 commit 一类改动；改文档须保留文档头八要素并同步维护日志。
- **适合上手**：文档勘误、测试补充、新 adapter / PDK / demo（模板见 `docs/贡献模板/`）、Agent 提示词改进（附 A/B 对比更佳）、UI 可读性与无障碍改进、噪声案例与错误模式库。
- **架构 / 状态机 / Adapter 规范 / Agent 接口 / 噪声方法变更**：先走 [`docs/提案/`](docs/提案/README.md) 模板（动机、证据等级、兼容影响、验收脚本改动）。
- **红线**：不编造命令 / 版本 / 数字 / 指标；不伪造 DRC=0 / LVS MATCH / 签核结论；不删除失败记录 / 遗留项 / 测例；不降低阈值；不移动 / 重打已发布 tag；密钥不进仓库 / 日志 / 报告；不执行 `git clean -fd`。

---

[Apache-2.0](LICENSE) · 项目本体 Apache-2.0；容器内 4 个 copyleft 承重件（OpenSTA、KLayout、iverilog、Verilator）以独立进程 / 容器调用构成聚合，`deploy/` 提供源码获取方式；PDK 不重分发（工程实践口径，非法律意见）。

感谢 LibreLane、OpenROAD、OpenSTA、Yosys、KLayout、Magic、Netgen、Verilator、iverilog、SkyWater SKY130 PDK、IHP-Open-PDK，以及 FastAPI、React、Vite、TypeScript、Playwright、pytest 等开源项目；各组件遵循其各自许可证（详见 [`docs/许可证台账.md`](docs/许可证台账.md)）。

<p align="center"><sub>OpenSilicon Workstation · 证据优先 · 可复现 · 可审计</sub></p>
