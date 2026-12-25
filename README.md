# OpenSilicon Workstation（OSW）

> **文件名**：README.md（固定，不带版本号）
> **当前版本**：v0.16 · **对应 tag**：`v0.5.0-m4` · **生成日期**：2026-12-25
> **维护方**：Agent · **上游文档**：`docs/设计方案.md` · `docs/执行手册.md`
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：人怎么安装、怎么跑、怎么贡献
> 中文 README 为权威；`README.en.md` 为收尾阶段按需的翻译版，不产生新结论。

基于 100% 免费/开源工具链 + 可插拔开源 LLM 的人机协同数字芯片开发工作站：输入功能需求（自然语言或文档），产出开源 PDK 上 DRC/LVS 干净、时序收敛、带 IO pad ring 的完整 GDSII；全流程状态、日志、审查、迭代、证据与交互均在 Web UI 完成，每条「通过」结论可沿证据链回溯至原始报告。

## 亮点

- **端到端可自证**：S0~S15 全流程 + 5 处人工闸门，每阶段 machine-readable exit criteria，结论沿「声明 → 依据 → 验证 → 边界」下钻到文件/行/坐标 + digest + 复算命令。
- **统计化可复现**：R1~R4 分层、三重判据（几何摘要 + LVS 唯一匹配 + 指标在实测噪声阈值 T 内）；噪声纪律让「改善/退化」不会被统计抖动伪造。
- **UI 是核心亮点**：9 核心屏 + 3 抽屉 + ⌘K，唯一核心 KPI 是决策延迟（从失败信号到知道发生了什么、为什么、下一步点哪里）。
- **全开源零门槛**：工具链零费用零 NDA，PDK 免费获取，本地 LLM 零费用零外联；`docker compose up` 一键部署（设计目标）。
- **诚实边界**：GDS 字节级可复现不承诺；E3 断言不进验收硬指标；「可流片」= 基于开源 PDK 产出 DRC/LVS 干净、时序收敛、带 IO pad ring 的完整版图，非商业 sign-off 等价。

## 五分钟上手

> 项目已完成阶段 1 = M0 地基（tag `v0.1.0-m0`）、阶段 2 = M1 规格与生成（tag `v0.2.0-m1`）、阶段 3 = M2 物理段闭环（tag `v0.3.0-m2`）、阶段 4 = M3 硬化与发布（tag `v0.4.0-m3`，V1~V8 5/8 如实未全绿）、阶段 5 = M4 社区化（tag `v0.5.0-m4`，V9 两 PDK 真实 pass、GF180MCU 未获得 + 原因，V10 外部贡献者 not_obtained + 原因，未打 `v1.0.0`）、阶段 6（无 tag，V7 IHP NoiseProfile pass、V1/V8 未通过）、阶段 7（无 tag，RTL 覆盖率采集已实测、真实 API 评测 `deepseek-flash` 2/2 succeeded，外部试用按 D21 补强非阻断）阶段 8（无 tag，代码提交 `627429f932ec6be49d1b8b3e974e449117b8b078`；Sky130A pad ring GDS + 第二 LVS MATCH + 真实 API 全流程跑通，`V1~V8` 8/8 pass）与阶段 9（无 tag，代码提交 `ba590a7fbcc29c88b6d60996097021cbde298c6c`；UI Run 创建/启动/审批/执行触发 API 与真实 US-1 E2E、V5 通过、`V1~V8` 8/8；full-chip 前提验证边界落盘，L-7 按 D23 保持阻塞）。阶段 10 已完成并由负责人 `/end` 收尾（无阶段 tag；D24 受控预算复测 Magic Streamout 完成 69.9MB、XOR compare=89/self=0；D25 负责人书面接受 L-7 边界，D22 发布门槛满足、给出可发布 `v1.0.0` 建议；full-chip 签核未通过事实保留，`v1.0.0` 未打，tag 由负责人明确决定）；阶段 11 任务卡 `docs/任务卡/任务卡-阶段11-v1.0.0发布与结项收尾.md` 待执行。M3 含 IHP SG13G2 full-chip GDS（pad ring + seal ring）、双 PDK 可比较契约、SBOM/合规矩阵、compose up 实测、离线证据包、Evidence/Traceability 屏、KLayout 真实瓦片、Playwright E2E-1~10 10/10、Sky130A 11 变体真实 T 标定与 V1~V8 验收脚本。以下命令在项目根目录执行，推荐先激活 `.venv`：

