<div align="center">

<h1>OpenSilicon Workstation (OSW)</h1>

<p><strong>Open-source, evidence-first digital chip development workstation</strong><br/>
From natural-language requirements to traceable, reproducible GDSII with an IO pad ring on an open PDK</p>

<p>
  <img src="https://img.shields.io/badge/release-v1.0.0-2563eb?style=flat-square" alt="release v1.0.0"/>
  <img src="https://img.shields.io/badge/license-Apache--2.0-blue?style=flat-square" alt="Apache-2.0"/>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+"/>
  <img src="https://img.shields.io/badge/node-18%2B%20%28CI%2020%29-5FA04E?style=flat-square&logo=nodedotjs&logoColor=white" alt="Node 18+"/>
  <img src="https://img.shields.io/badge/tests-262%20passed-brightgreen?style=flat-square" alt="tests 262 passed"/>
  <img src="https://img.shields.io/badge/V1--V8-8%2F8%20pass-16a34a?style=flat-square" alt="V1-V8 8/8 pass"/>
  <img src="https://img.shields.io/badge/full--chip%20signoff-not%20passed-d97706?style=flat-square" alt="full-chip signoff not passed"/>
</p>

<p>
  <a href="#why-osw">Why OSW</a> ·
  <a href="#core-capabilities">Capabilities</a> ·
  <a href="#architecture-and-data-flow">Architecture</a> ·
  <a href="#ui-preview">UI Preview</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#measured-results-and-honest-boundaries">Measured Results</a> ·
  <a href="#documentation">Docs</a> ·
  <a href="#contributing">Contributing</a>
</p>

</div>

> **文件名**：README.en.md（固定，不带版本号）
> **当前版本**：v0.3 · **对应 tag**：`v1.0.0` · **生成日期**：2026-12-26
> **维护方**：Agent · **上游文档**：`README.md`（中文权威）
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：human install / run / contribute (English translation, no new conclusions)
> English translation of `README.md`; the Chinese README is authoritative. This file does not create new conclusions.

---

OSW (OpenSilicon Workstation) compresses "natural-language functional requirement → DRC/LVS-clean, timing-converged GDSII with an IO pad ring on an open PDK" into "one person + one 100% free/open-source toolchain + one browser UI". It does not treat "ran once" as a conclusion: every stage's exit criteria are programmatically decidable, every claim traces along the evidence chain to original reports and artifact digests, reproducibility is judged in layers by R1~R4 and a **measured noise threshold T**, and review, iteration, evidence and interaction all live in one Web workbench.

> **Read the boundary first**: `v1.0.0` is released, but **full-chip signoff is NOT passed** (KLayout DRC 1367 violations all in the pad ring band, Netgen LVS top-level pin matching failed, Magic DRC/Density/Filler/Antenna and KLayout LVS deck exceed stop-loss, Magic-vs-KLayout XOR=89). This boundary was accepted in writing by the owner in D25 and confirmed for release in D26; **we do not claim signoff passed or commercial sign-off equivalence**. Full facts are in [Stage 10 L-7 Retest Record](docs/记录/阶段记录/阶段-10-L-7签核复测记录.md) and the [Closure Summary Report](docs/记录/结项总结报告.md).

**Who it is for**: engineers / research & teaching teams / open-source EDA contributors who want to run a 130/180nm digital chip flow end-to-end on a 100% open-source toolchain with a traceable evidence chain; platform builders who want review, diagnostics, evidence export and UI interaction as one closed loop.

**Who it is not for**: scenarios needing commercial sign-off equivalence, advanced nodes, analog/mixed-signal, a DFT main path, or direct paid tape-out delivery (see "Known issues and boundaries" and "Ruled out" below).

## Why OSW

