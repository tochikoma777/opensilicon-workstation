# CHANGELOG

> **文件名**：CHANGELOG.md（固定，不带版本号）
> **当前版本**：v0.2 · **对应 tag**：`v0.1.0-m0` · **生成日期**：2026-12-20
> **维护方**：Agent · **上游文档**：`docs/执行手册.md`
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：每个 tag 交付了什么
> CHANGELOG 只记录 tag 交付；无 tag 的文档刷新不记条目。

## v0.1.0-m0 — 2026-12-20

阶段 1 = M0 地基首个代码里程碑（代码提交 `d5a44c646cace05aacb0e28c3bb5cbe46b573fd5`）。

- 交付：`uart_apb` × SKY130A 真实 S2~S15 流程（GDS、Magic/KLayout DRC=0、Netgen LVS MATCH、STA、geometry_digest）；三契约与 append-only 事件存储；13 态/静态 DAG/Orchestrator；LibreLane 薄封装；`osw doctor`/`osw reproduce`；最小 UI（Flow/Logs/Artifacts）；沙箱与 V6；R2 双跑与自包含证据包；版本锁与许可证台账白名单。
- 已知问题 / 边界：GitHub 远端每日工作流尚未在 remote runner 实跑；T 未标定（R3 unevaluated）；无 IO pad ring / 商业 signoff 等价；镜像内逐项 LICENSE 原文与完整源码副本未入仓（发布前按台账核对）；V2 路线起点重算耗时超 40%，checkpoint 续跑 39.8% 通过（详见阶段 1 验收报告）。
- 镜像 digest 变更：LibreLane 镜像锁定 `ghcr.io/librelane/librelane@sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e`；PDK volare `8afc8346a57fe1ab7934ba5a6056ea8b43078e71`。
- 噪声例外公示：本里程碑仅做 R2 同条件双跑，不做噪声阈值 T 判定；R4 仅观测（两轮 GDS raw sha256 不同），不承诺字节级一致。
