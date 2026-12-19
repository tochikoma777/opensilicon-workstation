# OpenSilicon Workstation（OSW）

> **文件名**：README.md（固定，不带版本号）
> **当前版本**：v0.4 · **对应 tag**：`—` · **生成日期**：2026-12-18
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

> 项目处于阶段 0 文档定稿（进行中），OSW 本体未实现。以下为启动包骨架内**当前真实可跑**的零重依赖命令，在项目根目录执行：

```bash
python -m pip install pytest                                      # 安装测试依赖
python -m pytest tests/ -q                                       # 全部文档头单测
python -m pytest tests/test_doc_headers.py -q                    # 单个测试文件
python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q  # 单个测试用例
python tests/smoke_bootstrap.py                                  # 启动包冒烟：交付件路径与行数（非空证据）
```

随后按顺序读：`docs/状态.md`（现在到哪）→ `docs/参考/原始需求.md`（我要什么）→ `docs/设计方案.md`（系统长什么样）→ `docs/执行手册.md`（怎么干活）。开工与收尾只用 `/start` 与 `/end`。

## 跑真实实验

未获得 + 原因：阶段 1（M0 地基）尚未开始，`osw doctor` / `osw reproduce` / `docker compose up` 均为《设计方案》中的设计命令，尚无实现，不在此给出不可运行的命令。首个可跑实验的目标为锚点 demo `uart_apb`（约 3–6k 门，SKY130A，手工驱动出 GDS）。

## 实测结果

| 方法 | 指标 | 边界 |
|---|---|---|
| 未获得 + 原因：项目尚未开工 | 未获得 + 原因：无本项目实测数据 | 外部参考不作为验收门槛；实测后回填并划掉外部值 |

## 面板 / 可视化

起服务：未获得 + 原因：UI 尚未实现（设计目标为 `docker compose up` 后 UI 可访问 ≤60s）。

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
| 这一阶段做什么 | `docs/任务卡/任务卡-阶段1-M0地基.md` |
| 人怎么参与、提交规范 | `CONTRIBUTING.md` |
| 每个 tag 交付了什么 | `CHANGELOG.md` |
| 这一阶段交付了什么 | `docs/记录/验收报告/README.md` |
