"""Evidence screen projection, offline package export and traceability matrix."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import io
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from ci.offline_bundle import build_offline_package, verify_evidence_bundle
from orchestrator.contracts import (
    build_checksum_manifest,
    canonical_json_bytes,
    validate_self_contained_html,
)
from orchestrator.engine import Orchestrator
from orchestrator.event_store import EventStore
from orchestrator.states import StageStatus

from web.backend.projection import RunNotFoundError, artifacts_projection, flow_projection, review_projection


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _sha256_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _event_claims(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    for event in events:
        kind = event["type"]
        payload = event["payload"]
        node_id = event.get("node_id")
        ref = {
            "run_seq": event["run_seq"],
            "event_id": event["event_id"],
            "type": kind,
            "node_id": node_id,
        }
        if kind == "StageExecutionResult":
            status = payload.get("status")
            result = payload.get("result")
            result = result if isinstance(result, Mapping) else {}
            metrics = result.get("metrics") if isinstance(result.get("metrics"), Mapping) else {}
            passed = status == "SUCCEEDED"
            claims.append(
                {
                    "id": f"claim-stage-{node_id}-{event['run_seq']}",
                    "statement": f"阶段 {node_id} 执行结果为 {status}",
                    "basis": f"manifest_digest={payload.get('manifest_digest', '—')}；输入证据见 Run manifest",
                    "verification": (
                        f"事件 run_seq={event['run_seq']}；metrics="
                        + json.dumps(metrics, ensure_ascii=False, sort_keys=True)
                        if metrics
                        else f"事件 run_seq={event['run_seq']}；无指标"
                    ),
                    "boundary": (
                        "状态为 SUCCEEDED 仅表示阶段执行成功，不等价于 V1~V8 全绿或 signoff 通过"
                        if passed
                        else f"阶段状态 {status} 不得聚合为通过；失败保留并可导出"
                    ),
                    "evidence_refs": [ref],
                    "status": status,
                }
            )
        elif kind in ("ApprovalGranted", "ReviewSubmitted", "ApprovalExpired"):
            actor = event.get("actor", "unknown")
            gate = payload.get("gate") or node_id
            decision = payload.get("decision", kind)
            claims.append(
                {
                    "id": f"claim-review-{gate}-{event['run_seq']}",
                    "statement": f"闸门 {gate} 审查事件 {kind}（decision={decision}）",
                    "basis": (
                        f"revision_digest={payload.get('revision_digest', '—')}；"
                        f"dag_revision={payload.get('dag_revision', '—')}；"
                        f"policy_revision={payload.get('policy_revision', '—')}"
                    ),
                    "verification": f"actor={actor}；事件 run_seq={event['run_seq']}",
                    "boundary": (
                        "actor=ci-bot 为 CI 自动批准，已在证据中可见；旧批准随上游变化失效"
                        if actor == "ci-bot"
                        else "批准绑定 revision_digest/dag_revision/policy_revision；变化即失效"
                    ),
                    "evidence_refs": [ref],
                    "actor": actor,
                    "status": kind,
                }
            )
        elif kind == "CriterionEvaluated":
            result = payload.get("result") or payload.get("criterion_result")
            metric = payload.get("metric") or payload.get("name")
            if result in ("pass",):
                boundary = "criterion=pass 仅对声明表达式成立，不聚合为非 pass 项"
            elif result in ("within_noise", "waived", "unevaluated", "inconclusive", "SKIPPED"):
                boundary = f"criterion={result} 不得显示为通过；需保留原因或 Waiver"
            else:
                boundary = f"criterion={result} 不得聚合为通过"
            claims.append(
                {
                    "id": f"claim-criterion-{metric}-{event['run_seq']}",
                    "statement": f"判据 {metric} 结果 {result}",
                    "basis": f"expression={payload.get('expression', '—')}；noise_profile={payload.get('noise_profile_ref', '—')}",
                    "verification": f"事件 run_seq={event['run_seq']}；payload_hash={event['payload_hash']}",
                    "boundary": boundary,
                    "evidence_refs": [ref],
                    "status": result,
                }
            )
        elif kind in ("DiagnosisCompleted", "NoiseSuppressed", "BackEdgeTriggered", "FixLoopIterationStarted"):
            claims.append(
                {
                    "id": f"claim-{kind.lower()}-{event['run_seq']}",
                    "statement": f"过程事件 {kind}",
                    "basis": f"node={node_id}；payload_hash={event['payload_hash']}",
                    "verification": f"事件 run_seq={event['run_seq']}；actor={event['actor']}",
                    "boundary": "过程事件只作事实记录，不构成通过声明",
                    "evidence_refs": [ref],
                    "status": kind,
                }
            )
        elif kind == "EvidenceBundleExported":
            nested = payload.get("evidence") if isinstance(payload.get("evidence"), Mapping) else payload
            claims.append(
                {
                    "id": f"claim-evidence-export-{event['run_seq']}",
                    "statement": "已导出证据包事件",
                    "basis": f"uri={nested.get('uri', payload.get('uri', '—'))}",
                    "verification": f"事件 run_seq={event['run_seq']}；payload_hash={event['payload_hash']}",
                    "boundary": "证据包仅记录事实与结论边界，不把未通过项变绿",
                    "evidence_refs": [ref],
                    "status": "exported",
                }
            )
    return claims


def _extract_sr_levels(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    self_level = None
    repro_level = None
    source = None
    for event in reversed(events):
        payload = event["payload"]
        result = payload.get("result") if isinstance(payload.get("result"), Mapping) else payload
        candidate_s = result.get("self_evidence_level")
        candidate_r = result.get("reproducibility_level")
        if candidate_s or candidate_r:
            self_level = self_level or candidate_s
            repro_level = repro_level or candidate_r
            source = f"run_seq={event['run_seq']} type={event['type']}"
            break
    return {
        "self_evidence_level": self_level,
        "reproducibility_level": repro_level,
        "display": {
            "S": self_level or "—",
            "R": repro_level or "—",
        },
        "source": source,
        "note": (
            "S/R 双徽标来自事件记录；未记录时显示 — 与原因，禁止默认填充"
            if self_level and repro_level
            else "未获得 + 原因：事件中未记录 self_evidence_level / reproducibility_level"
        ),
        "replayable_vs_bit_reproducible": {
            "replayable": "R1/R2/R3 分层判定，以事件回放与 manifest 复算",
            "bit_reproducible": "R4 仅观测 GDS sha256 达成率，不承诺字节级可复现",
        },
        "four_equivalence_layers": [
            "字节等价（sha256，仅观测）",
            "几何一致性（geometry_digest / XOR 漂移检查）",
            "连通性等价（LVS MATCH 唯一判据）",
            "功能/时序等价（按噪声 T 判定）",
        ],
        "triple_criterion": "几何摘要一致（+ XOR 漂移检查） ∧ LVS 唯一匹配 ∧ 关键指标在 T 内",
    }


def evidence_projection(store: EventStore, run_id: str) -> dict[str, Any]:
    events = store.list_events(run_id, 0)
    if not events:
        raise RunNotFoundError(run_id)
    state = Orchestrator(store).replay(run_id)
    flow = flow_projection(store, run_id)
    artifacts = artifacts_projection(store, run_id)
    review = review_projection(store, run_id)
    claims = _event_claims(events)
    sr = _extract_sr_levels(events)
    ci_bot = [
        {
            "gate": item.get("gate"),
            "decision": item.get("decision"),
            "actor": "ci-bot",
            "run_seq": item.get("run_seq"),
            "ts": item.get("ts"),
            "visible": True,
            "label": "CI 自动批准 (ci-bot)",
        }
        for item in review.get("reviews", [])
        if item.get("actor") == "ci-bot"
    ]
    artifacts_list = artifacts["artifacts"]
    sha_manifest = [
        {
            "uri": item.get("uri"),
            "sha256": item.get("sha256"),
            "kind": item.get("kind"),
            "geometry_digest": item.get("geometry_digest"),
        }
        for item in artifacts_list
        if item.get("sha256")
    ]
    blockers: list[str] = []
    for node in flow["nodes"]:
        if node["status"] in (
            StageStatus.FAILED.value,
            StageStatus.BLOCKED.value,
            StageStatus.INCONCLUSIVE.value,
        ):
            blockers.append(f"节点 {node['id']} 状态 {node['status']}")
    non_pass_criteria = [
        criterion
        for criterion in state.criteria
        if criterion.get("result") not in ("pass",)
    ]
    for criterion in non_pass_criteria:
        blockers.append(
            f"criterion {criterion.get('metric', criterion.get('name', '—'))} 结果 {criterion.get('result')}"
        )
    if not state.complete_succeeded:
        blockers.append("Run 尚未完成全部阶段（或存在未完成/失败节点）")
    blockers.append("未获得 V1~V8 全部程序化判定证据前禁止发布")
    if not sr["self_evidence_level"] or not sr["reproducibility_level"]:
        blockers.append("未获得 S/R 等级记录")
    publishable = False
    return {
        "run_id": run_id,
        "latest_seq": state.last_seq,
        "manifest_digest": state.manifest_digest,
        "binding": state.binding,
        "claims": claims,
        "cards": claims,
        "badges": sr,
        "sha256_manifest": sha_manifest,
        "artifact_count": len(artifacts_list),
        "checksum_manifest_entries": len(sha_manifest),
        "ci_bot_approvals": ci_bot,
        "actor_ci_bot_visible": bool(ci_bot),
        "failed_run_exportable": True,
        "export_allowed": True,
        "publishable": publishable,
        "publish_blockers": blockers,
        "publish_rule": "失败 Run 可导出证据包，但不得发布；V1~V8 非全绿/存在未通过项只阻断发布",
        "ui_is_truth": False,
        "truth_source": "append-only events table",
        "note": "UI 只投影证据与结论边界，不产出真值；数值真值在 evidence.json / 原始报告",
    }


def _render_evidence_html(projection: Mapping[str, Any]) -> str:
    cards_html = "".join(
        "<article class=\"card\"><h3>{}</h3><dl>"
        "<dt>声明</dt><dd>{}</dd><dt>依据</dt><dd>{}</dd>"
        "<dt>验证</dt><dd>{}</dd><dt>边界</dt><dd>{}</dd>"
        "<dt>证据引用</dt><dd><code>{}</code></dd></dl></article>".format(
            escape(str(item.get("id", ""))),
            escape(str(item.get("statement", ""))),
            escape(str(item.get("basis", ""))),
            escape(str(item.get("verification", ""))),
            escape(str(item.get("boundary", ""))),
            escape(json.dumps(item.get("evidence_refs", []), ensure_ascii=False)),
        )
        for item in projection.get("claims", [])
    )
    manifest_html = "".join(
        f"<li><code>{escape(str(item.get('sha256')))}</code> {escape(str(item.get('uri')))}</li>"
        for item in projection.get("sha256_manifest", [])
    )
    blockers_html = "".join(
        f"<li>{escape(str(item))}</li>" for item in projection.get("publish_blockers", [])
    )
    ci_bot_html = "".join(
        f"<li>{escape(str(item.get('label')))} · gate={escape(str(item.get('gate')))} · seq={item.get('run_seq')}</li>"
        for item in projection.get("ci_bot_approvals", [])
    )
    badges = projection.get("badges", {})
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>OSW Evidence · {escape(str(projection.get("run_id")))}</title>
<style>
body {{ margin: 0; padding: 2rem; background: #0b1120; color: #e5e7eb; font-family: system-ui, sans-serif; }}
main {{ max-width: 1100px; margin: 0 auto; }}
section {{ border: 1px solid #334155; border-radius: 8px; padding: 1rem; margin: 1rem 0; }}
.card {{ border-top: 1px solid #334155; padding-top: 0.75rem; }}
.badge {{ display: inline-block; border: 1px solid #60a5fa; border-radius: 999px; padding: 0.2rem 0.6rem; margin-right: 0.4rem; }}
code {{ overflow-wrap: anywhere; }}
</style>
</head>
<body>
<main>
<h1>OpenSilicon Workstation Evidence</h1>
<section>
<span class="badge">S: {escape(str(badges.get("display", {}).get("S", "—")))}</span>
<span class="badge">R: {escape(str(badges.get("display", {}).get("R", "—")))}</span>
<p>Run: <code>{escape(str(projection.get("run_id")))}</code></p>
<p>manifest_digest: <code>{escape(str(projection.get("manifest_digest") or "—"))}</code></p>
<p>publishable: {escape(str(projection.get("publishable")))}</p>
<p>{escape(str(projection.get("note", "")))}</p>
</section>
<section><h2>Publish blockers</h2><ul>{blockers_html}</ul></section>
<section><h2>ci-bot approvals</h2><ul>{ci_bot_html or "<li>无 ci-bot 批准记录</li>"}</ul></section>
<section><h2>SHA-256 manifest</h2><ul>{manifest_html or "<li>无产物摘要</li>"}</ul></section>
<section><h2>Four-part claim cards</h2>{cards_html or "<p>无结论卡</p>"}</section>
</main>
</body>
</html>
"""