```bash
python -m pip install --constraint requirements.lock.txt -e '.[test]'   # 锁定依赖
python -m pytest tests/ -q                                              # 全部测试（当前 261 passed）
python tests/smoke_bootstrap.py                                         # 启动包冒烟
python -m ci.license_check --json                                       # 许可证/版本锁检查
python -m ci.fetch_pdk --pdk-root pdk                                   # 拉取并校验 Sky130A
python -m ci.run_daily_r2 --base daily --pdk-root pdk --threads 4       # 同条件真实双跑 + 证据
OSW_THREADS=4 python -m osw.cli doctor runs/m0/m0-pass-r1/run_manifest.json --pdk-root pdk --threads 4
OSW_THREADS=4 python -m osw.cli reproduce m0-pass-r1 --pdk-root pdk --threads 4
python -m ci.run_m1_evidence                                            # M1 真实运行证据（fixture 接口测试，非 LLM）
python -m ci.evaluate_local_llm --provider ollama --output evidence/m1/local-llm-eval-ollama.json
python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json
python -m ci.run_m2_evidence                                            # M2 真实运行证据（fixture NoiseProfile 非真实 T）
python -m ci.evaluate_local_llm --provider openai_compatible --base-url http://127.0.0.1:8000/v1 --output evidence/m2/local-llm-eval-openai-compatible.json
python -m ci.calibrate_noise --design uart_apb --pdk sky130a --profile-output evidence/m2/noise-profile.json <runs...>
python -m ci.run_m3_evidence                                            # M3 真实运行证据（SBOM/离线包/Evidence/UI audit/V1~V8）
python -m ci.sbom                                                       # SBOM 与合规矩阵
python -m ci.run_e2e                                                    # Playwright E2E-1~10 + E2E-US1（需锁定依赖与浏览器）
python -m ci.run_fullchip_premise --timeout 60                          # 阶段 9 full-chip 前提验证（有边界/止损）
python -m ci.run_noise_calibration --workers 2 --threads 2              # B-1 真实 11 等价变体噪声标定
python -m ci.run_noise_calibration --pdk ihp_sg13g2 --workers 2 --threads 2  # 阶段 6 IHP uart_apb 11 变体噪声标定
python -m ci.run_coverage --output evidence/stage6/coverage.json        # 业务 line/branch 覆盖率（工程观测，不作 V1 依据）
python -m ci.run_rtl_coverage --output evidence/stage7/rtl-coverage/uart_apb.json  # RTL 覆盖率（Verilator line/expr/branch/toggle + FSM）
python -m ci.run_sky130_fullchip                                        # Sky130A pad ring full-chip（Chip flow，sky130_fd_io）
python -m ci.run_alt_lvs                                                # 第二连通性 LVS（KLayout NetlistComparer，D21）
set -a; source .env; set +a; python -m ci.run_full_flow                 # 阶段 8 真实 API 全流程（S0/S1+仿真+覆盖率+EDA）
python -m ci.v_checks --evidence-dir evidence/stage8 --ui-audit evidence/m3/ui-audit.json --traceability evidence/m3/traceability.json --output evidence/stage8/v-checks.json  # 阶段 8 V1~V8 判定
python -m ci.run_ihp_fullchip                                           # IHP SG13G2 full-chip（需本地 IHP PDK）
python -m ci.run_spm_3pdk --threads 2                                   # M4 V9 spm×3PDK（GF180 未获得 + 原因）
python -m ci.run_spm_noise_calibration --workers 2 --threads 2          # M4 第二 demo spm 11 变体噪声标定
python -m ci.run_m4_evidence                                            # M4 社区化证据汇总
docker compose -f deploy/docker-compose.yml up -d osw                   # 一键部署（自动构建，无需手动 build）
npm --prefix web/frontend run build                                     # 前端生产构建
```

随后按顺序读：`docs/状态.md`（现在到哪）→ `docs/参考/原始需求.md`（我要什么）→ `docs/设计方案.md`（系统长什么样）→ `docs/执行手册.md`（怎么干活）。开工与收尾只用 `/start` 与 `/end`。

## 跑真实实验

