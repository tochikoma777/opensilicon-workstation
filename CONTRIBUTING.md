# 贡献指南

> **文件名**：CONTRIBUTING.md（固定，不带版本号）
> **当前版本**：v0.19 · **对应 tag**：`v1.0.0` · **生成日期**：2026-12-26
> **维护方**：Agent · **上游文档**：`docs/执行手册.md`
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：人怎么参与、提交规范是什么
> Agent 规约见 `CODEBUDDY.md`；本文只写人参与的路径。

## 环境

| 项 | 口径 |
|---|---|
| 运行链路 | 100% 免费/开源工具与库；项目本体 Apache-2.0 |
| 资源基线 | 见《决策台账》D11 与《设计方案》§9（设计预算，非实测；M0 实测后公示）；普通笔记本可跑 |
| 本地依赖（M0） | Python 3.13 + `requirements.lock.txt`；Node 18+ 构建前端；Docker；Sky130A PDK（`python -m ci.fetch_pdk`） |
| 本地依赖（M1/M2） | 同上；`agents/prompts/*.yaml` 与 `agents/schemas/*.json` 随仓库；本地 LLM 可选 Ollama 或 OpenAI-compatible 端点（密钥仅环境变量、不入库）；kepler-formal 仅评估报告、未进入主链路；M2 证据用 fixture NoiseProfile 明确非真实 T 标定 |
| 版本锁 | LibreLane `v0.1.0-m0` 镜像 `sha256:167734...`、PDK volare `8afc834...`；详见 `docs/许可证台账.md` |
| LLM | 本地开源权重 + vLLM/Ollama 为零费用零外联路径；商业 API 由贡献者自行承担并需明确数据去向 |

## 运行与测试

```bash
# 在项目根目录执行（启动包骨架内真实可跑）
python -m pip install pytest                                              # 安装测试依赖
python -m pytest tests/ -q                                               # 全部测试
python -m pytest tests/test_doc_headers.py -q                            # 单个测试文件
python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q  # 单个测试用例
python tests/smoke_bootstrap.py                                          # 冒烟 / 启动包文档校验
python -m pytest tests/test_stage_review_gate.py -q                      # 定稿审查门禁
python -m ci.license_check --json                                        # 许可/版本锁检查
python -m ci.fetch_pdk --pdk-root pdk                                    # 拉取锁定 Sky130A
python -m ci.run_daily_r2 --base m0-local --pdk-root pdk --threads 4     # 真实双跑与证据
python -m osw.cli doctor runs/m0/m0-pass-r1/run_manifest.json --pdk-root pdk --threads 4
python -m osw.cli reproduce m0-pass-r1 --pdk-root pdk --threads 4
python -m ci.run_m1_evidence                                              # M1 fixture 接口测试运行证据（非 LLM）
python -m ci.evaluate_local_llm --provider ollama --output evidence/m1/local-llm-eval-ollama.json
python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json
python -m ci.run_m2_evidence                                              # M2 真实运行证据（fixture 噪声阈值，非真实 T）
python -m ci.evaluate_local_llm --provider openai_compatible --base-url http://127.0.0.1:8000/v1 --output evidence/m2/local-llm-eval-openai-compatible.json
python -m ci.run_m3_evidence                                              # M3 证据（SBOM/离线包/Evidence/UI audit/V1~V8）
python -m ci.sbom                                                        # SBOM 与合规矩阵
python -m ci.run_e2e                                                     # Playwright E2E-1~10 + E2E-US1
python -m ci.run_fullchip_premise --timeout 60                           # 阶段 9 full-chip 前提验证（有边界/止损）
python -m ci.run_noise_calibration --workers 2 --threads 2               # B-1 11 变体真实标定
python -m ci.run_noise_calibration --pdk ihp_sg13g2 --workers 2 --threads 2  # 阶段 6 IHP uart_apb 11 变体标定
python -m ci.run_coverage --output evidence/stage6/coverage.json         # 业务 line/branch 覆盖率（仅工程观测）
python -m ci.run_rtl_coverage --output evidence/stage7/rtl-coverage/uart_apb.json  # RTL 覆盖率（Verilator）+ FSM 监控
python -m ci.run_sky130_fullchip                                         # Sky130A pad ring full-chip（Chip flow）
python -m ci.run_alt_lvs                                                 # 第二连通性 LVS（KLayout NetlistComparer）
set -a; source .env; set +a; python -m ci.run_full_flow                  # 阶段 8 真实 API 全流程
python -m ci.run_spm_3pdk --threads 2                                    # M4 V9 spm×3PDK 自验
python -m ci.run_spm_noise_calibration --workers 2 --threads 2           # M4 第二 demo T 标定
python -m ci.run_m4_evidence                                             # M4 社区化证据汇总
```

