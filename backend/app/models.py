"""Pydantic request and response schemas for TrackLog AI."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SchemaSummary(BaseModel):
    schema_id: str
    title: str
    version: str
    description: str
    required_fields: list[str]
    total_fields: int


class ToolTraceStep(BaseModel):
    tool_name: str
    status: Literal["ok", "warning", "error", "awaiting_human"]
    duration_ms: int
    summary: str
    output_preview: dict[str, Any] = Field(default_factory=dict)


class ValidationIssue(BaseModel):
    field: str
    message: str
    severity: Literal["error", "warning"] = "error"


class ExtractSessionRequest(BaseModel):
    schema_id: str = "vehicle_road_test"
    transcript: str = Field(
        default="",
        description="10-20s voice transcript (English / Hinglish shorthand); optional when a video/audio clip is attached",
    )
    reference_context: Optional[str] = Field(
        default=None,
        description="Optional test-run header context (e.g., TEST-UNIT-04, dry tarmac, 28C)",
    )
    media_filename: Optional[str] = Field(default=None, description="Optional attached short video/audio clip filename")
    media_mime_type: Optional[str] = Field(default=None)
    media_base64: Optional[str] = Field(default=None, description="Optional base64-encoded clip bytes for small inline clips")
    media_path: Optional[str] = Field(default=None, description="Internal temp path for large multipart video/audio uploads")


class ReviseSessionRequest(BaseModel):
    correction_text: str = Field(..., min_length=2, description="Voice/text barge-in correction from user")
    edited_fields: Optional[dict[str, Any]] = Field(
        default=None,
        description="Optional direct UI form edits to merge before applying correction",
    )


class ConfirmSessionRequest(BaseModel):
    record: dict[str, Any]
    confirmed_by: str = "field_inspector"


class DraftSessionResponse(BaseModel):
    session_id: str
    schema_id: str
    mode: Literal["dry-run", "live"]
    status: Literal["awaiting_confirmation", "confirmed"]
    transcript: str
    draft_record: dict[str, Any]
    field_confidence: dict[str, float]
    validation_issues: list[ValidationIssue]
    confirmation_prompt: str
    tool_trace: list[ToolTraceStep]
    created_at: str


class ConfirmedRecord(BaseModel):
    record_id: str
    session_id: str
    schema_id: str
    mode: Literal["dry-run", "live"]
    confirmed_by: str
    confirmed_at: str
    transcript: str
    data: dict[str, Any]


class HealthResponse(BaseModel):
    status: str
    mode: Literal["dry-run", "live"]
    flash_model: str
    live_model: str
    api_key_configured: bool
    available_schemas: list[str]
