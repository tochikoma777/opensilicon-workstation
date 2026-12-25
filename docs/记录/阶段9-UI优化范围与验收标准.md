# 阶段 9 UI 优化范围与验收标准

> **文件名**：阶段9-UI优化范围与验收标准.md（固定，不带版本号）
> **当前版本**：v0.1 · **对应 tag**：`v0.5.0-m4` · **生成日期**：2026-12-24
> **维护方**：Agent · **上游文档**：`原始需求-版本2.md` §6.8/§6.9/§6.11 · `docs/状态.md` §8 L-4 · `docs/决策台账.md` D20/D22/D23
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：阶段 9 UI 优化做什么、怎么判定通过、证据放哪里

> 负责人 D23 已选择「L-7 full-chip 签核保持阻塞，继续 UI 端到端」。本范围只覆盖 UI 专项（L-4/US-1），不把全芯片签核写成通过，也不在 UI E2E 中冒充真实 EDA/LLM 签核。

## 1. 专项范围

### 1.1 后端 Run 创建 / 启动 / 审批 / 执行触发 API

| 能力 | 端点 | 验收标准 |
|---|---|---|
| 创建 Run | `POST /api/v1/runs` | 接受 `requirement`/`spec`/`rtl` 文本与 `skip_s0`/`skip_s1`/原因；用 `build_input_mapping` 生成 S0/S1 模式与 `skipped_nodes`；创建 `RunRequested` 事件并返回 `run_id`、`input_mapping`、`binding`、`manifest_digest`；输入写入独立工作区并记录 sha256；重复 `run_id` 返回 `RUN_ALREADY_EXISTS`；无输入且未显式跳过返回 `NO_INPUT` |
| 启动 Run | `POST /api/v1/runs/{run_id}/start` | 只在已创建未启动时产生 `RunStarted`；重复启动返回 `RUN_ALREADY_STARTED` |
| 打开闸门 | `POST /api/v1/runs/{run_id}/gates/{gate_id}/open` | 仅当依赖满足且闸门为 `PENDING/STALE` 时产生 `GateOpened`（进入 `WAITING_REVIEW`）；不满足返回 `DEPENDENCIES_NOT_READY` / `INVALID_NODE_STATE` |
| 提交审查/批准 | `POST /api/v1/runs/{run_id}/reviews`（已有） | 批准/请求变更绑定 `revision_digest/dag_revision/policy_revision`；绑定不一致返回 `APPROVAL_BINDING_MISMATCH`；审批只经 orchestrator，不绕过状态机 |
| 执行触发 | `POST /api/v1/runs/{run_id}/stages/{node_id}/execute` | 对 `PENDING/STALE` 阶段按 orchestrator 顺序执行 `schedule_node → start_node → record_intent → record_result`；依赖/闸门未满足则拒绝；结果为显式标注的 `ui-fixture` 演示执行器（非 LLM/非 EDA），记录 `fixture_not_llm=true` 与边界；支持注入 `SUCCEEDED/FAILED/INCONCLUSIVE` 供诊断屏验证；不伪造 EDA/签核结果 |
| Run 列表/读取 | `GET /api/v1/runs`、`GET /api/v1/runs/{run_id}/flow`（已有） | 列表返回事件库内 `run_id`；flow 投影含 started/状态/绑定；未知 Run 返回 404 |

### 1.2 前端 UI 交互