真实实验（真实运行证据）：阶段 1 M0 已完成（tag `v0.1.0-m0`），证据见 `evidence/` 与 `docs/记录/验收报告/阶段-1-v0.1.0-m0-2026-12-20.md`；阶段 2 M1 已完成（tag `v0.2.0-m1`），证据见 `evidence/m1/` 与 `docs/记录/验收报告/阶段-2-v0.2.0-m1-2026-12-20.md`；阶段 3 M2 已完成（tag `v0.3.0-m2`），证据见 `evidence/m2/` 与 `docs/记录/验收报告/阶段-3-v0.3.0-m2-2026-12-21.md`；阶段 4 M3 已完成（tag `v0.4.0-m3`，待负责人验收；V1~V8 5/8），证据见 `evidence/m3/` 与 `docs/记录/验收报告/阶段-4-v0.4.0-m3-2026-12-22.md`；阶段 5 M4 已完成（tag `v0.5.0-m4`，待负责人验收；V9 两 PDK pass/GF180 未获得，V10 外部贡献者未获得 + 原因），证据见 `evidence/m4/` 与 `docs/记录/验收报告/阶段-5-v0.5.0-m4-2026-12-22.md`；阶段 8 已完成并由负责人 `/end` 收尾（无阶段 tag，代码提交 `627429f932ec6be49d1b8b3e974e449117b8b078`；V1~V8 8/8 pass、pad ring/第二 LVS/真实 API 全流程证据见 `evidence/stage8/`）；阶段 9 已完成并由负责人 `/end` 收尾（无阶段 tag，代码提交 `ba590a7fbcc29c88b6d60996097021cbde298c6c`；UI/US-1 真实路径与 V5 通过、证据见 `evidence/stage9/`，full-chip 前提验证边界落盘、L-7 按 D23 保持阻塞，`v1.0.0` 未打）；阶段 10 已完成并由负责人 `/end` 收尾（无阶段 tag；D24 复测、D25 书面接受 L-7 边界，D22 发布门槛满足；报告 `docs/记录/验收报告/阶段-10-无tag-2026-12-25.md`）；`v1.0.0` 正式发布 tag 已于 2026-12-25 追加（D26，指向代码提交 `ba590a7...`）；full-chip 签核未通过事实保留、不宣称签核通过；阶段 11 已由负责人 `/end` 收尾（无阶段 tag；D27 结项收尾已完成；进入维护模式，维护卡挂起）。

## 门禁

