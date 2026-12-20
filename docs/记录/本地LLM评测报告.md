# 本地 LLM 评测报告（M1）

> **文件名**：本地LLM评测报告.md（固定，不带版本号）
> **当前版本**：v0.2 · **对应 tag**：`v0.2.0-m1` · **生成日期**：2026-12-20
> **维护方**：Agent · **上游文档**：`docs/设计方案.md` §8 · `docs/决策台账.md` D9 / D11
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：M1 本地开源 LLM 最小接入真实验证到了什么、边界是什么

## 1. 接入路径（已实现）

- 代码：`agents/providers.py` 的 `OllamaProvider`（本机 `http://127.0.0.1:11434`，零付费、零云外联）与 `FixtureProvider`（确定性离线接口测试 provider，**不是 LLM**）。
- 评测 CLI：`python -m ci.evaluate_local_llm --provider {ollama|fixture} --model <name> --temperature <t> --seed <s> --output <json>`。
- 审计：每次调用记录 `provider` / `model` / `temperature` / `seed` / `prompt_template_hash` / `prompt_tokens` / `completion_tokens` / `cost_est` 到 `ModelInvoked` 事件；`AgentContextBuilt` / `ContextTrimmed` / `SchemaValidated` 同样落入 append-only 事件表。
- 两条样本：`spec_review_uart`（S0 validate）与 `rtl_gen_feedback`（S1 RTLGen + 1 条 `@agent` 指令配对回应）。

## 2. 真实运行记录

### 2.1 本地 Ollama 真实探测（结果：未获得）

- 命令：`.venv/bin/python -m ci.evaluate_local_llm --provider ollama --model qwen2.5:0.5b-instruct --temperature 0.0 --seed 0 --output evidence/m1/local-llm-eval-ollama.json`
- 模型 / 参数：provider=`ollama`，model=`qwen2.5:0.5b-instruct`，temperature=`0.0`，seed=`0`
- 实际结果：`status: unavailable`；`reason: ollama endpoint unreachable: <urlopen error [Errno 111] Connection refused>`；两个样本均为 `not_run`，`output=null`、`invocation=null`，未编造任何 token / 成本 / 质量数字。
- 环境事实：本机未安装 `ollama` / `vllm` / `llama-cli` / `transformers` / `torch` / `llama_cpp`（探测命令输出见阶段 2 验收报告）。
- 边界：**未获得 + 原因**：本机无可用本地开源模型服务；真实 LLM 质量、真实模型 token 与硬件需求待安装本地模型后复测（再评估信号：本机启动 Ollama 并拉取锁定模型）。

### 2.2 Fixture 接口测试运行（结果：可运行，但明确不是 LLM）

- 命令：`.venv/bin/python -m ci.evaluate_local_llm --provider fixture --temperature 0.0 --seed 0 --output evidence/m1/local-llm-eval-fixture.json`
- 模型 / 参数：provider=`fixture`，model=`fixture-v1`，temperature=`0.0`，seed=`0`
- 实际结果：`status: ok`；两个样本均 `succeeded`、输出通过 JSON Schema 校验：
  - `spec_review_uart`：`Agent=SpecReview`、`status=succeeded`、`prompt_tokens=801`、`completion_tokens=103`、`cost_est=0.0`；
  - `rtl_gen_feedback`：`Agent=RTLGen`、`status=succeeded`、`prompt_tokens=452`、`completion_tokens=99`、`cost_est=0.0`，输出 `responses[0].annotation_id=cmt-eval-1`。
- 证据文件：`evidence/m1/local-llm-eval-fixture.json`、`evidence/m1/evidence.json`（run_id=`m1-evidence-001`，14 条事件，含 `AgentContextBuilt` / `ContextTrimmed` / `SchemaValidated` / `ModelInvoked`）。
- 边界：fixture 是确定性离线接口测试 provider，**不是 LLM**；其样本输出仅证明 Agent 契约、JSON Schema、反馈-回应配对、上下文裁剪与事件审计链路可运行，不代表模型质量或真实 LLM 指标，不用于 E2E 或 LLM 功能正确性担保。fixture 的 `prompt_tokens` / `completion_tokens` 为 `agents/context.py::estimate_tokens` 的启发式估算（ceil(chars/4)），仅用于接口与事件链验证，不是真实 tokenizer 计数或 LLM 指标。

## 3. 未获得项（诚实登记）

| 项 | 状态 |
|---|---|
| 真实本地模型样本输出 / 质量对比 | 未获得 + 原因：本机无可用本地 LLM 服务/权重 |
| 真实模型 token 与延迟 | 未获得 + 原因：Ollama 未运行，未产生调用 |
| 本地 LLM 最低硬件配置实测 | 未获得 + 原因：无本地模型可测；设计方案 §8 预算仍为设计预算 |
| 付费 API 成本 | 不适用：M1 不采购付费依赖、零项目付费支出 |