| Your pain point | How OSW addresses it |
|---|---|
| Open-source EDA tools are scattered; every step is hand-assembled commands | A static DAG (S0~S15 + 5 gates) scheduled by the Orchestrator; Flow, logs, review, iteration and evidence all in one browser workbench |
| "Ran once" but not reproducible | R1~R4 layers + same-condition dual runs + ≥11 equivalent variants to calibrate a measured noise threshold T; uncalibrated T is always `unevaluated`, and "better/worse" is forbidden |
| Conclusions cannot be traced back; unknown origin of numbers | append-only `events` table as the source of truth + content-addressed CAS + three contracts (`RunManifest` / `RunEvent` / `EvidenceBundle`); UI is projection only |
| Commercial EDA is expensive and under NDA | 100% free/open-source toolchain (LibreLane / OpenROAD / Yosys / KLayout / Magic / Netgen / Verilator / iverilog), zero project spend |
| Dare not run LLM-generated RTL/scripts directly | LLM output is treated as untrusted: restricted container sandbox, seccomp, path/command/env allowlists, JSON Schema validation, tool boundary and high-risk HITL gates |
| UI is an "auxiliary page" | UI is a core highlight: 9 core screens + 3 drawers + Cmd-K; the sole core KPI is **decision latency** (how long after a failure until you know what happened, why, and where to click next) |

**Current status**: `v1.0.0` (2026-12-25, annotated tag `0b9e944...` pointing to code commit `ba590a7...`); V1~V8 8/8 pass (stage 8/9 evidence); closure finished (D27); the owner authorized reopening L-7 full-chip signoff on 2026-12-28 (D28), current task card is stage 13 `docs/任务卡/任务卡-阶段13-全芯片签核收口.md` (pending), and the maintenance card remains suspended; full-chip signoff not-passed fact is retained and no signoff pass is claimed. See [`docs/状态.md`](docs/状态.md) and [`docs/记录/结项总结报告.md`](docs/记录/结项总结报告.md). Regression baseline: 262 passed · gate and doc headers 88 passed · smoke 24/24 · license-check pass · frontend build pass.

## Core capabilities

| Capability | Description |
|---|---|
| End-to-end stage orchestration | Default static DAG: `S0 → G1 → S1 → G2 → S2 → S2' → S3 → S4 → G3 → S5 → S5b → G4 → S6 → G5 → S7 → S8 → S9 → S10 → S11 → S12 → S13 → S14 → S15`; 13-state machine, approval binding `(revision_digest, dag_revision, policy_revision)`, upstream changes trigger `ApprovalExpired` / `STALE` cascade; S2'/S5b formal layer explicitly `SKIPPED/not_enabled` by default |
| Event sourcing & three contracts | `RunManifest` (input snapshot and lineage), `RunEvent` (append-only source of truth, monotonic `run_seq`, `last_seq` replay, idempotency keys, intent before result), `EvidenceBundle` (`evidence.json` + self-contained HTML); SQLite(WAL) trigger forbids UPDATE/DELETE |
| Reproducibility & noise discipline | Triple criterion = geometry digest agreement (+ XOR drift check) ∧ unique LVS match ∧ key metrics within T; six-state Criterion Evaluator (`pass` / `fail` / `within_noise` / `waived` / `unevaluated` / `error`); uncalibrated T forbids "better/worse"; GDS sha256 is never used to judge layout equivalence |
| Controlled iteration (FixLoop) | 3 controlled back-edge classes (S9→S5, S10/S11→S6, S2/S3→S1) + budget; a back edge must satisfy "delta outside measured T + allowed class + budget not exhausted + human confirmation"; never auto-triggers within noise |
| Diagnostic engine | L1/L2/L3 diagnosis, suggested actions with second confirmation, 50-line log tail, no regression verdict within noise, transparent T provenance; answers "what happened, likely cause, next step" after a failure |
| Human-in-the-loop Agent | Externalized prompt YAML, JSON Schema output validation, four-layer context budget and trim audit, tool boundary, provider abstraction (Ollama / OpenAI-compatible / explicitly non-LLM fixture), `agent/manual/blocked` degradation when the model is unavailable |
| Security sandbox | Shell-less Docker sandbox commands (non-root, read-only root, default-deny seccomp, path/command/env allowlists, secret env rejection, high-risk HITL); all baselines covered by V6 automated tests |
| Evidence & offline | Four-part conclusion card (claim → basis → verification → boundary), self-contained offline evidence bundle, SHA-256 verification, failed Run exportable but not publishable, `ci-bot` approval visibility, requirement traceability matrix, KLayout server-side real tiles (µm coordinates, no pixel persistence) |
| Full open-source compliance | License allowlist + locked versions/image digests + SBOM/compliance matrix (E3 assertions excluded from deterministic fields) + copyleft source-acquisition ledger; PDK not redistributed |
| UI as core highlight | 9 core screens (Flow / Review / Logs / Layout / Compare / Diagnostics / Traceability / Evidence / Agent) + Artifacts auxiliary screen + 3 drawers + Cmd-K; 16 UI acceptance items + E2E-1~10 + real US-1 path |