已获得真实 M0 运行证据（2026-12-20）：`demo/uart_apb` × SKY130A 两轮 LibreLane 3.0.17 容器化运行，GDS/DRC=0/LVS MATCH/STA/geometry_digest 已生成；证据包位于 `evidence/m0-pass-r1-*`、`evidence/m0-pass-r2-*`，复算 `python -m osw.cli reproduce m0-pass-r1 --pdk-root pdk --threads 4`。M3 已实现并实测 `docker compose up -d osw`（`/health` 返回 200，见 `evidence/m3/compose-smoke.json`）；未获得项与边界见阶段 4 验收报告。

M1 真实运行证据（2026-12-20）：`evidence/m1/` 含 run_id=`m1-evidence-001` 的 14 条事件、输入映射投影、Review 批注/回应配对、Agent 活动投影与 `spec_review.json`；provider=`fixture` 是明确标注的离线接口测试 provider（不是 LLM）。本地 Ollama 真实探测不可用（未安装/未运行），详见 `docs/记录/本地LLM评测报告.md`；kepler-formal 未安装，仅报告不进入硬验收，详见 `docs/记录/kepler-formal-L1评估报告.md`。

M2 真实运行证据（2026-12-21）：`evidence/m2/` 含 run_id=`m2-evidence-001` 的 78 条事件、FixLoop/受控回边/NoiseSuppressed、Compare/Diagnostics/Layout/Formal 投影与 OpenAI-compatible unavailable 报告；fixture NoiseProfile 明确非真实 T 标定，V3/V8 保持不通过。

M3 真实运行证据（2026-12-22）：`evidence/m3/` run_id=`m3-evidence-002`（68 事件，含 SBOM/合规矩阵、离线校验、compose up、E2E-1~10 10/10、Traceability 101 边、IHP full-chip pad+seal ring GDS、Sky130A 11 变体 T=[0,0]、V1~V8 5/8 判定）；详见 `docs/记录/验收报告/阶段4-v0.4.0-m3-2026-12-22.md`。

M4 真实运行证据（2026-12-22）：`evidence/m4/` 含 V9 `spm-3pdk.json`（SKY130A/IHP SG13G2 真实 pass；GF180MCU 未获得 + 原因）、spm 11 变体真实 T 标定 `noise-profile-spm-sky130a.json`（calibrated=true、n_runs=11、T=[0,0]）、V10 外部贡献者 not_obtained + 原因 `v10-community.json`、社区演示 `demo-day.json` 与汇总 `evidence.json`；详见 `docs/记录/验收报告/阶段5-v0.5.0-m4-2026-12-22.md`。

## 实测结果

| 方法 | 指标 | 边界 |
|---|---|---|
| M0 `uart_apb` × SKY130A 双跑 | DRC=0、LVS MATCH、STA 收敛、R2 一致（见阶段 1 验收报告） | 非商业 sign-off 等价；T 未标定 |
| M1 fixture 运行证据（非 LLM） | 14 事件、SpecReview prompt/completion tokens 1408/105、Review 配对已回应 | 明确标注为接口测试 provider；真实本地 LLM 输出未获得 + 原因：本机无 Ollama/模型 |
| M2 真实证据（fixture NoiseProfile 非真实 T） | 78 事件/16 类；FixLoop 自动回边 1 次、NoiseSuppressed 1 次、S9 attempt=2；Diagnostics 噪声内不构成回归；Compare 跨 attempt 灰色 within_noise；Layout geometry_digest=`m2-geo-001` | 真实 T 标定未获得 + 原因（V3 不通过）；真实 OpenAI-compatible 端点不可用（V8 不通过）；KLayout 真实瓦片栅格化/Playwright E2E 转 M3 |

## 面板 / 可视化

前端现有 9 核心屏（Flow / Review / Logs / Layout / Compare / Diagnostics / Traceability / Evidence / Agent）+ Artifacts 辅助屏、Stage/通知/Evidence/Trace 抽屉与 ⌘K 命令面板（`npm --prefix web/frontend run build` 通过）；Playwright E2E-1~10 10/10；`docker compose up` 一键部署已实测。

| 图 / 屏 | 回答什么问句 |
|---|---|
| Flow | 现在到哪、卡在哪、影响范围 |
| Review | 怎么让 Agent 改对 |
| Logs | 找到错误锚点、看清子步骤进度 |
| Layout | 违例在哪、版图与 RTL 如何对应 |
| Compare（噪声带） | 这次改动是否真的更好 |
| Diagnostics | 失败后下一步做什么 |
| Traceability | 需求有没有被实现/验证/签核 |
| Evidence | 结论能不能信、能不能离线核验 |
| Agent | AI 为什么这么做、成本多少 |