- 测试全绿 + 真实运行证据非空（不是单测冒充）；失败 / 中断记录保留，不伪造产物引用。
- 估算与实测分列；推演标「推演」；未获得写「未获得 + 原因」；E3 断言不进验收硬指标与 SBOM 确定字段。
- 任何「改善/退化」声明附相对实测噪声阈值 T 的位置；T 未标定禁展示「优于/劣于」。
- `license-check` 白名单 + 每次 release 发布 SBOM；M 级依赖须满足「许可证白名单 + `docker compose up` 后无需手动构建 + CI 独立 smoke test」三条。
- 沙箱与工具边界为安全基线，全部基线纳入 V6 自动化测试；密钥不进仓库 / 日志 / 报告。
- M1 Agent 输出须通过 JSON Schema 校验、工具白名单/路径/命令/env 边界与四层上下文预算；LLM 不可用时降级人工模式，不假装通过；fixture provider 与 fixture NoiseProfile 必须显式标注边界，不把 fixture 数据当真实 LLM 或真实 T 标定。M2 OpenAI-compatible provider 密钥仅经环境变量读取，不写入仓库/日志/报告；阶段 7 起 `.env`（gitignore、600）由负责人填写并通过命令显式 source 注入（代码不读文件），Agent 不打印/不回显密钥值。
- 发布达标：V1~V8 全绿且按 D22 完成「UI 优化达验收标准 + 全芯片签核有真实结果或负责人书面接受边界」后，由负责人决定打 `v1.0.0`（D25 已书面接受当前 L-7 边界；D26 已追加 `v1.0.0` 正式发布 tag，指向代码提交 `ba590a7...`；full-chip 签核未通过事实保留；D27 已授权并完成阶段 11 结项收尾（进入维护模式，不改变发布边界））；外部试用（≥3 人 US-1）按 D21 为补强非阻断项，保留真实记录；本地零外联 LLM 为已登记缺口。

## 提交规范

- 一个 commit 一类改动（骨架 / 功能 / 测试 / 文档分开）；按路径显式 `git add`，不用 `git add -A`。
- 禁止 `git clean -fd`；已完成任务卡 `git mv` 到 `tmp/` 不删除；`tmp/` 内删除仍需负责人确认。
- tag 只由代码里程碑触发，命名按 `docs/决策台账.md` D16 或负责人裁决；由负责人触发 `/end` 打 annotated tag；纯文档刷新不打 tag；已发布 tag 不移动、不重打；tag 指向代码提交，不指向收尾文档提交。
- 代码、配置、CLI 输出、字段名用英文；说明文档用中文；中文 README 为权威，翻译版不产生新结论。
- 文档文件名固定不带版本号，版本写文档头；版本变了必须同步正文；重命名后全局 grep 旧名应为 0。
- 架构 / 状态机 / Adapter 规范 / Agent 接口 / 噪声方法变更走 `docs/提案/`，模板含动机、证据等级、兼容影响、验收脚本改动。

## 贡献一个方法 / 功能

| 贡献类型 | 契约 / 入口 | 门槛 |
|---|---|---|
| 新 EDA 工具 | `adapters/<tool>/adapter.yaml` + parser + progress_anchors 锚点测试 | 中 |
| 新 PDK | `pdk_configs/` + PDKAdapter + `signoff_deck_inventory()` | 高 |
| Agent 提示词 | `agents/prompts/*.yaml`，附 A/B 对比数据更佳 | 低 |
| 新 demo | `demo/<name>/`（需求 + 参考 RTL + cocotb 用例） | 低 |
| UI 翻译 / 噪声案例与错误模式库 | 文档与知识库 | 低 |

统一 Adapter 接口 `prepare(ctx) → run() → collect() → metrics() → evidence()`；每个 adapter 必带 `image_digest`（当前未获得 + 原因：未探测）、`metric_schema`、`sandbox`、`exit_criteria`；比较类 criterion 先查 `NoiseProfile`，无 Profile 时降级 `unevaluated`，不允许静默按固定容差判定。冒烟：每个 M 级依赖在 CI 有独立 smoke test（§5.3 准入第 3 条）。

## 文档分工

| 想回答的问题 | 去哪 |
|---|---|
| 我要什么、哪些已拍板 | `docs/参考/原始需求.md` |
| 为什么这么定、代价、何时推翻 | `docs/决策台账.md` |
| 系统长什么样、为什么 | `docs/设计方案.md` |
| 怎么干活、红线、DoD、验收模板 | `docs/执行手册.md` |
| 文档版本 ↔ 代码 tag | `docs/文档维护日志.md` |
| 现在到哪、下一步 | `docs/状态.md` |
| 这一阶段交付了什么 | `docs/记录/验收报告/README.md` |
| 数字真值 / 按时间事实 / 成本 / 原则 / 全景 | `docs/记录/` 对应文档（数据源手册 / 开发日志 / 成本预算 / 经验固化 / 功能总览） |
| 结项总结与维护模式 | `docs/记录/结项总结报告.md` |
