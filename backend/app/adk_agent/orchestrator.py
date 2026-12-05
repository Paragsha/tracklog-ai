"""Orchestrator wiring the 6-tool TrackLog AI pipeline with Google ADK & --dry-run support."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Optional

from app.adk_agent.tools import (
    ALL_ADK_TOOLS,
    analyze_media_context,
    commit_and_export_record,
    load_domain_schema,
    request_human_confirmation,
    transcribe_and_extract_voice,
    validate_structured_record,
)
from app.config import settings
from app.models import (
    ConfirmedRecord,
    DraftSessionResponse,
    ExtractSessionRequest,
    ReviseSessionRequest,
    ToolTraceStep,
    ValidationIssue,
    utc_now_iso,
)
from app.storage import store


def build_google_adk_agent() -> Optional[Any]:
    """Construct a Google ADK `Agent` instance bound to the 6 TrackLog AI tools.

    Returns `None` if `google-adk` is not installed yet (e.g. lightweight dry-run environment).
    """
    try:
        from google.adk.agents import Agent  # type: ignore[import-not-found]
    except ImportError:
        return None

    return Agent(
        name="tracklog_ai_agent",
        model=settings.gemini_flash_model,
        description="Schema-driven voice-to-record inspection agent with human confirmation gate.",
        instruction=(
            "You are TrackLog AI. Always load the active domain schema first, extract structured "
            "fields from the voice narration (supporting Indian English & Hinglish shorthand), "
            "incorporate any attached media clip context, validate strictly against the JSON schema, "
            "and ALWAYS pause for human confirmation before committing a record."
        ),
        tools=ALL_ADK_TOOLS,
    )


def build_adk_runner() -> Optional[Any]:
    """Construct a Google ADK `InMemoryRunner` wired to the 6-tool TrackLog AI agent."""
    agent = build_google_adk_agent()
    if agent is None:
        return None
    try:
        from google.adk.runners import InMemoryRunner  # type: ignore[import-not-found]
    except ImportError:
        return None
    return InMemoryRunner(agent=agent, app_name="tracklog_ai")


async def run_adk_runner_turn(prompt: str, user_id: str = "field_inspector") -> str:
    """Execute a live turn through Google ADK's `InMemoryRunner`."""
    from google.genai import types

    runner = build_adk_runner()
    if runner is None:
        raise RuntimeError("google-adk is not installed.")
    session = await runner.session_service.create_session(
        app_name="tracklog_ai",
        user_id=user_id,
    )
    final_parts: list[str] = []
    async for event in runner.run_async(
        user_id=user_id,
        session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part.from_text(text=prompt)]),
    ):
        content = getattr(event, "content", None)
        if content and getattr(content, "parts", None):
            for part in content.parts:
                text = getattr(part, "text", None)
                if text:
                    final_parts.append(text)
    return "\n".join(final_parts).strip()


def _timed_step(
    tool_name: str,
    fn: Any,
    *args: Any,
    **kwargs: Any,
) -> tuple[Any, int]:
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    elapsed_ms = max(1, int((time.perf_counter() - start) * 1000))
    return result, elapsed_ms


