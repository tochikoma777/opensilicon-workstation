# CHANGELOG

> **文件名**：CHANGELOG.md（固定，不带版本号）
> **当前版本**：v0.9 · **对应 tag**：`v1.0.0` · **生成日期**：2026-12-26
> **维护方**：Agent · **上游文档**：`docs/执行手册.md`
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：每个 tag 交付了什么
> CHANGELOG 只记录 tag 交付；无 tag 的文档刷新不记条目。

## v1.0.0 — 2026-12-25

正式发布 tag（负责人 D25 书面接受当前 L-7 全芯片签核边界；D26 确认追加；annotated tag `0b9e9440f6425b2fbdef09fca66d1df138dab6db` 指向最后代码提交 `ba590a7fbcc29c88b6d60996097021cbde298c6c`，阶段 10 无新增实现代码）。

- 交付基线：M0~M4 全链路 + 阶段 6/7/8/9：Sky130A pad ring full-chip GDS（83 pads）与第二连通性 LVS MATCH；`V1~V8` 8/8 pass（阶段 8/9 证据，V5 UI 19 passed / 16 项 UI 验收）；UI Run 创建/启动/审批/执行触发 API 与真实 US-1 路径；RTL 覆盖率、真实 API 全流程、SBOM/离线证据包/compose 部署/Playwright E2E/UI 审计；阶段 10 D24 受控预算复测：Magic Streamout 600s 完成完整 GDS（69,931,610 bytes，sha256 `c07f2742...`），Magic vs KLayout XOR=89/67 层，自 XOR=0/67 层。
- 已知问题 / 边界（发布声明必须保留）：**full-chip 签核未通过/未收口，不宣称签核通过或商业 sign-off 等价**——KLayout DRC 1367 违例（全部在 pad 环带，1279 条 wide/huge-metal 间距规则）、Netgen LVS 顶层 pin matching 失败（非 MATCH，layout 缺 VDD/VSS，65 pin mismatch）、Magic DRC/Density/Filler/Antenna 与 KLayout LVS deck 仍超止损、Magic-vs-KLayout XOR=89 非 0、阶段 8 保留 max slew 29 / max cap 16 违例、seal ring 仅 100×100µm 小样未并入 full-chip GDS；本地零外联 LLM 为缺口（使用负责人 API 完成真实评测）、GF180MCU PDK 未获得、IHP×spm NoiseProfile 未标定（V9 IHP pairing unevaluated）、V10 外部贡献者/外部试用 0/3 补强非阻断、axe-core 未获得、L-1 PR CI 远端尚未触发/观测（`origin` 已配置并推送 `master`/`v1.0.0`）、L-6 S0 规格歧义待处理。再评估信号见 `docs/状态.md` §8 台账。
- 证据与报告：`evidence/stage10/fullchip-rerun-summary.json`、`docs/记录/阶段记录/阶段-10-L-7签核复测记录.md`、`docs/记录/验收报告/阶段-10-无tag-2026-12-25.md`；边界接受见 `docs/决策台账.md` D25/D26（阶段 11 结项收尾授权见 D27）。

## v0.5.0-m4 — 2026-12-22

阶段 5 = M4 社区化代码里程碑（代码/测试提交 `89da906c729fd2e6b12568d414f32a7911d5e9ec`）。

- 交付：自建 `demo/spm`（8×8 有符号串并乘法器 + testbench）与 `ci/run_spm_3pdk.py`（V9：SKY130A/IHP SG13G2 真实 LibreLane pass、GF180MCU 未获得 + 原因）；`ci/run_spm_noise_calibration.py` 完成第二 demo spm SKY130A 11 变体真实标定（`evidence/m4/noise-profile-spm-sky130a.json`，T=[0,0]）；`ci/run_m4_evidence.py` 与 V10 社区挑战诚实记录（外部贡献者 not_obtained + 原因）；`web/frontend/src/wasmLayoutAdapter.ts` WASM 版图 adapter 原型（实验性、不作权威依赖、不落像素持久化）；`docs/提案/` 模板、`.github/PULL_REQUEST_TEMPLATE.md`、新 adapter/PDK/demo 模板；`README.en.md` / `CONTRIBUTING.en.md` 英文翻译；`docs/社区/` 社区演示材料与反馈台账；M4 测试与 CI 证据步骤。
- 已知问题 / 边界：V9 GF180MCU PDK 未获得；spm IHP NoiseProfile 未标定（IHP T 配对 unevaluated）；V10 外部贡献者复算与 3 名外部试用者 US-1 未获得（不编造）；WASM 仅原型与构建检查，真实浏览器运行未获得 + 原因；社区演示截图未获得 + 原因；V1~V8 仍 5/8（V1/V7/V8 原边界未变），未打 `v1.0.0`；远端 CI 无 git remote 未观测（L-1）。
- 运行证据：`evidence/m4/`（`spm-3pdk.json`、`noise-profile-spm-sky130a.json`、`spm-noise-calibration.json`、`v10-community.json`、`demo-day.json`、`evidence.json` 非空；11 次真实 spm 标定约 6m21s）；详见 `docs/记录/验收报告/阶段-5-v0.5.0-m4-2026-12-22.md`。

