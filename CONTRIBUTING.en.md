# Contributing Guide

> **文件名**：CONTRIBUTING.en.md（固定，不带版本号）
> **当前版本**：v0.1 · **对应 tag**：`v0.5.0-m4` · **生成日期**：2026-12-22
> **维护方**：Agent · **上游文档**：`CONTRIBUTING.md`（中文权威）
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：how to contribute / submission rules (English translation, no new conclusions)
> English translation of `CONTRIBUTING.md`; the Chinese version is authoritative. This file does not create new conclusions.

## Environment and dependencies

- Toolchain: 100% free/open source; project itself Apache-2.0.
- Local dependencies: Python 3.13 + `requirements.lock.txt`; Node 18+ for frontend build; Docker; locked Sky130A PDK (`python -m ci.fetch_pdk --pdk-root pdk`).
- LLM is optional; local open weights + vLLM/Ollama is the zero-cost/zero-egress path; commercial APIs are user-paid and must disclose data destination; secrets are read only from environment variables and never committed or logged.
- Version locks: LibreLane image `sha256:167734...`, PDK volare `8afc834...`; see `docs/licenses.md`.

## Run and test

```bash
python -m pytest tests/ -q
python tests/smoke_bootstrap.py
python -m ci.license_check --json
python -m ci.run_e2e
```

See `README.md` / `README.en.md` for the full command list.

## Gate rules

- All tests green + non-empty real-run evidence (not unit-test substitution); failures are kept, never fabricated.
- Estimates and measurements are listed separately; mark speculation as "推演"; write "not obtained + reason" when something is missing; E3 assertions do not enter hard acceptance criteria or SBOM deterministic fields.
- Any "improvement/regression" claim must state its position relative to measured noise threshold T; no better/worse claim when T is uncalibrated.
- `license-check` whitelist + SBOM per release; M-level dependencies require license whitelist + no manual build after `docker compose up` + independent CI smoke test.
- LLM-generated code is untrusted; sandbox and tool boundaries are mandatory baseline tested by V6.
- v1.0 requires V1~V8 all green + 3 external trial users completing US-1.

## Submission rules

- One commit per class of change; explicit `git add <path>` (no `git add -A`); never `git clean -fd`; archived cards move via `git mv` to `tmp/`, never delete.
- Tags only by owner-triggered `/end` on code milestones; pure documentation refreshes do not tag; published tags are never moved or re-tagged.
- Code/config/CLI output/field names in English; explanatory docs in Chinese; doc filenames have no version suffix, version lives in doc header.
- Architecture/state machine/adapter spec/agent interface/noise method changes go through `docs/rfcs/` with motivation, evidence level, compatibility impact and acceptance-script changes.

## Contribution paths

| Type | Contract / entry | Barrier |
|---|---|---|
| New EDA tool | `adapters/<tool>/adapter.yaml` + parser + progress_anchors tests | Medium |
| New PDK | `pdk_configs/` + PDKAdapter + `signoff_deck_inventory()` | High |
| Agent prompt | `agents/prompts/*.yaml` + optional A/B data | Low |
| New demo | `demo/<name>/` (spec + RTL + testbench) | Low |
| UI translation / noise cases | docs and knowledge base | Low |

Templates: `.github/PULL_REQUEST_TEMPLATE.md`, `docs/contribution-templates/{new-adapter,new-pdk,new-demo}.md`, `docs/rfcs/0000-template.md`. All contributions must be honest: never fabricate results, external users, or approvals.