## Architecture and data flow

```mermaid
flowchart TB
  subgraph L5["L5 UI · React 18 + TypeScript + Vite"]
    UI["9 core screens + 3 drawers + Cmd-K"]
  end
  subgraph L4["L4 API · FastAPI"]
    API["REST / WS / SSE · last_seq replay"]
  end
  subgraph L3["L3 Control plane · Orchestrator"]
    ORCH["Event-sourced FSM · Criterion Evaluator · Diagnostic engine"]
  end
  subgraph L2["L2 Agent layer"]
    AG["Prompts / contracts / context budget / tool boundary / provider abstraction"]
  end
  subgraph L1["L1 EDA execution layer · restricted container Adapter"]
    EDA["LibreLane 3.0.17 · OSS EDA · sandbox"]
  end
  subgraph L0["L0 Foundation layer"]
    BASE["append-only events · CAS · Manifest · SQLite/PostgreSQL · Docker/volare"]
  end
  UI --> API --> ORCH
  ORCH --> AG --> EDA
  ORCH --> BASE
  EDA --> BASE
```

**One Run's flow**:

```text
Requirement / RTL / TB input
  → RunManifest (snapshot + lineage)
  → S0~S15 static DAG (5 gates: G1~G5)
      L3 Orchestrator scheduling and state transitions
      L2 Agent generation / repair (tool boundary + context budget)
      L1 Adapter executes EDA in a restricted container
  → RunEvent (append-only source of truth: monotonic run_seq / idempotent / intent → result)
  → CAS artifacts (sha256 content-addressed, old versions never overwritten; reruns create a retry_of new Run)
  → Criterion Evaluator (noise T / six states / triple criterion)
  → S15 EvidenceBundle (evidence.json + self-contained index.html)
```

Code-level invariants: `events` is append-only; `run_seq` strictly +1; WS/SSE are projections only; approval binds the triple `(revision_digest, dag_revision, policy_revision)`; `INCONCLUSIVE` / `unevaluated` / `within_noise` / `WAIVED` / `SKIPPED` must never display as pass; any "improvement/degradation" claim must state its position relative to T; E3 assertions never enter hard acceptance criteria or deterministic SBOM fields.

## UI Preview

<p align="center">
  <img src="docs/资源/readme/flow.png" alt="OSW Flow screen: S0~S15 stage DAG, 5 gates, controlled back edges and live status" width="100%"/>
</p>

<p align="center"><sub><b>Flow</b>: S0~S15 stage DAG, 5 gates, controlled back edges and live status (expandable stage details and logs)</sub></p>

| Review: structured annotations paired with @agent responses | Evidence: four-part conclusion cards and S/R badges |
|---|---|
| <img src="docs/资源/readme/review.png" alt="Review screen: annotations, @agent directive pairing and review decisions" width="100%"/><br/><sub>Structured annotations, `@agent` directives paired with Agent responses, gate review decisions</sub> | <img src="docs/资源/readme/evidence.png" alt="Evidence screen: four-part conclusion card, self-evidence S0 and reproducibility R1 badges" width="100%"/><br/><sub>Four-part conclusion cards, S0 self-evidence / R1 reproducibility badges, offline evidence bundle export</sub> |

| Compare: noise band and verdict (within_noise / unevaluated) | Diagnostics: noise-aware conclusion, likely causes and next actions |
|---|---|
| <img src="docs/资源/readme/compare.png" alt="Compare screen: baseline/current/delta and noise band T position" width="100%"/><br/><sub>baseline / current / delta and position relative to noise band T; deltas within T shown grey, no better/worse when T is uncalibrated</sub> | <img src="docs/资源/readme/diagnostics.png" alt="Diagnostics screen: noise conclusion, failure causes and repair suggestions, log tail" width="100%"/><br/><sub>Noise conclusion, probability-weighted causes, suggested actions and log tail; T provenance traceable</sub> |

| Traceability: bidirectional requirement—test—evidence tracking | Logs: append-only event stream and last_seq gap-fill |
|---|---|
| <img src="docs/资源/readme/traceability.png" alt="Traceability screen: requirements/tests/traceability edges and bidirectional broken links" width="100%"/><br/><sub>Requirements / tests / traceability edges and bidirectional broken-link checks, CSV export</sub> | <img src="docs/资源/readme/logs.png" alt="Logs screen: event sequence, level filter and reconnect gap-fill" width="100%"/><br/><sub>append-only event stream, level filter, reconnect gap-fill by `last_seq`</sub> |