## v0.4.0-m3 — 2026-12-22

阶段 4 = M3 硬化与发布代码里程碑（代码/测试提交 `5a3dce1a380329c4db5e904cebbf653dc955405d`）。

- 交付：`pdk_configs/ihp_sg13g2/pdk.yaml` + `adapters/pdk.py`（锁定 IHP-Open-PDK `c4b8b4...`、`signoff_deck_inventory()`、`can_compare()`）；`ci/run_ihp_fullchip.py` + `demo/uart_apb/ihp_chip/`（83 pads + seal ring 的真实 IHP GDS；本轮跳过 filler/density/DRC/LVS 边界已记录）；`ci/dual_pdk_compare.py` 跨 PDK 禁止优劣；`ci/run_noise_calibration.py` 真实 11 等价变体 Sky130A 标定 T=[0,0] 与 `ci/triple_criterion.py`；`ci/sbom.py` SBOM/合规矩阵；`deploy/docker-compose.yml` + `Dockerfile`（固定基础镜像 digest、compose up 实测 `/health` 200）与 `ci/compose_smoke.py`；`ci/offline_bundle.py` 离线包校验；Evidence/Traceability 屏与 `/evidence` `/traceability` API、离线导出（失败 Run 可导出不可发布、`actor=ci-bot` 可见）；KLayout 服务端真实瓦片（锁定容器、几何 µm、缓存 key=`geometry_digest`、不落像素）；⌘K 命令面板、9 屏 + 抽屉与 Playwright E2E-1~10（10/10、16/16 UI 验收）；`ci/v_checks.py` V1~V8 逐项 honest 判定与 `ci/run_m3_evidence.py` 证据。
- 已知问题 / 边界：V1~V8 当前 5/8（V2/V3/V4/V5/V6 pass）；V1 缺 KLayout LVS 双跑与业务 line/cond 覆盖率（L-2）；V7 缺 IHP SG13G2 NoiseProfile 标定（IHP full-chip GDS/双 PDK 可比性已有真实证据）；V8 受本机 8GB 显存硬件阻塞且无可用端点（B-2 保持未获得 + 原因）；IHP full-chip 运行按运行时预算跳过 filler/density/DRC/LVS；远端 CI 无 git remote 未观测（L-1）。
- 运行证据：`evidence/m3/`（run_id=`m3-evidence-002`，generated_at=`2026-12-21T16:12:06Z`，68 事件；含 SBOM/离线/compose/E2E/Traceability/IHP full-chip/B-1/V checks 等非空文件）；详见 `docs/记录/验收报告/阶段-4-v0.4.0-m3-2026-12-22.md`。

## v0.3.0-m2 — 2026-12-21

阶段 3 = M2 物理段闭环代码里程碑（代码/测试提交 `ce0b15050ff433348663c4cde2def086b3db0acc`）。

