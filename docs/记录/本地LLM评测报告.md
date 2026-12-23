# 本地 LLM 评测报告（M1）

> **文件名**：本地LLM评测报告.md（固定，不带版本号）
> **当前版本**：v0.4 · **对应 tag**：`v0.5.0-m4` · **生成日期**：2026-12-23
> **维护方**：Agent · **上游文档**：`docs/设计方案.md` §8 · `docs/决策台账.md` D9 / D11
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：M1 本地开源 LLM 最小接入真实验证到了什么、边界是什么

## 1. 接入路径（已实现）

- 代码：`agents/providers.py` 的 `OllamaProvider`（本机 `http://127.0.0.1:11434`，零付费、零云外联）、`OpenAICompatibleProvider`（M2/D18：`base_url` + 环境变量密钥、不入库不写报告，兼容 vLLM/Ollama/LM Studio/自备 API）与 `FixtureProvider`（确定性离线接口测试 provider，**不是 LLM**）。
- 评测 CLI：`python -m ci.evaluate_local_llm --provider {ollama|openai_compatible|fixture} --model <name> --base-url <url> --api-key-env <env> --temperature <t> --seed <s> --output <json>`。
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

### 2.3 M2 OpenAI-compatible endpoint 探测（结果：未获得）

- 命令：`.venv/bin/python -m ci.evaluate_local_llm --provider openai_compatible --base-url http://127.0.0.1:9/unreachable --api-key-env OSW_OPENAI_API_KEY --output evidence/m2/local-llm-eval-openai-compatible.json`
- 实际结果（2026-12-21T13:38:23Z）：`status=unavailable`、`provider_kind=openai_compatible_endpoint`、`api_key_present=false`；`reason: openai-compatible endpoint unreachable: <urlopen error [Errno 111] Connection refused>`；未编造任何输出/token，密钥未出现在报告中。
- 边界：**未获得 + 原因**：本机未运行可用 OpenAI-compatible 端点或 7B 级及以上本地模型；V8 保持不通过（provider 测试覆盖可用路径与密钥不泄漏，接口测试不等同真实模型能力评测）。

### 2.4 阶段 7 真实 API 评测（D20/D21：当前用外部 API，本地零外联记缺口）

- 凭据方式：项目根 `.env`（gitignore、权限 600）由负责人填写；命令显式 `set -a; source .env; set +a` 注入，Agent 不打印/不回显；代码不读 `.env`；密钥未出现在报告中。
- 命令：`.venv/bin/python -m ci.evaluate_local_llm --provider openai_compatible --model deepseek-flash --timeout 240 --output evidence/stage7/local-llm-eval-api-flash.json`
- 实际结果（2026-12-23）：`status=ok`、`provider=openai_compatible`、`provider_kind=openai_compatible_endpoint`、`model=deepseek-flash`、`api_key_present=true`、`api_key_in_report=false`；`spec_review_uart` succeeded（prompt_tokens=1007、completion_tokens=2472）；`rtl_gen_feedback` succeeded（prompt_tokens=597、completion_tokens=11959）。
- 边界：这是**外部 OpenAI-compatible API**（数据发送到 `https://api.deepseek.com`，费用由负责人承担），**不是本地零外联**；本地零外联 LLM 按 D20/D21 记缺口/延期项。首次默认 30s 超时导致第二个样本 degraded，已新增 CLI `--timeout` 并重跑成功；`evidence/stage7/local-llm-eval-api-flash.json` 为真实运行证据。

## 3. 未获得项（诚实登记）

| 项 | 状态 |
|---|---|
| 真实本地模型 / OpenAI-compatible 端点样本输出与质量对比 | 未获得 + 原因：本机无可用本地 LLM 服务/权重或已配置端点；M2 探测记录 unavailable（`evidence/m2/local-llm-eval-openai-compatible.json`） |
| 真实模型 token 与延迟 | 未获得 + 原因：Ollama 未运行，未产生调用 |
| 本地 LLM 最低硬件配置实测 | 未获得 + 原因：无本地模型可测；设计方案 §8 预算仍为设计预算 |
| 本地零外联 LLM 跑通 | 缺口/延期（D20/D21）：本机 8GB 显存无法部署非量化 7B、外网不通；当前先用负责人提供的 API（`evidence/stage7/local-llm-eval-api-flash.json`），以后条件满足再补 |
| 真实 API 评测 | 已获得（2026-12-23，`deepseek-flash`，2/2 样本 succeeded，外部 API 非本地零外联） |
| 付费 API 成本 | 不适用：M1 不采购付费依赖、零项目付费支出；当前 API 费用由负责人承担，未在本项目记账 |