def export_evidence_package(
    store: EventStore, run_id: str, output_root: Path | str
) -> dict[str, Any]:
    """Export immutable offline evidence bundle; failed runs allowed, publish stays false."""
    projection = evidence_projection(store, run_id)
    revision = str(projection.get("manifest_digest") or "unbound")
    safe = "".join(char if char.isalnum() or char in "._-" else "-" for char in revision)
    root = Path(output_root)
    bundle_dir = root / f"{run_id}-{safe}"
    package_path = root / f"{run_id}-{safe}.zip"
    if bundle_dir.exists() or package_path.exists():
        raise FileExistsError(f"Evidence export already exists and is immutable: {bundle_dir}")
    html_text = _render_evidence_html(projection)
    validate_self_contained_html(html_text)
    evidence_bytes = (
        json.dumps(projection, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    index_bytes = html_text.encode("utf-8")
    checksum_text = build_checksum_manifest(
        {"evidence.json": evidence_bytes, "index.html": index_bytes}
    )
    bundle_dir.mkdir(parents=True, exist_ok=False)
    try:
        (bundle_dir / "evidence.json").write_bytes(evidence_bytes)
        (bundle_dir / "index.html").write_bytes(index_bytes)
        (bundle_dir / "SHA256SUMS").write_text(checksum_text, encoding="utf-8")
        verification = verify_evidence_bundle(bundle_dir)
        if verification["status"] != "pass":
            raise RuntimeError(f"exported bundle failed offline verification: {verification['issues']}")
        package = build_offline_package(bundle_dir, package_path)
    except Exception:
        for path in sorted(bundle_dir.rglob("*"), reverse=True) if bundle_dir.exists() else []:
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        if bundle_dir.exists():
            bundle_dir.rmdir()
        package_path.unlink(missing_ok=True)
        raise
    return {
        "status": "pass",
        "run_id": run_id,
        "bundle_dir": bundle_dir.as_posix(),
        "package": package_path.as_posix(),
        "package_sha256": package["package_sha256"],
        "size_bytes": package["size_bytes"],
        "files": package["files"],
        "publishable": projection["publishable"],
        "export_allowed": projection["export_allowed"],
        "failed_run_exportable": projection["failed_run_exportable"],
        "publish_blockers": projection["publish_blockers"],
        "offline_ready": True,
        "generated_at": _utc_now(),
    }


def traceability_projection(store: EventStore, run_id: str) -> dict[str, Any]:
    """Build a bidirectional requirement/test/review/signoff matrix from events."""
    events = store.list_events(run_id, 0)
    if not events:
        raise RunNotFoundError(run_id)
    requirements: dict[str, dict[str, Any]] = {}
    tests: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    waivers: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    for event in events:
        kind = event["type"]
        payload = event["payload"]
        if kind == "StageExecutionResult":
            result = payload.get("result")
            if not isinstance(result, Mapping):
                continue
            trace = result.get("trace_matrix") or []
            if isinstance(trace, list):
                for entry in trace:
                    if not isinstance(entry, Mapping):
                        continue
                    req_id = entry.get("requirement_id") or entry.get("requirement")
                    test_id = entry.get("test_id") or entry.get("test")
                    if req_id and req_id not in requirements:
                        requirements[str(req_id)] = {
                            "id": str(req_id),
                            "text": entry.get("requirement_text") or entry.get("text") or "",
                            "version_digest": entry.get("version_digest"),
                        }
                    if test_id and test_id not in tests:
                        tests[str(test_id)] = {
                            "id": str(test_id),
                            "result": entry.get("test_result") or entry.get("result"),
                        }
                    if req_id or test_id:
                        edges.append(
                            {
                                "src": str(req_id) if req_id else "unknown-requirement",
                                "dst": str(test_id) if test_id else "unmapped-test",
                                "relation": entry.get("relation", "verified_by"),
                                "version_digest": entry.get("version_digest"),
                                "created_by": event["actor"],
                                "run_seq": event["run_seq"],
                            }
                        )
            for edge in result.get("trace_edges") or []:
                if isinstance(edge, Mapping) and edge.get("src") and edge.get("dst"):
                    edges.append(
                        {
                            "src": str(edge["src"]),
                            "dst": str(edge["dst"]),
                            "relation": edge.get("relation", "related_to"),
                            "version_digest": edge.get("version_digest"),
                            "created_by": edge.get("created_by", event["actor"]),
                            "run_seq": event["run_seq"],
                        }
                    )
            for req in result.get("requirements") or []:
                if isinstance(req, Mapping) and req.get("id"):
                    requirements[str(req["id"])] = {
                        "id": str(req["id"]),
                        "text": req.get("text", ""),
                        "version_digest": req.get("version_digest"),
                        "priority": req.get("priority"),
                        "source": req.get("source"),
                    }
            for test in result.get("tests") or []:
                if isinstance(test, Mapping) and test.get("id"):
                    tests[str(test["id"])] = {
                        "id": str(test["id"]),
                        "label": test.get("label"),
                        "result": test.get("result"),
                        "explanation": test.get("explanation"),
                        "boundary": test.get("boundary"),
                    }
            for waiver in result.get("waivers") or []:
                if isinstance(waiver, Mapping):
                    waivers.append(dict(waiver))
            meta = result.get("trace_meta")
            if isinstance(meta, Mapping) and meta.get("stale"):
                stale.append({"run_seq": event["run_seq"], "detail": meta.get("stale")})
        elif kind == "ArtifactPublished":
            artifact = payload.get("artifact", payload)
            if isinstance(artifact, Mapping) and artifact.get("kind") == "test_result":
                test_id = str(artifact.get("test_id") or artifact.get("uri"))
                tests.setdefault(test_id, {"id": test_id, "result": artifact.get("result")})
        elif kind == "ReviewSubmitted" or kind == "ApprovalGranted":
            req_id = payload.get("requirement_id")
            if req_id and req_id not in requirements:
                requirements[str(req_id)] = {"id": str(req_id), "text": "", "version_digest": None}
            if req_id:
                edges.append(
                    {
                        "src": str(req_id),
                        "dst": str(payload.get("gate") or event.get("node_id")),
                        "relation": "reviewed_by",
                        "version_digest": payload.get("revision_digest"),
                        "created_by": event["actor"],
                        "run_seq": event["run_seq"],
                    }
                )
        elif kind == "CriterionEvaluated":
            req_id = payload.get("requirement_id")
            if req_id:
                edges.append(
                    {
                        "src": str(req_id),
                        "dst": str(payload.get("metric") or payload.get("name") or "signoff"),
                        "relation": "signed_off_by",
                        "version_digest": payload.get("version_digest"),
                        "created_by": event["actor"],
                        "run_seq": event["run_seq"],
                    }
                )
    requirement_ids = set(requirements)
    linked_req_ids = {edge["src"] for edge in edges}
    test_ids = set(tests)
    linked_test_ids = {edge["dst"] for edge in edges}
    requirements_without_tests = sorted(requirement_ids - linked_req_ids)
    tests_without_requirements = sorted(test_ids - linked_test_ids)
    edges_without_requirement = sorted(
        {edge["src"] for edge in edges if edge["src"] not in requirement_ids and not edge["src"].startswith("unknown")}
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["src", "dst", "relation", "version_digest", "created_by", "run_seq"])
    for edge in edges:
        writer.writerow(
            [
                edge["src"],
                edge["dst"],
                edge["relation"],
                edge.get("version_digest") or "",
                edge.get("created_by") or "",
                edge.get("run_seq") or "",
            ]
        )
    trace_meta: dict[str, Any] = {}
    for event in events:
        if event["type"] == "StageExecutionResult":
            result = event["payload"].get("result")
            if isinstance(result, Mapping) and isinstance(result.get("trace_meta"), Mapping):
                trace_meta.update(dict(result["trace_meta"]))
    return {
        "run_id": run_id,
        "latest_seq": events[-1]["run_seq"],
        "trace_meta": trace_meta,
        "requirements": list(requirements.values()),
        "tests": list(tests.values()),
        "edges": edges,
        "gaps": {
            "requirements_without_tests": requirements_without_tests,
            "tests_without_requirements": tests_without_requirements,
            "edges_without_requirement": edges_without_requirement,
            "note": "双向缺口：无测试的需求 / 无需求的测试 / 无需求的边",
        },
        "waivers": waivers,
        "stale_results": stale,
        "exports": {
            "csv": buffer.getvalue(),
            "json_available": True,
        },
        "empty_reason": (
            None
            if edges or requirements or tests
            else "未获得 + 原因：事件中未记录 requirements/tests/trace_matrix 追踪边"
        ),
        "coverage_note": "覆盖率区分行/分支/条件/翻转/FSM/断言；100% 行覆盖不等价功能完备",
        "ui_is_truth": False,
    }