可视化硬约束：不隐藏离散度、失败点、未过门禁点；T 内差异一律灰色；证据包为断网可打开的自包含 `index.html` + SHA-256 校验清单。

## 加一个方法 / 扩展

设计口径（主依据 §11，尚未落地为代码）：

| 贡献类型 | 契约 / 入口 | 门槛 |
|---|---|---|
| 新 EDA 工具 | `adapters/<tool>/adapter.yaml` + parser + progress_anchors 测试 | 中；满足 §5.3 M 级准入三条 |
| 新 PDK | `pdk_configs/` + PDKAdapter + `signoff_deck_inventory()` | 高 |
| Agent 提示词 | `agents/prompts/*.yaml`，PR 附 A/B 对比数据更佳 | 低 |
| 新 demo | `demo/<name>/`（需求文档 + 参考 RTL + cocotb 用例） | 低 |
| 噪声案例 / 错误模式库 | 诊断引擎知识库 | 低 |

统一 Adapter 接口：`prepare(ctx) → run() → collect() → metrics() → evidence()`；指标携带 baseline/current/limit/direction/delta 与 verdict；任何新依赖进 `docs/licenses.md` 台账并区分「独立进程 / 链接 / 复制」。

## 命令速查

| 目的 | 命令 |
|---|---|
| 恢复状态并开工 | `/start` |
| 阶段收尾 | `/end` |
| 安装测试依赖 | `python -m pip install pytest` |
| 跑全部测试 | `python -m pytest tests/ -q` |
| 跑单个测试文件 | `python -m pytest tests/test_doc_headers.py -q` |
| 跑单个测试用例 | `python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q` |
| 冒烟 / 文档校验 | `python tests/smoke_bootstrap.py` |
| 跑审查门禁 | `python -m pytest tests/test_stage_review_gate.py -q` |
| M1 真实证据生成（fixture，非 LLM） | `python -m ci.run_m1_evidence` |
| 本地 LLM 评测（Ollama / fixture） | `python -m ci.evaluate_local_llm --provider ollama --output evidence/m1/local-llm-eval-ollama.json` |
| kepler-formal L1 评估（仅报告） | `python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json` |

## 边界与不做项

已裁决不做（v1.0 之前）：先进工艺、商业 sign-off 等价 / 商业 LEC / 商业工具接入、模拟与混合信号、DFT 主链路（仅实验性扩展点）、LLM 功能正确性担保、GDS 字节级可复现承诺、多用户与权限、移动端适配、分布式调度、跨版本字节级一致承诺。

四种「免费」分别声明：工具链零费用零 NDA；PDK 免费获取（IHP-Open-PDK Apache-2.0 含署名义务）；本地 LLM 零费用零外联；**流片通道不是免费**（Tiny Tapeout €70/tile；IHP Open-Silicon MPW 为低价通道），需用户自行核对面积下限、批次截止与商业条款，不写「保证可流片」。项目默认零付费支出，商业 LLM API 与云端算力由用户自行承担并逐次申请。

容器内 4 个 copyleft 承重件（OpenSTA、KLayout、iverilog、Verilator）以独立进程/容器调用构成聚合；`deploy/` 提供源码获取方式；PDK 不重分发。工程实践口径，非法律意见。

## 文档

| 想回答的问题 | 去哪 |
|---|---|
| 我要什么、哪些已拍板 | `docs/参考/原始需求.md` |
| 为什么这么定、代价、何时推翻 | `docs/决策台账.md` |
| 系统长什么样、为什么 | `docs/设计方案.md` |
| 怎么干活、红线、DoD、验收模板 | `docs/执行手册.md` |
| 文档版本 ↔ 代码 tag | `docs/文档维护日志.md` |
| 在这个仓库里干活守什么 | `CODEBUDDY.md` |
| 现在到哪、下一步 | `docs/状态.md` |
| 这一阶段做什么 | `docs/任务卡/任务卡-阶段7-v1.0剩余收口.md` |
| 人怎么参与、提交规范 | `CONTRIBUTING.md` |
| 每个 tag 交付了什么 | `CHANGELOG.md` |
| 这一阶段交付了什么 | `docs/记录/验收报告/README.md` |
