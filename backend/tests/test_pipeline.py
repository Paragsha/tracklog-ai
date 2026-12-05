"""End-to-end tests for TrackLog AI --dry-run pipeline."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["TRACKLOG_FORCE_DRY_RUN"] = "true"

from app.main import app  # noqa: E402
from app.storage import store  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_store(tmp_path: Path) -> None:
    store.data_dir = tmp_path
    store.records_file = tmp_path / "confirmed_records.jsonl"
    store._sessions.clear()


client = TestClient(app)


def test_health_and_schema_listing() -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["mode"] == "dry-run"
    assert "vehicle_road_test" in body["available_schemas"]

    schemas = client.get("/api/schemas")
    assert schemas.status_code == 200
    assert any(s["schema_id"] == "vehicle_road_test" for s in schemas.json())


def test_extract_hinglish_revise_confirm_and_export() -> None:
    # 1. Extract from Hinglish shorthand + attached clip
    resp = client.post(
        "/api/sessions/extract",
        json={
            "schema_id": "vehicle_road_test",
            "transcript": (
                "Test unit 04 pe 65 kmph pe rough asphalt aate hi front left door se "
                "khad-khad rattle aa raha hai, severity 4, har baar repeat ho raha hai."
            ),
            "reference_context": "Dry tarmac, 29C",
            "media_filename": "cabin_clip_01.mp4",
            "media_mime_type": "video/mp4",
        },
    )
    assert resp.status_code == 200
    draft = resp.json()
    assert draft["status"] == "awaiting_confirmation"
    assert len(draft["tool_trace"]) == 5
    rec = draft["draft_record"]
    assert rec["vehicle_id"] == "TEST-UNIT-04"
    assert rec["speed_kmph"] == 65.0
    assert rec["symptom_category"] == "rattle"
    assert rec["cabin_zone"] == "front_left_door"
    assert rec["severity"] == 4
    assert rec["reproducibility"] == "always"
    assert "media_context_notes" in rec

    # 2. Barge-in correction: change severity to 3 and speed to 70 kmph
    rev = client.post(
        f"/api/sessions/{draft['session_id']}/revise",
        json={"correction_text": "Actually speed 70 kmph tha and severity 3"},
    )
    assert rev.status_code == 200
    revised = rev.json()
    assert revised["draft_record"]["speed_kmph"] == 70.0
    assert revised["draft_record"]["severity"] == 3

    # 3. Human confirmation gate
    conf = client.post(
        f"/api/sessions/{draft['session_id']}/confirm",
        json={"record": revised["draft_record"], "confirmed_by": "Prashant"},
    )
    assert conf.status_code == 200
    confirmed = conf.json()
    assert confirmed["record_id"].startswith("REC-")
    assert confirmed["data"]["severity"] == 3

    # 4. CSV & JSON export
    csv_resp = client.get("/api/records/export?format=csv&schema_id=vehicle_road_test")
    assert csv_resp.status_code == 200
    assert "TEST-UNIT-04" in csv_resp.text
    assert "front_left_door" in csv_resp.text

    json_resp = client.get("/api/records/export?format=json&schema_id=vehicle_road_test")
    assert json_resp.status_code == 200
    assert len(json_resp.json()) == 1


def test_confirm_rejects_invalid_schema_values() -> None:
    resp = client.post(
        "/api/sessions/extract",
        json={
            "schema_id": "vehicle_road_test",
            "transcript": "Unit 02 squeak near sunroof at 40 kmph on speed breaker",
        },
    )
    session_id = resp.json()["session_id"]
    bad_record = dict(resp.json()["draft_record"])
    bad_record["severity"] = 99  # violates maximum: 5

    conf = client.post(
        f"/api/sessions/{session_id}/confirm",
        json={"record": bad_record},
    )
    assert conf.status_code == 422