| 能力 | 位置 | 验收标准 |
|---|---|---|
| 新建 Run 向导 | 头部「新建 Run」对话框 | 表单含需求/规格/RTL 文本、跳过 S0/S1 及原因、实时输入映射路径预览；提交后调用创建与启动 API，自动切换到新 Run 并进入 Flow；全部用 UI 操作，不靠命令行兜底 |
| 阶段执行与闸门 | Flow 汇总「执行下一阶段」/ Stage drawer「执行此阶段」；Review「打开闸门」 | 只能触发合法阶段/闸门；状态、日志、Review/Approval 绑定刷新可见；错误以可读文案显示，不静默失败 |
| 审查闭环 | Review 屏 | 能打开闸门、批准/批准记录疑虑/请求变更；结构化批注 `@agent` 与回应配对可见；绑定变化后失效可见 |
| 真实 US-1 路径 | Playwright `e2e-us1.spec.ts` | 从 UI 新建 Run → 路径预览 generate → 执行 S0 → 打开/批准 G1 → 执行 S1 → G2 请求变更 + `@agent` 批注 → 记录回应并再批准 → 逐阶段执行（含 `SKIPPED` 的 S2'/S5b 独立编码）→ Layout/Compare/Evidence/Traceability 屏可见 → 证据屏导出离线包；全程无命令行兜底，不直接 POST 建 Run |
| 核心屏/抽屉/⌘K | 9 核心屏 + 3 抽屉 + ⌘K | 9 屏渲染与 tab 切换；⌘K/Ctrl+K 打开命令面板、Esc 关闭、`/` 聚焦；通知抽屉、Stage/Evidence 抽屉可用；刷新恢复当前 Tab |
| 键盘全路径 | 全 UI | Tab/Shift+Tab 可达主要操作，Enter/Space 触发按钮与节点，Esc 关闭对话框，无键盘陷阱；交互元素可见焦点 |

### 1.3 质量与性能验收

| 项 | 判据 | 测量方式 / 证据 |
|---|---|---|
| WCAG 2.2 AA 自动化 | 严重/阻断问题 0；表单控件有可访问名称、landmark/heading 有序、焦点可见、无键盘陷阱、对比度达标 | Playwright 浏览器内自动检查 + `ci.ui_audit` 静态对比度；`axe-core` 在当前离线环境无法从 npm 获取（未获得 + 原因：无网络/未新增依赖），以浏览器内 WCAG 自动检查替代并保留该边界，不冒充 axe 结果 |
| 200% 缩放 | 关键屏无横向信息丢失/操作不可达 | Playwright 2x 缩放/DOM 溢出检查（至少 Flow、新建引导、Review） |
| 首屏可交互 | ≤3s（`DOMContentLoaded`→Flow 可见/可点击） | Playwright 计时写入 `evidence/stage9/ui-browser-metrics.json` |
| 失败后决策延迟 | 失败出现→诊断屏显示原因与下一步 ≤3 分钟（浏览器本地实测应远小于） | Playwright 注入失败阶段后计时至诊断摘要/建议操作可见 |
| 首屏 JS 预算 | ≤300 KB gzip | `ci.ui_audit` 构建产物检查 |
| 投影 API P95 | <1000 ms | `ci.ui_audit` TestClient 采样 |
| 全套回归 | `python -m pytest tests/ -q`、`python -m pytest tests/test_stage_review_gate.py -q`、`python tests/smoke_bootstrap.py`、`license-check` 全绿 | 实跑日志与证据 |

## 2. 证据与边界

- 预期证据：`evidence/stage9/e2e-report.json`（真实后端 + 构建前端 + Playwright）、`evidence/stage9/ui-audit.json`、`evidence/stage9/ui-browser-metrics.json`（a11y/键盘/首帧/决策延迟实测）；必要时更新 `evidence/stage9/v-checks.json`。
- 执行器边界：UI 自动 E2E 的 `ui-fixture` 阶段结果只用于 UI 状态机/投影/交互验证，明确标注非 LLM、非 EDA、非签核；不进入 `evidence.json` 的真实芯片签核声明，不替代 `evidence/stage8/fullflow/` 真实运行。
- 不在本专项内：真实 EDA 物理流程由浏览器触发执行（保持既有 runner/API 边界说明）、US-2~US-8 的全量 Playwright 路径（本轮以 US-1 真实路径 + 现有 E2E-1~10/组件/投影测试覆盖，不夸大为全部 US 已重演）、全芯片签核（L-7，D23 保持阻塞）。
- 变化即回归：UI/API 改动保持三契约、13 态、审批绑定、噪声纪律、安全边界不变；不删除既有测例、不放宽阈值。