- 交付：FixLoop 三类受控回边（S9→S5 / S10,S11→S6 / S2,S3→S1）+ 1 自动 + N 人工预算 + STALE/ApprovalExpired/NoiseSuppressed 事件；Criterion Evaluator 噪声纪律与 T 未标定禁优劣；Compare 噪声带投影/API/Markdown 导出与 Compare 屏；Diagnostics 引擎（L1/L2/L3、二次确认、日志尾部 50 行、噪声内不判回归）与 Diagnostics 屏；Layout v1 投影（`.lyp` 三层、µm DRC 防像素持久化、网表交叉、geometry_digest 懒加载计划）与 Layout 屏；S2'/S5b 形式层独立 SKIPPED/not_enabled 编码；OpenAI-compatible provider 与 `ci.evaluate_local_llm` 支持；Logs 重连补齐/通知/状态恢复/分组迷你视图；`ci.run_m2_evidence.py` 真实证据与 CI 步骤。
- 已知问题 / 边界：真实 T 标定未执行（未获得 + 原因：需 ≥11 次等价变体全流程），V3 不通过；M2 证据使用明确标注 fixture NoiseProfile（非真实 T 标定）；OpenAI-compatible 端点不可用（`evidence/m2/local-llm-eval-openai-compatible.json` unavailable），V8 不通过；KLayout 服务端真实瓦片栅格化未执行、Playwright E2E-1~10 未实现（转入 M3 卡）；远端 CI 无 git remote 未观测（L-1）；覆盖率未采集（L-2）；kepler-formal/sby/yosys 未安装，S2'/S5b SKIPPED/not_enabled。
- 运行证据：`evidence/m2/`（run_id=`m2-evidence-001`，generated_at=`2026-12-21T13:18:06Z`，78 事件/16 类，10 文件；另有 OpenAI-compatible unavailable 报告）；详见 `docs/记录/验收报告/阶段-3-v0.3.0-m2-2026-12-21.md`。

## v0.2.0-m1 — 2026-12-20

阶段 2 = M1 规格与生成代码里程碑（代码提交 `e800480e15fdee949694045a702f60992f2089bb`）。

- 交付：输入映射矩阵与 S0 双模式（generate / validate / validate_degraded / extract_minimal / SKIPPED，用户原文只读）；`agents/` 外置提示词 + JSON Schema + 工具边界 + 四层上下文预算 + `AgentInvocation`/事件审计 + 模型不可用人工降级；结构化批注/Review 屏与 Agent 活动屏 v1；Ollama 本地 provider 接入与明确标注非 LLM 的 fixture 接口测试、kepler-formal L1 评估报告；M1 测试与 CI 证据生成。
- 已知问题 / 边界：本机未安装/未运行 Ollama 或本地模型，真实本地 LLM 样本/质量/token 未获得 + 原因；kepler-formal 未安装，仅评估报告、不进入硬验收；PR CI 新流程远端尚未实跑；fixture token 为启发式估算，不当真实 LLM 指标；FixLoop/Compare/Layout/Diagnostics 与 M3 IHP/SBOM/compose 未实现。
- 运行证据：`evidence/m1/`（run_id=`m1-evidence-001`，14 事件，共 51,469 bytes）、`docs/记录/评估报告/本地LLM-评测报告.md`、`docs/记录/评估报告/kepler-formal-L1-评估报告.md`；详见 `docs/记录/验收报告/阶段-2-v0.2.0-m1-2026-12-20.md`。

## v0.1.0-m0 — 2026-12-20

阶段 1 = M0 地基首个代码里程碑（代码提交 `d5a44c646cace05aacb0e28c3bb5cbe46b573fd5`）。

- 交付：`uart_apb` × SKY130A 真实 S2~S15 流程（GDS、Magic/KLayout DRC=0、Netgen LVS MATCH、STA、geometry_digest）；三契约与 append-only 事件存储；13 态/静态 DAG/Orchestrator；LibreLane 薄封装；`osw doctor`/`osw reproduce`；最小 UI（Flow/Logs/Artifacts）；沙箱与 V6；R2 双跑与自包含证据包；版本锁与许可证台账白名单。
- 已知问题 / 边界：GitHub 远端每日工作流尚未在 remote runner 实跑；T 未标定（R3 unevaluated）；无 IO pad ring / 商业 signoff 等价；镜像内逐项 LICENSE 原文与完整源码副本未入仓（发布前按台账核对）；V2 路线起点重算耗时超 40%，checkpoint 续跑 39.8% 通过（详见阶段 1 验收报告）。
- 镜像 digest 变更：LibreLane 镜像锁定 `ghcr.io/librelane/librelane@sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e`；PDK volare `8afc8346a57fe1ab7934ba5a6056ea8b43078e71`。
- 噪声例外公示：本里程碑仅做 R2 同条件双跑，不做噪声阈值 T 判定；R4 仅观测（两轮 GDS raw sha256 不同），不承诺字节级一致。