<p align="center">
  <img src="docs/资源/readme/command-palette.png" alt="⌘K command palette: quick screen switching and refreshing the current Run" width="72%"/>
</p>

<p align="center"><sub>⌘K command palette: global quick screen switching and projection refresh</sub></p>

> Screenshots come from local demo runs (US-1 path `ui-fixture` and M2 evidence run `m2-evidence-001`) to illustrate interaction and data visualization; `ui-fixture` stages are not LLM/EDA signoff evidence. The UI uses a dark default theme; code and styles are in `web/frontend/`.

## Quick Start

**Requirements**: Python 3.11+ (CI uses 3.13) · Node.js 18+ (CI uses 20) · real EDA / full-chip flow needs Docker and a locked PDK (`python -m ci.fetch_pdk --pdk-root pdk`). Pure tests, doc checks and UI fixture demos do not need Docker.

```bash
# 1. Install (recommended: .venv at repository root)
python3.11 -m venv .venv
.venv/bin/python -m pip install --constraint requirements.lock.txt -e '.[test]'

# 2. Build the frontend
npm --prefix web/frontend ci
npm --prefix web/frontend run build

# 3. Start the local backend (also mounts built web/frontend/dist at /)
OSW_EVENTS_DB=runs/events.sqlite3 OSW_EVIDENCE_DIR=evidence/exports \
  .venv/bin/python -m uvicorn web.backend.app:app --reload --port 8000
# Open http://127.0.0.1:8000

# Or one-click Docker deployment (auto build, no manual build step)
docker compose -f deploy/docker-compose.yml up -d osw
```

**Run a minimal verification** (the following assume `.venv` is activated):

```bash
python -m pip install pytest
python -m pytest tests/ -q
python tests/smoke_bootstrap.py
python -m pytest tests/test_stage_review_gate.py -q
```

```text
# Expected result (measured 2026-12-27)
262 passed, 1 warning
[smoke] PASS startup skeleton complete, evidence non-empty
88 passed
```

> `docker compose -f deploy/docker-compose.yml up -d osw` has been measured with `/health` returning 200 (see `evidence/m3/compose-smoke.json`). Real EDA flow commands are below in "Workflow and common commands".

## Workflow and common commands

### 1) Restore state and stage closeout (human–Agent entry points)

| Purpose | Command |
|---|---|
| Restore state and start work | `/start` |
| Stage closeout | `/end` |

`/start` reads `docs/状态.md` → `CODEBUDDY.md` → current task card (only sections named in card §0), restates them and starts work; `/end` is the sole closeout entry: rerun verification → create/check tag → refresh docs → archive task card → output an eight-section acceptance report. The current task card is stage 13 `docs/任务卡/任务卡-阶段13-全芯片签核收口.md` (L-7 reopened under D28); maintenance card `docs/任务卡/任务卡-阶段12-维护.md` remains suspended and only handles reproduced defects, document factual inconsistencies, and security/credential risks.

### 2) Real-environment self-proving and reproduction (M0/M3/M4)

```bash
# Pull and verify the Sky130A PDK
.venv/bin/python -m ci.fetch_pdk --pdk-root pdk

# Same-condition real dual run + evidence (R2 reproducibility)
OSW_THREADS=4 .venv/bin/python -m ci.run_daily_r2 --base daily --pdk-root pdk --threads 4

# Environment drift check & reproducibility verdict (implemented in M0)
OSW_THREADS=4 .venv/bin/osw doctor runs/m0/m0-pass-r1/run_manifest.json --pdk-root pdk --threads 4
OSW_THREADS=4 .venv/bin/osw reproduce m0-pass-r1 --pdk-root pdk --threads 4

# Real 11 equivalent-variant noise calibration (T calibration)
.venv/bin/python -m ci.run_noise_calibration --workers 2 --threads 2
.venv/bin/python -m ci.run_noise_calibration --pdk ihp_sg13g2 --workers 2 --threads 2
```

### 3) RTL coverage and evidence generation

