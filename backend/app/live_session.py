"""Bidirectional Gemini Live API + --dry-run WebSocket handler for `/ws/live`.

Supports:
- Real-time 16 kHz mono PCM16 microphone audio streaming (`audio_chunk` -> `audio_end`)
- Voice barge-in interruption (`barge_in` / Gemini `server_content.interrupted`)
- Dual execution:
  - `--dry-run`: Deterministic mock streaming with PCM chunk accounting, simulated
    incremental transcripts, barge-in interrupts, and full ADK draft extraction/revision.
  - `live`: Real `google.genai.Client.aio.live.connect(...)` bidirectional audio session
    paired with TrackLog AI's strict-schema ADK extraction & confirmation gate.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
from typing import Any, Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.adk_agent.orchestrator import run_barge_in_revision, run_extraction_pipeline
from app.adk_agent.tools import load_domain_schema
from app.config import settings
from app.models import ExtractSessionRequest, ReviseSessionRequest


def _build_live_system_instruction(schema_id: str, reference_context: Optional[str]) -> str:
    schema = load_domain_schema(schema_id)
    required = ", ".join(schema.get("required", []))
    return (
        "You are TrackLog AI, a concise voice-first field inspection assistant. "
        "Listen to short 10-20s road-test or inspection observations (including Indian English "
        "and Hinglish shorthand), acknowledge key extracted details in 1 short sentence, and "
        "immediately yield when the user interrupts (barge-in) with a correction. "
        f"Active schema: {schema.get('title')} (required fields: {required}). "
        f"Reference context: {reference_context or 'None'}."
    )


async def _run_dry_run_ws(websocket: WebSocket) -> None:
    """Deterministic --dry-run WebSocket session supporting PCM streaming & barge-in."""
    schema_id = "vehicle_road_test"
    reference_context: Optional[str] = None
    active_session_id: Optional[str] = None
    audio_bytes_received = 0
    chunk_count = 0

    try:
        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")

            if msg_type == "start":
                schema_id = msg.get("schema_id") or "vehicle_road_test"
                reference_context = msg.get("reference_context")
                active_session_id = None
                audio_bytes_received = 0
                chunk_count = 0
                await websocket.send_json(
                    {
                        "type": "session_started",
                        "schema_id": schema_id,
                        "mode": "dry-run",
                    }
                )

            elif msg_type == "audio_chunk":
                raw_b64 = msg.get("data") or ""
                if raw_b64:
                    audio_bytes_received += len(base64.b64decode(raw_b64))
                    chunk_count += 1
                await websocket.send_json(
                    {
                        "type": "audio_ack",
                        "chunks": chunk_count,
                        "bytes": audio_bytes_received,
                    }
                )

            elif msg_type == "barge_in":
                reason = msg.get("reason") or "user_speech"
                audio_bytes_received = 0
                chunk_count = 0
                await websocket.send_json(
                    {
                        "type": "interrupted",
                        "reason": reason,
                        "message": "Assistant speech interrupted; listening for correction.",
                    }
                )

            elif msg_type == "audio_end":
                transcript = (msg.get("fallback_transcript") or "").strip()
                if not transcript:
                    transcript = (
                        "Test unit 04 pe 65 kmph pe rough asphalt aate hi front left door se "
                        "khad-khad rattle aa raha hai, severity 4, har baar repeat ho raha hai."
                    )

                await websocket.send_json(
                    {
                        "type": "input_transcript",
                        "text": transcript,
                        "is_final": True,
                        "audio_bytes": audio_bytes_received,
                    }
                )

                if active_session_id is None:
                    session = run_extraction_pipeline(
                        ExtractSessionRequest(
                            schema_id=schema_id,
                            transcript=transcript,
                            reference_context=reference_context,
                        )
                    )
                    active_session_id = session.session_id
                else:
                    session = run_barge_in_revision(
                        active_session_id,
                        ReviseSessionRequest(correction_text=transcript),
                    )

                audio_bytes_received = 0
                chunk_count = 0

                await websocket.send_json({"type": "draft", "payload": session.model_dump()})
                await websocket.send_json(
                    {
                        "type": "assistant_transcript",
                        "text": session.confirmation_prompt,
                    }
                )

            elif msg_type == "extract":
                req = ExtractSessionRequest(**msg["payload"])
                session = run_extraction_pipeline(req)
                active_session_id = session.session_id
                await websocket.send_json({"type": "draft", "payload": session.model_dump()})

            elif msg_type == "revise":
                req = ReviseSessionRequest(**msg["payload"])
                target_id = msg.get("session_id") or active_session_id
                if not target_id:
                    await websocket.send_json(
                        {"type": "error", "message": "No active draft session to revise."}
                    )
                    continue
                session = run_barge_in_revision(target_id, req)
                await websocket.send_json({"type": "draft", "payload": session.model_dump()})

            else:
                await websocket.send_json(
                    {"type": "error", "message": f"Unknown message type: {msg_type}"}
                )
    except WebSocketDisconnect:
        return


async def _run_live_gemini_ws(websocket: WebSocket) -> None:
    """Real bidirectional Gemini Live API relay using `google-genai` `aio.live.connect`."""
    from google import genai
    from google.genai import types

    schema_id = "vehicle_road_test"
    reference_context: Optional[str] = None
    active_session_id: Optional[str] = None

    # Wait for initial `start` (or handle legacy `extract`/`revise` directly)
    first_msg = await websocket.receive_json()
    if first_msg.get("type") == "start":
        schema_id = first_msg.get("schema_id") or "vehicle_road_test"
        reference_context = first_msg.get("reference_context")
    elif first_msg.get("type") == "extract":
        session = run_extraction_pipeline(ExtractSessionRequest(**first_msg["payload"]))
        await websocket.send_json({"type": "draft", "payload": session.model_dump()})
        return

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"api_version": "v1alpha"},
    )
    live_config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=_build_live_system_instruction(schema_id, reference_context),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )

    input_transcript_parts: list[str] = []

    async with client.aio.live.connect(
        model=settings.gemini_live_model,
        config=live_config,
    ) as live_session:
        await websocket.send_json(
            {
                "type": "session_started",
                "schema_id": schema_id,
                "mode": "live",
                "live_model": settings.gemini_live_model,
            }
        )

        async def _forward_gemini_to_client() -> None:
            nonlocal active_session_id
            async for response in live_session.receive():
                server_content = getattr(response, "server_content", None)
                if not server_content:
                    continue

                if getattr(server_content, "interrupted", False):
                    await websocket.send_json(
                        {
                            "type": "interrupted",
                            "reason": "gemini_vad_barge_in",
                            "message": "Barge-in detected by Gemini Live.",
                        }
                    )

                in_tx = getattr(server_content, "input_transcription", None)
                if in_tx and getattr(in_tx, "text", None):
                    input_transcript_parts.append(in_tx.text)
                    await websocket.send_json(
                        {
                            "type": "input_transcript",
                            "text": in_tx.text,
                            "is_final": False,
                        }
                    )

                out_tx = getattr(server_content, "output_transcription", None)
                if out_tx and getattr(out_tx, "text", None):
                    await websocket.send_json(
                        {
                            "type": "assistant_transcript",
                            "text": out_tx.text,
                        }
                    )

                model_turn = getattr(server_content, "model_turn", None)
                if model_turn and getattr(model_turn, "parts", None):
                    for part in model_turn.parts:
                        inline_data = getattr(part, "inline_data", None)
                        if inline_data and getattr(inline_data, "data", None):
                            b64_audio = base64.b64encode(inline_data.data).decode("ascii")
                            await websocket.send_json(
                                {
                                    "type": "assistant_audio",
                                    "data": b64_audio,
                                    "mime_type": inline_data.mime_type or "audio/pcm;rate=24000",
                                }
                            )

                if getattr(server_content, "turn_complete", False) and input_transcript_parts:
                    full_transcript = " ".join(input_transcript_parts).strip()
                    input_transcript_parts.clear()
                    await websocket.send_json(
                        {
                            "type": "input_transcript",
                            "text": full_transcript,
                            "is_final": True,
                        }
                    )
                    if active_session_id is None:
                        draft = await asyncio.to_thread(
                            run_extraction_pipeline,
                            ExtractSessionRequest(
                                schema_id=schema_id,
                                transcript=full_transcript,
                                reference_context=reference_context,
                            ),
                        )
                        active_session_id = draft.session_id
                    else:
                        draft = await asyncio.to_thread(
                            run_barge_in_revision,
                            active_session_id,
                            ReviseSessionRequest(correction_text=full_transcript),
                        )
                    await websocket.send_json({"type": "draft", "payload": draft.model_dump()})

        receiver_task = asyncio.create_task(_forward_gemini_to_client())
        try:
            while True:
                msg = await websocket.receive_json()
                msg_type = msg.get("type")

                if msg_type == "audio_chunk":
                    raw_b64 = msg.get("data") or ""
                    if raw_b64:
                        pcm_bytes = base64.b64decode(raw_b64)
                        await live_session.send_realtime_input(
                            audio=types.Blob(
                                data=pcm_bytes,
                                mime_type=msg.get("mime_type") or "audio/pcm;rate=16000",
                            )
                        )

                elif msg_type == "audio_end":
                    await live_session.send_realtime_input(audio_stream_end=True)

                elif msg_type == "barge_in":
                    # Explicit client-side barge-in interrupt
                    await live_session.send_realtime_input(activity_start=types.ActivityStart())
                    await websocket.send_json(
                        {
                            "type": "interrupted",
                            "reason": msg.get("reason") or "client_barge_in",
                            "message": "Interrupted current turn; listening.",
                        }
                    )

                elif msg_type == "text_turn":
                    text = (msg.get("text") or "").strip()
                    if text:
                        input_transcript_parts.append(text)
                        await live_session.send_client_content(
                            turns=types.Content(
                                role="user",
                                parts=[types.Part.from_text(text=text)],
                            ),
                            turn_complete=True,
                        )
        except WebSocketDisconnect:
            pass
        finally:
            receiver_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await receiver_task


async def handle_live_websocket(websocket: WebSocket) -> None:
    """Entry point for `/ws/live` WebSocket connections."""
    await websocket.accept()
    mode = "dry-run" if settings.effective_dry_run else "live"
    await websocket.send_json(
        {
            "type": "ready",
            "mode": mode,
            "live_model": settings.gemini_live_model,
            "sample_rate": 16000,
        }
    )

    if settings.effective_dry_run:
        await _run_dry_run_ws(websocket)
    else:
        try:
            await _run_live_gemini_ws(websocket)
        except WebSocketDisconnect:
            return
        except Exception as exc:
            with contextlib.suppress(Exception):
                await websocket.send_json(
                    {"type": "error", "message": f"Live Gemini session error: {exc}"}
                )
