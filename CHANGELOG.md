# CHANGELOG

> **文件名**：CHANGELOG.md（固定，不带版本号）
> **当前版本**：v0.4 · **对应 tag**：`v0.3.0-m2` · **生成日期**：2026-12-21
> **维护方**：Agent · **上游文档**：`docs/执行手册.md`
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：每个 tag 交付了什么
> CHANGELOG 只记录 tag 交付；无 tag 的文档刷新不记条目。

## v0.3.0-m2 — 2026-12-21

阶段 3 = M2 物理段闭环代码里程碑（代码/测试提交 `ce0b15050ff433348663c4cde2def086b3db0acc`）。

- 交付：FixLoop 三类受控回边（S9→S5 / S10,S11→S6 / S2,S3→S1）+ 1 自动 + N 人工预算 + STALE/ApprovalExpired/NoiseSuppressed 事件；Criterion Evaluator 噪声纪律与 T 未标定禁优劣；Compare 噪声带投影/API/Markdown 导出与 Compare 屏；Diagnostics 引擎（L1/L2/L3、二次确认、日志尾部 50 行、噪声内不判回归）与 Diagnostics 屏；Layout v1 投影（`.lyp` 三层、µm DRC 防像素持久化、网表交叉、geometry_digest 懒加载计划）与 Layout 屏；S2'/S5b 形式层独立 SKIPPED/not_enabled 编码；OpenAI-compatible provider 与 `ci.evaluate_local_llm` 支持；Logs 重连补齐/通知/状态恢复/分组迷你视图；`ci.run_m2_evidence.py` 真实证据与 CI 步骤。
- 已知问题 / 边界：真实 T 标定未执行（未获得 + 原因：需 ≥11 次等价变体全流程），V3 不通过；M2 证据使用明确标注 fixture NoiseProfile（非真实 T 标定）；OpenAI-compatible 端点不可用（`evidence/m2/local-llm-eval-openai-compatible.json` unavailable），V8 不通过；KLayout 服务端真实瓦片栅格化未执行、Playwright E2E-1~10 未实现（转入 M3 卡）；远端 CI 无 git remote 未观测（L-1）；覆盖率未采集（L-2）；kepler-formal/sby/yosys 未安装，S2'/S5b SKIPPED/not_enabled。
- 运行证据：`evidence/m2/`（run_id=`m2-evidence-001`，generated_at=`2026-12-21T13:18:06Z`，78 事件/16 类，10 文件；另有 OpenAI-compatible unavailable 报告）；详见 `docs/记录/验收报告/阶段3-v0.3.0-m2-2026-12-21.md`。

## v0.2.0-m1 — 2026-12-20

阶段 2 = M1 规格与生成代码里程碑（代码提交 `e800480e15fdee949694045a702f60992f2089bb`）。

- 交付：输入映射矩阵与 S0 双模式（generate / validate / validate_degraded / extract_minimal / SKIPPED，用户原文只读）；`agents/` 外置提示词 + JSON Schema + 工具边界 + 四层上下文预算 + `AgentInvocation`/事件审计 + 模型不可用人工降级；结构化批注/Review 屏与 Agent 活动屏 v1；Ollama 本地 provider 接入与明确标注非 LLM 的 fixture 接口测试、kepler-formal L1 评估报告；M1 测试与 CI 证据生成。
- 已知问题 / 边界：本机未安装/未运行 Ollama 或本地模型，真实本地 LLM 样本/质量/token 未获得 + 原因；kepler-formal 未安装，仅评估报告、不进入硬验收；PR CI 新流程远端尚未实跑；fixture token 为启发式估算，不当真实 LLM 指标；FixLoop/Compare/Layout/Diagnostics 与 M3 IHP/SBOM/compose 未实现。
- 运行证据：`evidence/m1/`（run_id=`m1-evidence-001`，14 事件，共 51,469 bytes）、`docs/记录/本地LLM评测报告.md`、`docs/记录/kepler-formal-L1评估报告.md`；详见 `docs/记录/验收报告/阶段2-v0.2.0-m1-2026-12-20.md`。

## v0.1.0-m0 — 2026-12-20

阶段 1 = M0 地基首个代码里程碑（代码提交 `d5a44c646cace05aacb0e28c3bb5cbe46b573fd5`）。

- 交付：`uart_apb` × SKY130A 真实 S2~S15 流程（GDS、Magic/KLayout DRC=0、Netgen LVS MATCH、STA、geometry_digest）；三契约与 append-only 事件存储；13 态/静态 DAG/Orchestrator；LibreLane 薄封装；`osw doctor`/`osw reproduce`；最小 UI（Flow/Logs/Artifacts）；沙箱与 V6；R2 双跑与自包含证据包；版本锁与许可证台账白名单。
- 已知问题 / 边界：GitHub 远端每日工作流尚未在 remote runner 实跑；T 未标定（R3 unevaluated）；无 IO pad ring / 商业 signoff 等价；镜像内逐项 LICENSE 原文与完整源码副本未入仓（发布前按台账核对）；V2 路线起点重算耗时超 40%，checkpoint 续跑 39.8% 通过（详见阶段 1 验收报告）。
- 镜像 digest 变更：LibreLane 镜像锁定 `ghcr.io/librelane/librelane@sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e`；PDK volare `8afc8346a57fe1ab7934ba5a6056ea8b43078e71`。
- 噪声例外公示：本里程碑仅做 R2 同条件双跑，不做噪声阈值 T 判定；R4 仅观测（两轮 GDS raw sha256 不同），不承诺字节级一致。
