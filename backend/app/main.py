"""FastAPI application and CLI entrypoint for TrackLog AI."""

from __future__ import annotations

import argparse
import os
from typing import Literal, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from app.adk_agent.orchestrator import (
    run_barge_in_revision,
    run_confirmation_commit,
    run_extraction_pipeline,
)
from app.adk_agent.tools import list_available_schemas, load_domain_schema
from app.config import settings
from app.models import (
    ConfirmedRecord,
    ConfirmSessionRequest,
    DraftSessionResponse,
    ExtractSessionRequest,
    HealthResponse,
    ReviseSessionRequest,
    SchemaSummary,
)
from app.storage import store

app = FastAPI(
    title="TrackLog AI Backend",
    version="0.1.0",
    description="Open-source, schema-driven voice-to-record API powered by Google Gemini & ADK.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    schemas = [s["schema_id"] for s in list_available_schemas()]
    return HealthResponse(
        status="ok",
        mode="dry-run" if settings.effective_dry_run else "live",
        flash_model=settings.gemini_flash_model,
        live_model=settings.gemini_live_model,
        api_key_configured=bool(settings.gemini_api_key.strip()),
        available_schemas=schemas,
    )


@app.get("/api/schemas", response_model=list[SchemaSummary])
def get_schemas() -> list[SchemaSummary]:
    return [SchemaSummary(**s) for s in list_available_schemas()]


@app.get("/api/schemas/{schema_id}")
def get_schema_detail(schema_id: str) -> dict:
    try:
        return load_domain_schema(schema_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/sessions/extract", response_model=DraftSessionResponse)
def extract_session(payload: ExtractSessionRequest) -> DraftSessionResponse:
    try:
        return run_extraction_pipeline(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Extraction failed: {exc}") from exc


@app.post("/api/sessions/{session_id}/revise", response_model=DraftSessionResponse)
def revise_session(session_id: str, payload: ReviseSessionRequest) -> DraftSessionResponse:
    try:
        return run_barge_in_revision(session_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Revision failed: {exc}") from exc


@app.post("/api/sessions/{session_id}/confirm", response_model=ConfirmedRecord)
def confirm_session(session_id: str, payload: ConfirmSessionRequest) -> ConfirmedRecord:
    try:
        confirmed, _ = run_confirmation_commit(
            session_id=session_id,
            record=payload.record,
            confirmed_by=payload.confirmed_by,
        )
        return confirmed
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/records", response_model=list[ConfirmedRecord])
def list_records(schema_id: Optional[str] = None) -> list[ConfirmedRecord]:
    return store.list_records(schema_id=schema_id)


@app.get("/api/records/export")
def export_records(
    format: Literal["csv", "json"] = Query(default="csv"),
    schema_id: Optional[str] = Query(default=None),
) -> PlainTextResponse:
    if format == "json":
        content = store.export_json(schema_id=schema_id)
        return PlainTextResponse(
            content=content,
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=tracklog_records.json"},
        )

    schema_fields: Optional[list[str]] = None
    if schema_id:
        try:
            schema_fields = list(load_domain_schema(schema_id).get("properties", {}).keys())
        except FileNotFoundError:
            schema_fields = None

    content = store.export_csv(schema_id=schema_id, schema_fields=schema_fields)
    return PlainTextResponse(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=tracklog_records.csv"},
    )


@app.websocket("/ws/live")
async def live_voice_relay(websocket: WebSocket) -> None:
    """WebSocket endpoint for real-time voice transcript & barge-in session updates.

    In `--dry-run` mode, processes incoming JSON messages (`{"type": "extract", ...}` or
    `{"type": "revise", ...}`) immediately through the ADK pipeline. Ready to be extended
    with bidirectional PCM audio streaming to Gemini Live API (`settings.gemini_live_model`).
    """
    await websocket.accept()
    await websocket.send_json(
        {
            "type": "ready",
            "mode": "dry-run" if settings.effective_dry_run else "live",
            "live_model": settings.gemini_live_model,
        }
    )
    try:
        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")
            if msg_type == "extract":
                req = ExtractSessionRequest(**msg["payload"])
                session = run_extraction_pipeline(req)
                await websocket.send_json({"type": "draft", "payload": session.model_dump()})
            elif msg_type == "revise":
                req = ReviseSessionRequest(**msg["payload"])
                session = run_barge_in_revision(msg["session_id"], req)
                await websocket.send_json({"type": "draft", "payload": session.model_dump()})
            else:
                await websocket.send_json({"type": "error", "message": f"Unknown message type: {msg_type}"})
    except WebSocketDisconnect:
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TrackLog AI FastAPI server.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Force offline deterministic mock mode (no Gemini API key required).",
    )
    parser.add_argument("--host", default=settings.backend_host)
    parser.add_argument("--port", type=int, default=settings.backend_port)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if args.dry_run:
        os.environ["TRACKLOG_FORCE_DRY_RUN"] = "true"

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
