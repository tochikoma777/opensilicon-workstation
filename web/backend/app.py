"""FastAPI projection service; events remain the only source of truth."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Header, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from orchestrator.contracts import ContractError
from orchestrator.engine import Orchestrator
from orchestrator.event_store import EventStore
from orchestrator.input_mapping import build_input_mapping
from web.backend.evidence import (
    evidence_projection,
    export_evidence_package,
    traceability_projection,
)
from web.backend.execution import (
    create_ui_run,
    execute_ui_stage,
    list_ui_runs,
    open_ui_gate,
    start_ui_run,
)
from web.backend.layout import layout_projection
from web.backend.layout_tiles import TileUnavailable, tile_for_run
from web.backend.projection import (
    RunNotFoundError,
    agent_projection,
    artifacts_projection,
    compare_projection,
    diagnostics_projection,
    events_projection,
    flow_projection,
    input_mapping_projection,
    logs_projection,
    review_projection,
)


def create_app(
    db_path: Path | str = "runs/events.sqlite3",
    evidence_dir: Path | str = "evidence/exports",
    tile_renderer: Any = None,
    workspace_dir: Path | str | None = None,
) -> FastAPI:
    app = FastAPI(title="OpenSilicon Workstation", version="1.0.0")
    app.state.db_path = str(db_path)
    app.state.evidence_dir = str(evidence_dir)
    app.state.tile_renderer = tile_renderer
    app.state.workspace_dir = str(
        workspace_dir
        if workspace_dir is not None
        else Path(db_path).parent / "ui-runs"
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RunNotFoundError)
    async def run_not_found(_request, exc: RunNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "code": "RUN_NOT_FOUND",
                "message": str(exc),
                "detail": {"run_id": exc.run_id, "fix": "Create or select an existing Run"},
            },
        )

    @app.exception_handler(ContractError)
    async def contract_error(_request, exc: ContractError) -> JSONResponse:
        return JSONResponse(status_code=400, content=exc.as_dict())

    def require_store() -> EventStore:
        path = Path(app.state.db_path)
        if not path.is_file():
            raise RunNotFoundError("unknown")
        return EventStore(path)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/runs")
    def get_runs() -> dict[str, Any]:
        return {"runs": list_ui_runs(db_path=app.state.db_path)}

    @app.post("/api/v1/runs")
    def post_run(
        payload: dict[str, Any],
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        return create_ui_run(
            payload,
            db_path=app.state.db_path,
            workspace_root=app.state.workspace_dir,
            idempotency_key=idempotency_key,
        )

    @app.post("/api/v1/runs/{run_id}/start")
    def post_start_run(
        run_id: str,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        with require_store():
            pass
        return start_ui_run(
            run_id,
            db_path=app.state.db_path,
            idempotency_key=idempotency_key,
        )

    @app.post("/api/v1/runs/{run_id}/gates/{gate_id}/open")
    def post_open_gate(
        run_id: str,
        gate_id: str,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        with require_store():
            pass
        return open_ui_gate(
            run_id,
            gate_id,
            db_path=app.state.db_path,
            idempotency_key=idempotency_key,
        )

    @app.post("/api/v1/runs/{run_id}/stages/{node_id}/execute")
    def post_execute_stage(
        run_id: str,
        node_id: str,
        payload: dict[str, Any] | None = None,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        with require_store():
            pass
        return execute_ui_stage(
            run_id,
            node_id,
            db_path=app.state.db_path,
            payload=payload,
            idempotency_key=idempotency_key,
        )

    @app.get("/api/v1/runs/{run_id}/flow")
    def get_flow(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return flow_projection(store, run_id)

    @app.post("/api/v1/input-mapping")
    def preview_input_mapping(payload: dict[str, Any]) -> dict[str, Any]:
        return build_input_mapping(
            has_requirement=payload.get("has_requirement", False),
            has_spec=payload.get("has_spec", False),
            has_rtl=payload.get("has_rtl", False),
            skip_s0=payload.get("skip_s0", False),
            skip_s1=payload.get("skip_s1", False),
            skip_s0_reason=payload.get("skip_s0_reason"),
            skip_s1_reason=payload.get("skip_s1_reason"),
        )

    @app.get("/api/v1/runs/{run_id}/input-mapping")
    def get_input_mapping(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return input_mapping_projection(store, run_id)

    @app.get("/api/v1/runs/{run_id}/review")
    def get_review(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return review_projection(store, run_id)

    @app.post("/api/v1/runs/{run_id}/reviews")
    def submit_review(
        run_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        with require_store() as store:
            if not store.list_events(run_id):
                raise RunNotFoundError(run_id)
            orchestrator = Orchestrator(store)
            state = orchestrator.replay(run_id)
            body = dict(payload)
            actor = str(body.pop("actor", "human") or "human")
            for key in ("revision_digest", "dag_revision", "policy_revision"):
                if key not in body and key in state.binding:
                    body[key] = state.binding[key]
            result = orchestrator.handle(
                "submit_review",
                run_id=run_id,
                payload=body,
                idempotency_key=idempotency_key or f"review-{uuid4().hex}",
                actor=actor,
            )
            return {
                "created": result["created"],
                "events": result["events"],
                "review": review_projection(store, run_id),
            }

    @app.get("/api/v1/runs/{run_id}/agent")
    def get_agent_activity(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return agent_projection(store, run_id)

    @app.get("/api/v1/runs/{run_id}/logs")
    def get_logs(
        run_id: str,
        last_seq: int = Query(0, ge=0),
        node_id: str | None = None,
        level: str | None = None,
    ) -> dict[str, Any]:
        with require_store() as store:
            return logs_projection(
                store,
                run_id,
                last_seq=last_seq,
                node_id=node_id,
                level=level,
            )

    @app.get("/api/v1/runs/{run_id}/events")
    def get_events(
        run_id: str, last_seq: int = Query(0, ge=0)
    ) -> dict[str, Any]:
        with require_store() as store:
            return events_projection(store, run_id, last_seq=last_seq)

    @app.get("/api/v1/runs/{run_id}/artifacts")
    def get_artifacts(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return artifacts_projection(store, run_id)

    @app.get("/api/v1/runs/{run_id}/compare")
    def get_compare(
        run_id: str,
        other_run: str | None = None,
        node_id: str | None = None,
        attempt_a: int | None = None,
        attempt_b: int | None = None,
        format: str = Query("json"),
    ) -> Any:
        with require_store() as store:
            payload = compare_projection(
                store,
                run_id,
                other_run_id=other_run,
                node_id=node_id,
                attempt_a=attempt_a,
                attempt_b=attempt_b,
            )
        if format == "markdown":
            return PlainTextResponse(payload["markdown"], media_type="text/markdown")
        if format != "json":
            raise ContractError(
                "INVALID_FORMAT",
                f"Unsupported compare format: {format}",
                {"field": "format", "fix": "Use json or markdown"},
            )
        return payload

    @app.get("/api/v1/runs/{run_id}/diagnostics")
    def get_diagnostics(
        run_id: str, node_id: str | None = None
    ) -> dict[str, Any]:
        with require_store() as store:
            return diagnostics_projection(store, run_id, node_id=node_id)

    @app.get("/api/v1/runs/{run_id}/layout")
    def get_layout(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return layout_projection(store, run_id)

    @app.get("/api/v1/runs/{run_id}/evidence")
    def get_evidence(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return evidence_projection(store, run_id)

    @app.post("/api/v1/runs/{run_id}/evidence/export")
    def post_evidence_export(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return export_evidence_package(store, run_id, app.state.evidence_dir)

    @app.get("/api/v1/runs/{run_id}/layout/tiles/{layer}/{z}/{x}/{y}.png")
    def get_layout_tile(
        run_id: str,
        layer: str,
        z: int,
        x: int,
        y: int,
        geometry_digest: str | None = Query(default=None),
        width: int = Query(default=256, ge=1, le=1024),
        height: int = Query(default=256, ge=1, le=1024),
    ) -> Any:
        with require_store() as store:
            try:
                tile = tile_for_run(
                    store,
                    run_id,
                    layer=layer,
                    z=z,
                    x=x,
                    y=y,
                    geometry_digest=geometry_digest,
                    width=width,
                    height=height,
                    renderer=app.state.tile_renderer,
                )
            except TileUnavailable as exc:
                return JSONResponse(
                    status_code=503,
                    content={
                        "code": exc.code,
                        "message": exc.reason,
                        "unavailable": True,
                    },
                )
        return Response(
            content=tile["png"],
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-OSW-Tile-Cache-Key": str(tile["cache_key"]),
                "X-OSW-Tile-Renderer": str(tile["renderer"]["renderer"]),
                "X-OSW-Tile-SHA256": str(tile["png_sha256"]),
            },
        )

    @app.get("/api/v1/runs/{run_id}/traceability")
    def get_traceability(run_id: str) -> dict[str, Any]:
        with require_store() as store:
            return traceability_projection(store, run_id)

    @app.get("/api/v1/runs/{run_id}/stream")
    def stream_events(
        run_id: str, last_seq: int = Query(0, ge=0)
    ) -> StreamingResponse:
        with require_store() as store:
            payload = events_projection(store, run_id, last_seq=last_seq)
        events = payload["events"]

        def event_stream():
            yield ": osw-sse-replay\n\n"
            for event in events:
                yield (
                    f"id: {event['run_seq']}\n"
                    "event: run_event\n"
                    f"data: {json.dumps(event, ensure_ascii=False, separators=(',', ':'))}\n\n"
                )

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.websocket("/ws/runs/{run_id}")
    async def run_websocket(websocket: WebSocket, run_id: str) -> None:
        await websocket.accept()
        try:
            last_seq = int(websocket.query_params.get("last_seq", "0"))
        except ValueError:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "INVALID_LAST_SEQ",
                    "message": "last_seq must be a non-negative integer",
                }
            )
            await websocket.close(code=4400)
            return
        try:
            with require_store() as store:
                initial = events_projection(store, run_id, last_seq=last_seq)
                await websocket.send_json(
                    {
                        "type": "replay",
                        "last_seq": last_seq,
                        "latest_seq": initial["latest_seq"],
                        "events": initial["events"],
                    }
                )
                last_seq = initial["latest_seq"]
                while True:
                    try:
                        message = await asyncio.wait_for(
                            websocket.receive_json(), timeout=0.2
                        )
                        requested = message.get("last_seq")
                        if isinstance(requested, int) and requested >= 0:
                            replay = events_projection(store, run_id, last_seq=requested)
                            await websocket.send_json(
                                {
                                    "type": "replay",
                                    "last_seq": requested,
                                    "latest_seq": replay["latest_seq"],
                                    "events": replay["events"],
                                }
                            )
                            last_seq = replay["latest_seq"]
                    except asyncio.TimeoutError:
                        fresh = events_projection(store, run_id, last_seq=last_seq)
                        for event in fresh["events"]:
                            await websocket.send_json({"type": "event", "event": event})
                        last_seq = fresh["latest_seq"]
        except WebSocketDisconnect:
            return
        except RunNotFoundError as exc:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "RUN_NOT_FOUND",
                    "message": str(exc),
                }
            )
            await websocket.close(code=4404)

    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app(
    os.environ.get("OSW_EVENTS_DB", "runs/events.sqlite3"),
    evidence_dir=os.environ.get("OSW_EVIDENCE_DIR", "evidence/exports"),
    tile_renderer=None,
    workspace_dir=os.environ.get("OSW_UI_WORKSPACE"),
)