def run_extraction_pipeline(req: ExtractSessionRequest) -> DraftSessionResponse:
    """Run Tools 1 -> 5 and pause at the human-in-the-loop confirmation gate."""
    dry_run = settings.effective_dry_run
    mode = "dry-run" if dry_run else "live"
    trace: list[ToolTraceStep] = []

    # 1. load_domain_schema
    schema, ms = _timed_step("load_domain_schema", load_domain_schema, req.schema_id)
    trace.append(
        ToolTraceStep(
            tool_name="load_domain_schema",
            status="ok",
            duration_ms=ms,
            summary=f"Loaded '{schema.get('title')}' v{schema.get('version')} ({len(schema.get('properties', {}))} fields).",
            output_preview={
                "schema_id": req.schema_id,
                "required_count": len(schema.get("required", [])),
            },
        )
    )

    # 2. analyze_media_context first so video/audio-only uploads can supply narration transcript
    media_out, media_ms = _timed_step(
        "analyze_media_context",
        analyze_media_context,
        req.media_filename,
        req.media_mime_type,
        req.media_base64,
        dry_run,
        req.media_path,
    )
    effective_transcript = (req.transcript or "").strip()
    if not effective_transcript and media_out.get("inferred_transcript"):
        effective_transcript = str(media_out["inferred_transcript"]).strip()
    if not effective_transcript and media_out.get("has_media"):
        effective_transcript = f"Uploaded clip '{req.media_filename or 'media'}' for inspection review."

    # 3. transcribe_and_extract_voice
    extraction, ms = _timed_step(
        "transcribe_and_extract_voice",
        transcribe_and_extract_voice,
        effective_transcript,
        schema,
        req.reference_context,
        dry_run,
    )
    draft_record: dict[str, Any] = dict(extraction["draft_record"])
    field_confidence: dict[str, float] = dict(extraction.get("field_confidence", {}))
    trace.append(
        ToolTraceStep(
            tool_name="transcribe_and_extract_voice",
            status="ok",
            duration_ms=ms,
            summary=f"Extracted {len(draft_record)} structured fields in {mode} mode.",
            output_preview={
                "symptom_category": draft_record.get("symptom_category"),
                "cabin_zone": draft_record.get("cabin_zone"),
                "speed_kmph": draft_record.get("speed_kmph"),
            },
        )
    )

    if media_out.get("has_media") and media_out.get("media_context_notes"):
        draft_record["media_context_notes"] = media_out["media_context_notes"]
        field_confidence["media_context_notes"] = 0.88
    trace.append(
        ToolTraceStep(
            tool_name="analyze_media_context",
            status="ok",
            duration_ms=media_ms,
            summary=(
                "Merged multimodal clip context into draft record."
                if media_out.get("has_media")
                else "No clip attached; skipped media analysis."
            ),
            output_preview={
                "has_media": media_out.get("has_media", False),
                "transcribed_from_media": bool(media_out.get("inferred_transcript")),
            },
        )
    )

    # 4. validate_structured_record
    validation, ms = _timed_step(
        "validate_structured_record",
        validate_structured_record,
        draft_record,
        schema,
    )
    issues = [ValidationIssue(**item) for item in validation["issues"]]
    trace.append(
        ToolTraceStep(
            tool_name="validate_structured_record",
            status="ok" if validation["is_valid"] else "warning",
            duration_ms=ms,
            summary=(
                "Draft passed strict JSON Schema validation."
                if validation["is_valid"]
                else f"Found {len(issues)} schema validation issue(s)."
            ),
            output_preview={"is_valid": validation["is_valid"], "issue_count": len(issues)},
        )
    )

    # 5. request_human_confirmation
    confirm_out, ms = _timed_step(
        "request_human_confirmation",
        request_human_confirmation,
        draft_record,
        field_confidence,
        validation["issues"],
    )
    trace.append(
        ToolTraceStep(
            tool_name="request_human_confirmation",
            status="awaiting_human",
            duration_ms=ms,
            summary="Paused for human review / barge-in correction before commit.",
            output_preview={"low_confidence_fields": confirm_out["low_confidence_fields"]},
        )
    )

    session = DraftSessionResponse(
        session_id=f"SES-{uuid.uuid4().hex[:8].upper()}",
        schema_id=req.schema_id,
        mode=mode,
        status="awaiting_confirmation",
        transcript=req.transcript,
        draft_record=draft_record,
        field_confidence=field_confidence,
        validation_issues=issues,
        confirmation_prompt=confirm_out["confirmation_prompt"],
        tool_trace=trace,
        created_at=utc_now_iso(),
    )
    return store.save_session(session)


