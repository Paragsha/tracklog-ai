"""End-to-end tests for TrackLog AI --dry-run pipeline."""

from __future__ import annotations

import base64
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

    rev = client.post(
        f"/api/sessions/{draft['session_id']}/revise",
        json={"correction_text": "Actually speed 70 kmph tha and severity 3"},
    )
    assert rev.status_code == 200
    revised = rev.json()
    assert revised["draft_record"]["speed_kmph"] == 70.0
    assert revised["draft_record"]["severity"] == 3

    conf = client.post(
        f"/api/sessions/{draft['session_id']}/confirm",
        json={"record": revised["draft_record"], "confirmed_by": "Prashant"},
    )
    assert conf.status_code == 200
    confirmed = conf.json()
    assert confirmed["record_id"].startswith("REC-")
    assert confirmed["data"]["severity"] == 3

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


def test_ws_live_audio_stream_and_barge_in() -> None:
    fake_pcm = base64.b64encode(b"\x00\x01" * 1600).decode("ascii")

    with client.websocket_connect("/ws/live") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["mode"] == "dry-run"
        assert ready["sample_rate"] == 16000

        ws.send_json(
            {
                "type": "start",
                "schema_id": "vehicle_road_test",
                "reference_context": "TEST-UNIT-09, expressway",
            }
        )
        started = ws.receive_json()
        assert started["type"] == "session_started"

        ws.send_json(
            {
                "type": "audio_chunk",
                "data": fake_pcm,
                "mime_type": "audio/pcm;rate=16000",
            }
        )
        ack = ws.receive_json()
        assert ack["type"] == "audio_ack"
        assert ack["chunks"] == 1
        assert ack["bytes"] == 3200

        ws.send_json(
            {
                "type": "audio_end",
                "fallback_transcript": "At 110 kmph on smooth highway, wind whistle near left A-pillar, severity 3",
            }
        )
        tx = ws.receive_json()
        assert tx["type"] == "input_transcript"
        assert tx["is_final"] is True

        draft_msg = ws.receive_json()
        assert draft_msg["type"] == "draft"
        draft = draft_msg["payload"]
        assert draft["draft_record"]["speed_kmph"] == 110.0
        assert draft["draft_record"]["symptom_category"] == "wind_noise"
        assert draft["draft_record"]["cabin_zone"] == "a_pillar_left"

        reply = ws.receive_json()
        assert reply["type"] == "assistant_transcript"

        ws.send_json({"type": "barge_in", "reason": "user_vad"})
        interrupted = ws.receive_json()
        assert interrupted["type"] == "interrupted"
        assert interrupted["reason"] == "user_vad"

        ws.send_json(
            {
                "type": "audio_end",
                "fallback_transcript": "Actually speed 80 kmph and severity 2",
            }
        )
        _ = ws.receive_json()
        revised_msg = ws.receive_json()
        assert revised_msg["type"] == "draft"
        assert revised_msg["payload"]["draft_record"]["speed_kmph"] == 80.0
        assert revised_msg["payload"]["draft_record"]["severity"] == 2
        _ = ws.receive_json()


def test_plug_and_play_facility_and_manufacturing_schemas() -> None:
    schemas = client.get("/api/schemas").json()
    ids = {s["schema_id"] for s in schemas}
    assert {"vehicle_road_test", "facility_maintenance", "manufacturing_qa"}.issubset(ids)

    fac = client.post(
        "/api/sessions/extract",
        json={
            "schema_id": "facility_maintenance",
            "transcript": "AHU-03 in rooftop HVAC has urgent water leak near electrical panel, immediate safety hazard!",
        },
    )
    assert fac.status_code == 200
    fac_draft = fac.json()
    assert fac_draft["validation_issues"] == []
    assert fac_draft["draft_record"]["asset_id"] == "AHU-03"
    assert fac_draft["draft_record"]["issue_category"] == "water_leak"
    assert fac_draft["draft_record"]["priority"] == "critical"
    assert fac_draft["draft_record"]["safety_hazard"] is True

    fac_conf = client.post(
        f"/api/sessions/{fac_draft['session_id']}/confirm",
        json={"record": fac_draft["draft_record"], "confirmed_by": "Site Lead"},
    )
    assert fac_conf.status_code == 200

    qa = client.post(
        "/api/sessions/extract",
        json={
            "schema_id": "manufacturing_qa",
            "transcript": "Line-02 paint booth pe 6 units mein paint run bubble mila hai, severity 4, quarantine hold karo.",
        },
    )
    assert qa.status_code == 200
    qa_draft = qa.json()
    assert qa_draft["validation_issues"] == []
    assert qa_draft["draft_record"]["batch_or_line_id"] == "LINE-02"
    assert qa_draft["draft_record"]["station_name"] == "paint_booth"
    assert qa_draft["draft_record"]["defect_category"] == "paint_run_or_bubble"
    assert qa_draft["draft_record"]["affected_qty"] == 6
    assert qa_draft["draft_record"]["disposition"] == "quarantine_hold"

    qa_conf = client.post(
        f"/api/sessions/{qa_draft['session_id']}/confirm",
        json={"record": qa_draft["draft_record"], "confirmed_by": "QA Engineer"},
    )
    assert qa_conf.status_code == 200
    qa_csv = client.get("/api/records/export?format=csv&schema_id=manufacturing_qa")
    assert qa_csv.status_code == 200
    assert "LINE-02" in qa_csv.text
    assert "paint_run_or_bubble" in qa_csv.text


def test_google_adk_agent_and_runner_wiring() -> None:
    from app.adk_agent.orchestrator import build_adk_runner, build_google_adk_agent

    agent = build_google_adk_agent()
    assert agent is not None
    assert agent.name == "tracklog_ai_agent"
    assert len(agent.tools) == 6

    runner = build_adk_runner()
    assert runner is not None
    assert runner.app_name == "tracklog_ai"


def test_video_only_upload_and_unspoken_fields_not_fabricated() -> None:
    # 1. Alphanumeric unit code + second-row seat LH latch/striker without spoken speed/surface
    resp = client.post(
        "/api/sessions/extract",
        json={
            "schema_id": "vehicle_road_test",
            "transcript": "Unit A260, second row seat LH latch and striker squeak. Localized from latch and striker.",
        },
    )
    assert resp.status_code == 200
    draft = resp.json()
    assert draft["validation_issues"] == []
    rec = draft["draft_record"]
    assert rec["vehicle_id"] == "UNIT-A260"
    assert rec["cabin_zone"] == "second_row_seat_lh"
    assert rec["symptom_category"] == "squeak"
    assert rec["route_surface"] == "unspecified"
    assert rec["speed_kmph"] is None

    # 2. Direct multipart video-only upload (empty transcript)
    mp = client.post(
        "/api/sessions/extract-media",
        data={"schema_id": "vehicle_road_test", "transcript": ""},
        files={"file": ("demo_clip.mp4", b"fake-mp4-bytes", "video/mp4")},
    )
    assert mp.status_code == 200
    mp_draft = mp.json()
    assert mp_draft["validation_issues"] == []
    assert "demo_clip.mp4" in mp_draft["draft_record"]["media_context_notes"]


def test_string_confidence_values_are_coerced() -> None:
    from app.adk_agent.tools import request_human_confirmation

    out = request_human_confirmation(
        draft_record={"observation_summary": "Test note"},
        field_confidence={"vehicle_id": "0.95", "cabin_zone": "low", "speed_kmph": "40%"},
        validation_issues=[],
    )
    assert set(out["low_confidence_fields"]) == {"cabin_zone", "speed_kmph"}