```bash
# RTL coverage (locked container Verilator line/expr/branch/toggle + injected FSM monitor)
.venv/bin/python -m ci.run_rtl_coverage --output evidence/stage7/rtl-coverage/uart_apb.json

# Business Python line/branch coverage (engineering observation only, not V1 evidence)
.venv/bin/python -m ci.run_coverage --output evidence/stage6/coverage.json

# M1/M2/M3/M4 evidence generation
.venv/bin/python -m ci.run_m1_evidence
.venv/bin/python -m ci.run_m2_evidence
.venv/bin/python -m ci.run_m3_evidence
.venv/bin/python -m ci.run_m4_evidence
```

### 4) Real API full flow and full-chip signoff

```bash
# Real API full flow: real S0/S1 + simulation + RTL coverage + LibreLane + GDS/evidence
# Key discipline: .env is filled by the owner (gitignored, 600); Agent never prints/echoes it; code does not read .env
set -a; source .env; set +a; .venv/bin/python -m ci.run_full_flow

# Sky130A pad ring full-chip / IHP SG13G2 full-chip / second connectivity LVS
.venv/bin/python -m ci.run_sky130_fullchip
.venv/bin/python -m ci.run_ihp_fullchip
.venv/bin/python -m ci.run_alt_lvs

# V1~V8 honest per-item verdict
.venv/bin/python -m ci.v_checks --evidence-dir evidence/stage8 \
  --ui-audit evidence/m3/ui-audit.json --traceability evidence/m3/traceability.json \
  --output evidence/stage8/v-checks.json

# Stage 10 L-7 bounded-budget retest (bounded / stop-loss)
.venv/bin/python -m ci.run_fullchip_premise --timeout 60
```

### 5) UI evidence, E2E and acceptance

```bash
.venv/bin/python -m ci.run_e2e --output evidence/stage9/e2e-report.json
.venv/bin/python -m ci.ui_audit --e2e-report evidence/stage9/e2e-report.json --output evidence/stage9/ui-audit.json
```

### 6) Quick command reference (unit tests / gates / doc checks)

| Purpose | Command |
|---|---|
| Install test dependency | `python -m pip install pytest` |
| Run all tests (baseline 262 passed) | `python -m pytest tests/ -q` |
| Run a single test file | `python -m pytest tests/test_doc_headers.py -q` |
| Run a single test case | `python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q` |
| Smoke / startup skeleton doc check | `python tests/smoke_bootstrap.py` |
| Run review gate | `python -m pytest tests/test_stage_review_gate.py -q` |
| Install locked deps (including test) | `python -m pip install --constraint requirements.lock.txt -e '.[test]'` |
| License / version-lock check | `python -m ci.license_check --json` |
| CLI module entry points | `python -m osw.cli doctor ...` / `python -m osw.cli reproduce ...` (`osw` after install) |
| Frontend dev / preview | `npm --prefix web/frontend run dev` / `npm --prefix web/frontend run preview` |
| Frontend production build (incl. `tsc --noEmit`) | `npm --prefix web/frontend run build` |

> The frontend has no standalone lint script; `run build` runs `tsc --noEmit` type checking before the Vite build. Common commands must be byte-identical across `CODEBUDDY.md` / `README.md` / `CONTRIBUTING.md` (checked by `tests/test_stage_review_gate.py`).

<details>
<summary><b>More commands: evidence, SBOM, offline bundle, dual PDK and deployment</b></summary>

```bash
.venv/bin/python -m ci.sbom
.venv/bin/python -m ci.offline_bundle verify <bundle_dir>
.venv/bin/python -m ci.offline_bundle pack <bundle_dir> --output <zip>
.venv/bin/python -m ci.compose_smoke
.venv/bin/python -m ci.run_spm_3pdk --threads 2
.venv/bin/python -m ci.run_spm_noise_calibration --workers 2 --threads 2
.venv/bin/python -m ci.evaluate_local_llm --provider ollama --output evidence/m1/local-llm-eval-ollama.json
.venv/bin/python -m ci.evaluate_formal --output evidence/m1/kepler-formal-eval.json
```

- Offline evidence bundle: `evidence.json` + self-contained `index.html`, openable offline and SHA-256 verifiable; a failed Run is exportable but must not be published.
- `.env` is only for explicit environment injection (`OSW_LLM_API_KEY` / `OSW_LLM_BASE_URL` / optional `OSW_LLM_MODEL`); keys never enter the repository / logs / reports.
- `npm --prefix web/frontend ci` uses the lockfile; Node 20 environment is in `.github/workflows/pr-smoke.yml`.

