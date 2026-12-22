# OpenSilicon Workstation (OSW)

> **文件名**：README.en.md（固定，不带版本号）
> **当前版本**：v0.1 · **对应 tag**：`v0.5.0-m4` · **生成日期**：2026-12-22
> **维护方**：Agent · **上游文档**：`README.md`（中文权威）
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：human install / run / contribute (English translation, no new conclusions)
> English translation of `README.md`; the Chinese README is authoritative. This file does not create new conclusions.

A human-in-the-loop digital chip development workstation built on a 100% free/open-source toolchain and pluggable open-source LLMs: input a functional requirement (natural language or document), produce a complete GDSII on an open PDK with clean DRC/LVS, timing closure and an IO pad ring; all flow state, logs, reviews, iterations, evidence and interaction live in the Web UI, and every "pass" claim is traceable along the evidence chain to original reports.

## Highlights

- **End-to-end self-proving**: S0~S15 flow + 5 human gates, machine-readable exit criteria per stage; claims drill down via "statement -> basis -> verification -> boundary" to file/line/coordinate + digest + reproduce command.
- **Statistical reproducibility**: R1~R4 layers, triple criterion (geometry digest + unique LVS match + metrics within measured noise threshold T); noise discipline prevents statistical jitter from faking "improvement/regression".
- **UI as a core highlight**: 9 core screens + 3 drawers + Cmd-K; the only core KPI is decision latency (from failure signal to knowing what happened, why, and where to click next).
- **Fully open source, zero barrier**: toolchain zero cost and zero NDA, PDK freely obtainable, local LLM zero cost and zero egress; `docker compose up` one-click deployment (design target).
- **Honest boundaries**: byte-level GDS reproducibility is not promised; E3 assertions do not enter hard acceptance criteria; "tape-out capable" means a complete open-PDK layout with clean DRC/LVS, timing closure and IO pad ring, not commercial sign-off equivalence.

## Five-minute quick start

> Completed stages: M0 foundation (`v0.1.0-m0`), M1 spec & generation (`v0.2.0-m1`), M2 physical-loop closure (`v0.3.0-m2`), M3 hardening & release (`v0.4.0-m3`, pending owner acceptance; DoD 6 pass / 1 warning; V1~V8 honestly 5/8). M3 includes IHP SG13G2 full-chip GDS (pad ring + seal ring), dual-PDK comparability contract, SBOM/compliance matrix, measured compose up, offline evidence package, Evidence/Traceability screens, real KLayout tiles, Playwright E2E-1~10 10/10, real Sky130A 11-variant T calibration, and V1~V8 checks. Run commands at repository root; activating `.venv` is recommended:

```bash
python -m pip install --constraint requirements.lock.txt -e '.[test]'
python -m pytest tests/ -q
python tests/smoke_bootstrap.py
python -m ci.license_check --json
python -m ci.fetch_pdk --pdk-root pdk
python -m ci.run_daily_r2 --base daily --pdk-root pdk --threads 4
OSW_THREADS=4 python -m osw.cli doctor runs/m0/m0-pass-r1/run_manifest.json --pdk-root pdk --threads 4
OSW_THREADS=4 python -m osw.cli reproduce m0-pass-r1 --pdk-root pdk --threads 4
python -m ci.run_m1_evidence
python -m ci.evaluate_local_llm --provider ollama --output evidence/m1/local-llm-eval-ollama.json
python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json
python -m ci.run_m2_evidence
python -m ci.evaluate_local_llm --provider openai_compatible --base-url http://127.0.0.1:8000/v1 --output evidence/m2/local-llm-eval-openai-compatible.json
python -m ci.calibrate_noise --design uart_apb --pdk sky130a --profile-output evidence/m2/noise-profile.json <runs...>
python -m ci.run_m3_evidence
python -m ci.sbom
python -m ci.run_e2e
python -m ci.run_noise_calibration --workers 2 --threads 2
python -m ci.run_ihp_fullchip
docker compose -f deploy/docker-compose.yml up -d osw
npm --prefix web/frontend run build
```