def run_barge_in_revision(session_id: str, req: ReviseSessionRequest) -> DraftSessionResponse:
    """Apply a voice/text barge-in correction to an existing pending session."""
    session = store.get_session(session_id)
    if session is None:
        raise KeyError(f"Session '{session_id}' not found.")

    schema = load_domain_schema(session.schema_id)
    dry_run = settings.effective_dry_run

    merged = dict(session.draft_record)
    if req.edited_fields:
        merged.update(req.edited_fields)

    if dry_run:
        # Re-run deterministic parser on correction text and patch only high-confidence matches
        re_ext = transcribe_and_extract_voice(
            transcript=req.correction_text,
            schema=schema,
            reference_context=None,
            dry_run=True,
        )
        patched = re_ext["draft_record"]
        patch_conf = re_ext["field_confidence"]
        for field, conf in patch_conf.items():
            if field in {"observation_summary", "recommended_check"}:
                continue
            if conf >= 0.80:
                merged[field] = patched[field]
                session.field_confidence[field] = conf
        if session.schema_id == "vehicle_road_test":
            merged["observation_summary"] = (
                f"Observed {str(merged.get('symptom_category', '')).replace('_', ' ')} near "
                f"{str(merged.get('cabin_zone', '')).replace('_', ' ')} at ~{int(merged.get('speed_kmph', 0))} km/h "
                f"on {str(merged.get('route_surface', '')).replace('_', ' ')} "
                f"(severity {merged.get('severity', 3)}/5, {str(merged.get('reproducibility', 'intermittent')).replace('_', ' ')})."
            )
        elif "observation_summary" in patched:
            merged["observation_summary"] = patched["observation_summary"]
    else:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        prompt = (
            "Update the existing draft record using the user's barge-in correction while strictly "
            "conforming to the JSON Schema. Return ONLY the updated JSON record object.\n\n"
            f"SCHEMA:\n{json.dumps(schema)}\n\n"
            f"CURRENT DRAFT:\n{json.dumps(merged)}\n\n"
            f"USER CORRECTION:\n{req.correction_text}"
        )
        resp = client.models.generate_content(
            model=settings.gemini_flash_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        merged = json.loads(resp.text)

    validation = validate_structured_record(merged, schema)
    issues = [ValidationIssue(**i) for i in validation["issues"]]
    confirm_out = request_human_confirmation(merged, session.field_confidence, validation["issues"])

    session.draft_record = merged
    session.validation_issues = issues
    session.confirmation_prompt = confirm_out["confirmation_prompt"]
    session.transcript = f"{session.transcript} [Correction: {req.correction_text}]"
    session.tool_trace.append(
        ToolTraceStep(
            tool_name="transcribe_and_extract_voice",
            status="ok",
            duration_ms=5,
            summary=f"Applied barge-in correction: '{req.correction_text[:60]}'",
            output_preview={"is_valid": validation["is_valid"]},
        )
    )
    return store.save_session(session)


def run_confirmation_commit(
    session_id: str,
    record: dict[str, Any],
    confirmed_by: str,
) -> tuple[ConfirmedRecord, DraftSessionResponse]:
    """Validate final human-edited record and execute Tool 6 (`commit_and_export_record`)."""
    session = store.get_session(session_id)
    if session is None:
        raise KeyError(f"Session '{session_id}' not found.")

    schema = load_domain_schema(session.schema_id)
    validation = validate_structured_record(record, schema)
    if not validation["is_valid"]:
        msgs = "; ".join(f"{i['field']}: {i['message']}" for i in validation["issues"])
        raise ValueError(f"Schema validation failed: {msgs}")

    result, ms = _timed_step(
        "commit_and_export_record",
        commit_and_export_record,
        session_id,
        session.schema_id,
        record,
        session.transcript,
        confirmed_by,
        session.mode,
    )
    confirmed = ConfirmedRecord(**result["record"])

    session.status = "confirmed"
    session.draft_record = record
    session.validation_issues = []
    session.tool_trace.append(
        ToolTraceStep(
            tool_name="commit_and_export_record",
            status="ok",
            duration_ms=ms,
            summary=f"Committed record {confirmed.record_id} to local store.",
            output_preview={"record_id": confirmed.record_id},
        )
    )
    store.save_session(session)
    return confirmed, session