</details>

## Measured results and honest boundaries

| Dimension | Measured result | Boundary / evidence |
|---|---|---|
| Anchor demo `uart_apb` × SKY130A | DRC=0, Netgen LVS MATCH, STA converged, R2 dual-run consistent | Core flow (no pad ring / full-chip signoff); see `docs/记录/验收报告/阶段-1-v0.1.0-m0-2026-12-20.md` |
| RTL coverage (stage 7/8 evidence) | line 92.59% / branch 90.0% / condition 92.86% / combined 91.36% (≥90% pass); toggle 33.19%, FSM state 100% / transition 80% | `evidence/stage7/rtl-coverage/uart_apb.json`; toggle/FSM gaps honestly retained |
| Noise threshold T (≥11 equivalent variants) | Sky130A×uart_apb, Sky130A×spm, IHP×uart_apb measured T=[0,0] | IHP×spm uncalibrated (V9 IHP pairing `unevaluated`); `evidence/m3/noise-profile.json`, `evidence/stage6/noise-profile-ihp_sg13g2.json` |
| V1~V8 acceptance | **8/8 pass** (stage 8/9 evidence) | V3/V4/V5/V7 reuse real M3/stage 6 evidence with sources recorded in v-checks; `evidence/stage8/v-checks.json`, `evidence/stage9/v-checks.json` |
| V9 spm × 3 PDK | SKY130A/IHP SG13G2 real pass; GF180MCU not obtained + reason | `evidence/m4/spm-3pdk.json` |
| V10 community goals | External contributors and 3 external trial users 0/3 not obtained + reason (D21 supplementary, non-blocking) | `evidence/m4/v10-community.json`, `evidence/stage7/external-trials.json` |
| UI / US-1 | Playwright 19 passed (E2E-1~10 + US-1 quality + US-2~8); ui-audit 16/16; first interactive 102ms, failure decision latency 109ms (measured in test environment) | `evidence/stage9/e2e-report.json`, `evidence/stage9/ui-audit.json`, `evidence/stage9/ui-browser-metrics.json`; `axe-core` not obtained |
| Real full-flow run | Real API (`deepseek-flash`) S0/S1 + simulation + RTL coverage + LibreLane Classic → GDS/evidence | `evidence/stage8/fullflow/evidence.json`; external API is not local zero-egress (D20/D21) |
| full-chip signoff | **NOT passed / not closed** (see below) | `docs/记录/阶段记录/阶段-10-L-7签核复测记录.md`, `evidence/stage10/` |

### Known issues and boundaries (must be retained in the release statement)

- **full-chip signoff NOT passed**: KLayout DRC 1367 violations (all in the pad ring band, 0 in core; 1279 wide/huge-metal spacing rules), Netgen LVS top-level pin matching failed (layout 81 pin vs source 83 port, missing VDD/VSS, 65 pin mismatch), Magic DRC/Density/Filler/Antenna and KLayout LVS deck still exceed stop-loss, Magic-vs-KLayout XOR=89 (nonzero), stage 8 retains max slew 29 / max cap 16 violations, seal ring only a 100×100µm sample not merged into the full-chip GDS.
- **Other leftovers / not obtained** (see [`docs/状态.md`](docs/状态.md) §8 ledger, all retained): local zero-egress LLM gap (real evaluation via owner's API; no local 7B+ offline model), GF180MCU PDK not obtained, IHP×spm NoiseProfile uncalibrated, V10 external contribution/trials 0/3, `axe-core` not obtained (replaced by browser WCAG automatic checks and labeled), kepler-formal not installed (S2'/S5b explicitly `SKIPPED/not_enabled`). L-1 (remote `pr-smoke` run, run `52320875274` success) and L-6 (completed `demo/uart_apb/spec.md` and reran full flow pass) were resolved in the 2026-12-28 maintenance batch.
- **Ruled out (before v1.0)**: advanced nodes (130/180nm primary), commercial sign-off equivalence / commercial LEC / commercial tool integration, analog and mixed-signal, DFT main path (experimental extension point only), LLM functional-correctness guarantee, byte-level GDS reproducibility promise, multi-user and permissions, mobile adaptation, distributed scheduling, cross-version byte-identical promise.
- **Data flow**: real API evaluation uses the owner's OpenAI-compatible endpoint (currently `deepseek-flash`); design data leaves the machine, cost is borne by the owner and confirmed per run; local default spend is zero.
- The four "free" claims are separate: toolchain zero cost / zero NDA; PDK freely obtainable (IHP-Open-PDK Apache-2.0 with attribution); local LLM zero cost and zero egress (currently a gap); **tape-out channels are not free** (Tiny Tapeout €70/tile; IHP Open-Silicon MPW is a low-cost channel). Users must verify area minimums, batch deadlines and commercial terms themselves; we do not write "guaranteed tape-out ready".