Then read in order: `docs/状态.md` -> `docs/参考/原始需求.md` -> `docs/设计方案.md` -> `docs/执行手册.md`. Use `/start` and `/end` only for stage start/finish.

## Real runs and evidence

- M0: `demo/uart_apb` x SKY130A two LibreLane 3.0.17 container runs; GDS/DRC=0/LVS MATCH/STA/geometry_digest produced (`evidence/m0-pass-r1-*`, `evidence/m0-pass-r2-*`).
- M1: `evidence/m1/` run `m1-evidence-001` (14 events, input mapping, review pairing, agent projection, `spec_review.json`); provider=`fixture` is explicitly a non-LLM interface-test provider. Real local Ollama was unavailable; kepler-formal was not installed (report only, not hard acceptance).
- M2: `evidence/m2/` run `m2-evidence-001` (78 events, FixLoop/controlled back-edge/NoiseSuppressed); fixture NoiseProfile is not a real T calibration; V3/V8 stay not_passed.
- M3: `evidence/m3/` run `m3-evidence-002` (68 events; SBOM/compliance, offline verification, compose up, E2E-1~10 10/10, Traceability 101 edges, IHP full-chip pad+seal ring GDS, Sky130A 11-variant T=[0,0], V1~V8 5/8); see `docs/记录/验收报告/阶段4-v0.4.0-m3-2026-12-22.md`.
- M4 (in progress): `evidence/m4/spm-3pdk.json` honestly records V9 per-PDK results (SKY130A and IHP SG13G2 real pass; GF180MCU unavailable with reason); `evidence/m4/noise-profile-spm-sky130a.json` records second-demo calibration when obtained.

## Screens / visualization

9 core screens (Flow / Review / Logs / Layout / Compare / Diagnostics / Traceability / Evidence / Agent) + Artifacts auxiliary screen, Stage/notification/Evidence/Trace drawers and Cmd-K palette. Visualization hard constraints: never hide dispersion, failure points or failed gates; differences within T are shown in grey; the evidence package is a self-contained offline `index.html` + SHA-256 manifest.

## Contribute a method / extension

| Contribution | Contract / entry | Barrier |
|---|---|---|
| New EDA tool | `adapters/<tool>/adapter.yaml` + parser + progress_anchors tests | Medium; must satisfy M-level admission |
| New PDK | `pdk_configs/` + PDKAdapter + `signoff_deck_inventory()` | High |
| Agent prompt | `agents/prompts/*.yaml`, A/B data welcome | Low |
| New demo | `demo/<name>/` (spec + reference RTL + testbench) | Low |
| Noise cases / error pattern library | diagnostics knowledge base | Low |

Unified adapter interface: `prepare(ctx) -> run() -> collect() -> metrics() -> evidence()`. Architecture/state machine/adapter spec/agent interface/noise method changes go through `docs/rfcs/` (template: motivation, evidence level, compatibility impact, acceptance-script changes). See `.github/PULL_REQUEST_TEMPLATE.md` and `docs/contribution-templates/`.

## Boundaries and non-goals

Not done before v1.0: advanced nodes, commercial sign-off equivalence / commercial LEC / commercial tools, analog & mixed-signal, DFT main-chain (experimental extension point only), LLM functional-correctness guarantee, byte-level GDS reproducibility promise, multi-user/permissions, mobile adaptation, distributed scheduling, cross-version byte-identical promise.

The four "free" claims are separate: toolchain zero cost/zero NDA; PDK freely obtainable (IHP-Open-PDK Apache-2.0 with attribution); local LLM zero cost and zero egress; **tape-out channels are not free** (Tiny Tapeout ~EUR70/tile; IHP Open-Silicon MPW low-cost). Default project spend is zero; commercial LLM API and cloud compute are borne by the user.

## Documentation map

- Requirements / decisions: `docs/参考/原始需求.md`, `docs/决策台账.md`
- System design and how to work: `docs/设计方案.md`, `docs/执行手册.md`
- Current state and next step: `docs/状态.md`
- Task card: `docs/任务卡/`
- Contribution guide: `CONTRIBUTING.md` / `CONTRIBUTING.en.md`
- Evidence and reports: `docs/记录/验收报告/`