## Project structure

| Path | Role |
|---|---|
| `orchestrator/` | Event-sourced FSM (16 commands / 13 states), static DAG, three contracts, approvals and recovery, noise and Criterion Evaluator, diagnostic engine, formal layer projection |
| `agents/` | Externalized prompt YAML, JSON Schema, four-layer context budget, tool boundary, provider abstraction (Ollama / OpenAI-compatible / fixture), invocation audit |
| `adapters/` | Adapter lifecycle and `adapter.yaml` loading, three-valued exit-criteria expression, LibreLane 3.0.17 container adapter, shell-less Docker sandbox, PDKAdapter |
| `osw/` | CLI (`osw doctor` / `osw reproduce`), environment drift, R1~R4 reproducibility verdict, degradation policy |
| `ci/` | Evidence generation, noise calibration, RTL/business coverage, V1~V8 verdict, SBOM/offline bundle/compose smoke, E2E/UI audit, full-flow/full-chip/dual-PDK scripts |
| `web/backend/` | FastAPI app and read-only projections (Flow / Logs / Artifacts / Review / Agent / Compare / Diagnostics / Layout / Traceability / Evidence) + WS/SSE |
| `web/frontend/` | React 18 + strict TypeScript + Vite: 9 core screens + 3 drawers + Cmd-K; Playwright E2E |
| `pdk_configs/` / `demo/` | SKY130A / IHP SG13G2 config and deck inventory; anchor `uart_apb` and second demo `spm`, chip configs |
| `deploy/` | docker-compose / Dockerfile, seccomp, copyleft source-acquisition ledger, offline evidence bundle |
| `docs/` | Documentation navigation (`docs/README.md`), requirements transcription, decision ledger, design doc, execution manual, status, acceptance reports, proposals, contribution templates, community materials, `docs/资源/readme/` screenshots |
| `tests/` | Contracts / FSM / Adapter / sandbox / projection / noise / coverage / doc headers / review gate, 262 tests |

## Documentation

| Question | Entry point |
|---|---|
| Where are we, what's next, leftovers | [`docs/状态.md`](docs/状态.md) |
| What do I want, what's decided | [`docs/参考/原始需求.md`](docs/参考/原始需求.md) |
| Why this way, cost, when to overturn | [`docs/决策台账.md`](docs/决策台账.md) (D1~D27) |
| What the system looks like and why | [`docs/设计方案.md`](docs/设计方案.md) |
| How to work, red lines, DoD, acceptance template | [`docs/执行手册.md`](docs/执行手册.md) |
| Closure summary and maintenance mode | [`docs/记录/结项总结报告.md`](docs/记录/结项总结报告.md) · [`docs/记录/功能总览.md`](docs/记录/功能总览.md) |
| Stage acceptance reports and index | [`docs/记录/验收报告/README.md`](docs/记录/验收报告/README.md) · [`Stage 11 report`](docs/记录/验收报告/阶段-11-v1.0.0-2026-12-25.md) |
| Full-chip retest and boundary | [`docs/记录/阶段记录/阶段-10-L-7签核复测记录.md`](docs/记录/阶段记录/阶段-10-L-7签核复测记录.md) |
| Transferable principles / chronological facts | [`docs/记录/经验固化.md`](docs/记录/经验固化.md) · [`docs/记录/开发日志.md`](docs/记录/开发日志.md) |
| What each tag delivered | [`CHANGELOG.md`](CHANGELOG.md) |
| Doc version ↔ tag | [`docs/文档维护日志.md`](docs/文档维护日志.md) |
| License / compliance ledger | [`docs/许可证台账.md`](docs/许可证台账.md) · [`deploy/copyleft_sources.yaml`](deploy/copyleft_sources.yaml) |
| Rules for working in this repo | [`CODEBUDDY.md`](CODEBUDDY.md) |
| Contributing / RFC | [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`docs/提案/`](docs/提案/README.md) |

<details>
<summary><b>FAQ</b></summary>

**What can I run without Docker?**
Doc checks, pure Python tests, frontend build and UI fixture demos work; real EDA / LibreLane / full-chip flow requires Docker and a locked PDK (`python -m ci.fetch_pdk --pdk-root pdk`).

**Why do README screenshots show `ui-fixture` / "not EDA/LLM signoff"?**
From stage 9, UI Run creation/execution/approval calls use an explicitly labeled `ui-fixture` stage executor to verify the full interaction and evidence chain without EDA/API; real EDA and real API evidence come from `ci.run_full_flow`, `ci.run_sky130_fullchip` and `evidence/stage8/`, without mixing scopes.

**Why release v1.0.0 when full-chip is not passed?**
By D22 the release gate is "UI optimization meets acceptance + full-chip signoff has a real result or the owner accepts the boundary in writing". After stage 10 D24 bounded retest produced real boundaries and root-cause classification, the owner accepted the current L-7 boundary in writing in D25 (not claiming signoff passed), and D26 confirmed adding the `v1.0.0` tag; facts and re-evaluation signals remain in [`docs/状态.md`](docs/状态.md) §8 (L-7).

**What about local zero-egress LLM?**
The machine's 8GB VRAM cannot host a non-quantized 7B model; real evaluation currently uses the owner's OpenAI-compatible API (`deepseek-flash`) with data destination honestly labeled; local zero-egress is a registered gap, with evaluation to resume under D20/D21 when a 7B+ offline model is available.

**Where is the evidence and how do I recompute?**
`evidence/` stores structured JSON and reports by stage; `osw reproduce` can recompute an M0 Run from its `RunManifest`; each conclusion card drills down through `evidence.json` to event `run_seq` / file / digest.

**How do I run only one test case?**
See "Quick command reference" above: `python -m pytest tests/test_doc_headers.py::test_command_boundaries_not_deleted -q`.

</details>

## Contributing

Contributions via GitHub Issues / Pull Request are welcome (`origin`: `https://github.com/tochikoma777/opensilicon-workstation.git`):

- **Issue reports**: include environment info (OS / Python / Node / Docker / PDK / provider), reproduction command, expected vs actual result; for run data include run_id or an error summary, never paste keys / `.env` values.
- **Submitting a PR**: read [`CONTRIBUTING.md`](CONTRIBUTING.md), [`CODEBUDDY.md`](CODEBUDDY.md) and [`docs/执行手册.md`](docs/执行手册.md) §4 red lines first; `git add` by explicit path, one commit per change class; doc changes must preserve the eight header elements and sync the maintenance log.
- **Good starting points**: doc errata, test additions, new adapter / PDK / demo (templates in `docs/贡献模板/`), Agent prompt improvements (A/B comparison welcome), UI readability and accessibility improvements, noise cases and error pattern library.
- **Architecture / state machine / Adapter spec / Agent interface / noise method changes**: go through the [`docs/提案/`](docs/提案/README.md) template first (motivation, evidence level, compatibility impact, acceptance-script changes).
- **Red lines**: never fabricate commands / versions / numbers / metrics; never forge DRC=0 / LVS MATCH / signoff conclusions; never delete failure records / leftovers / test cases; never lower thresholds; never move / re-issue published tags; keys never enter the repository / logs / reports; never run `git clean -fd`.

---

[Apache-2.0](LICENSE) · The project body is Apache-2.0; 4 copyleft load-bearing components inside the container (OpenSTA, KLayout, iverilog, Verilator) are invoked as separate processes/containers forming an aggregate, with source-acquisition methods in `deploy/`; PDK is not redistributed (engineering-practice statement, not legal advice).

Thanks to LibreLane, OpenROAD, OpenSTA, Yosys, KLayout, Magic, Netgen, Verilator, iverilog, SkyWater SKY130 PDK, IHP-Open-PDK, and FastAPI, React, Vite, TypeScript, Playwright, pytest and other open-source projects; each component follows its own license (see [`docs/许可证台账.md`](docs/许可证台账.md)).

<p align="center"><sub>OpenSilicon Workstation · Evidence-first · Reproducible · Auditable</sub></p>
