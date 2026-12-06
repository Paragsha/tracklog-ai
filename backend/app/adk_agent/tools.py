"""Six strict-schema Google ADK tools for TrackLog AI.

Each tool is a plain typed Python function with a clear docstring so it can be:
1. Registered directly as a Google ADK `FunctionTool` in `Agent(tools=[...])`.
2. Executed deterministically in `--dry-run` mode for offline demos and unit tests.
"""

from __future__ import annotations

import base64
import json
import re
import uuid
from pathlib import Path
from typing import Any, Optional

from app.config import settings
from app.models import ConfirmedRecord, utc_now_iso
from app.storage import store

try:
    import jsonschema
except ImportError:  # pragma: no cover - fallback when jsonschema isn't installed
    jsonschema = None


# ---------------------------------------------------------------------------
# Tool 1: load_domain_schema
# ---------------------------------------------------------------------------
def load_domain_schema(schema_id: str = "vehicle_road_test") -> dict[str, Any]:
    """Load a plug-and-play JSON Schema definition from the `schemas/` directory."""
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", schema_id)
    schema_path = settings.schemas_dir / f"{safe_id}.schema.json"
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema '{schema_id}' not found at {schema_path}")
    with schema_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def list_available_schemas() -> list[dict[str, Any]]:
    """Return metadata summaries for all `*.schema.json` files in `schemas/`."""
    summaries: list[dict[str, Any]] = []
    if not settings.schemas_dir.exists():
        return summaries
    for path in sorted(settings.schemas_dir.glob("*.schema.json")):
        with path.open("r", encoding="utf-8") as fh:
            schema = json.load(fh)
        props = schema.get("properties", {})
        summaries.append(
            {
                "schema_id": schema.get("schema_id", path.stem.replace(".schema", "")),
                "title": schema.get("title", path.stem),
                "version": schema.get("version", "1.0.0"),
                "description": schema.get("description", ""),
                "required_fields": schema.get("required", []),
                "total_fields": len(props),
            }
        )
    return summaries


# ---------------------------------------------------------------------------
# Tool 2: transcribe_and_extract_voice
# ---------------------------------------------------------------------------
def _dry_run_extract_vehicle_road_test(
    transcript: str,
    reference_context: Optional[str] = None,
) -> tuple[dict[str, Any], dict[str, float]]:
    """Deterministic Indian-English / Hinglish shorthand parser for --dry-run mode."""
    combined = f"{reference_context or ''} {transcript}".strip()
    lower = combined.lower()

    # 1. Vehicle / Test Unit ID (supports TEST-UNIT-04, PROTOTYPE-B, or alphanumeric codes like F260 / A12)
    unit_match = re.search(
        r"\b(test[-_\s]?unit[-_\s]?\d+|prototype[-_\s]?[a-z0-9]+|unit[-_\s]?[a-z0-9]+|car[-_\s]?\d+|[a-z]\d{2,4})\b",
        combined,
        flags=re.IGNORECASE,
    )
    vehicle_id = (
        re.sub(r"\s+", "-", unit_match.group(1).upper())
        if unit_match
        else "UNSPECIFIED"
    )
    vehicle_conf = 0.95 if unit_match else 0.45

    # 2. Speed (km/h) — do NOT fabricate a speed if none was mentioned
    speed_match = re.search(r"(\d{1,3})\s*(?:kmph|km/h|kph|km\s*per\s*hour)\b", lower)
    if not speed_match:
        speed_match = re.search(r"\b(?:at|around|speed|near)\s*(\d{1,3})\b", lower)
    if not speed_match:
        speed_match = re.search(r"\b(\d{2,3})\s*(?:pe|par)\b", lower)
    speed_kmph: Optional[float] = float(speed_match.group(1)) if speed_match else None
    speed_conf = 0.95 if speed_match else 0.40

    # 3. Road surface — default to 'unspecified' rather than guessing coarse_asphalt
    surface_rules = [
        ("cobblestone", ["cobble", "paver", "belgian"]),
        ("speed_breaker", ["speed breaker", "bump", "breaker", "hump"]),
        ("pothole_patch", ["pothole", "gaddha", "broken patch", "undulation", "bad road"]),
        ("coarse_asphalt", ["coarse", "rough asphalt", "rough road", "kaccha"]),
        ("highway_expansion_joint", ["expansion joint", "bridge joint", "flyover joint"]),
        ("gravel", ["gravel", "loose stone", "mud"]),
        ("smooth_asphalt", ["smooth", "highway", "expressway", "tarmac"]),
    ]
    route_surface = "unspecified"
    surface_conf = 0.40
    for enum_val, keywords in surface_rules:
        if any(k in lower for k in keywords):
            route_surface = enum_val
            surface_conf = 0.92
            break

    # 4. Symptom category (supports Hinglish acoustic terms like khad-khad, kat-kat, chu-chu)
    symptom_rules = [
        ("rattle", ["rattle", "rattling", "khad", "kat-kat", "kat kat", "loose plastic", "tik-tik"]),
        ("squeak", ["squeak", "chirp", "chu-chu", "creak"]),
        ("buzz", ["buzz", "buzzing", "humming", "vibrate", "bzzz"]),
        ("thump", ["thump", "clunk", "dhad", "knock", "thud"]),
        ("wind_noise", ["wind", "whistle", "hawa", "air leak"]),
        ("road_boom", ["boom", "booming", "cavity", "drone"]),
        ("drivetrain_vibration", ["drivetrain", "gearbox", "clutch", "steering vibration", "judder"]),
        ("brake_squeal", ["brake", "squeal", "braking"]),
    ]
    symptom_category = "other"
    symptom_conf = 0.50
    for enum_val, keywords in symptom_rules:
        if any(k in lower for k in keywords):
            symptom_category = enum_val
            symptom_conf = 0.94
            break

    # 5. Cabin zone (includes seats and latch/striker zones)
    zone_rules = [
        ("second_row_seat_lh", ["second row seat lh", "2nd row seat lh", "second row lh", "rear seat lh", "rear left seat"]),
        ("second_row_seat_rh", ["second row seat rh", "2nd row seat rh", "second row rh", "rear seat rh", "rear right seat"]),
        ("front_seat_lh", ["front seat lh", "passenger seat", "co-driver seat", "front left seat"]),
        ("front_seat_rh", ["front seat rh", "driver seat", "front right seat"]),
        ("third_row_seat", ["third row", "3rd row"]),
        ("seat_latch_striker", ["latch and striker", "seat latch", "striker", "seatback latch"]),
        ("front_left_door", ["front left door", "fl door", "left front door", "passenger door", "co-driver door"]),
        ("front_right_door", ["front right door", "fr door", "driver door", "right front door"]),
        ("rear_left_door", ["rear left door", "rl door", "back left door"]),
        ("rear_right_door", ["rear right door", "rr door", "back right door"]),
        ("a_pillar_left", ["left a-pillar", "left a pillar", "lh a-pillar", "a pillar left"]),
        ("a_pillar_right", ["right a-pillar", "right a pillar", "rh a-pillar", "a pillar right"]),
        ("b_pillar", ["b-pillar", "b pillar", "seatbelt pillar"]),
        ("instrument_panel", ["dashboard", "dash", "instrument panel", "ip ", "glovebox", "glove box"]),
        ("center_console", ["center console", "centre console", "armrest", "gear console"]),
        ("headliner_sunroof", ["sunroof", "headliner", "roof"]),
        ("tailgate_boot", ["tailgate", "boot", "dicky", "trunk", "hatch"]),
        ("underbody_suspension", ["suspension", "underbody", "strut", "shock", "lower arm"]),
        ("engine_bay", ["engine", "bonnet", "hood"]),
    ]
    cabin_zone = "other"
    zone_conf = 0.45
    for enum_val, keywords in zone_rules:
        if any(k in lower for k in keywords):
            cabin_zone = enum_val
            zone_conf = 0.93
            break

    # 6. Severity (1-5)
    sev_match = re.search(r"(?:severity|sev|rating)\s*(?:is|of|:|=)?\s*([1-5])\b", lower)
    if sev_match:
        severity = int(sev_match.group(1))
        sev_conf = 0.96
    elif any(k in lower for k in ["severe", "loud", "bahut zyada", "critical", "unacceptable"]):
        severity = 4
        sev_conf = 0.82
    elif any(k in lower for k in ["mild", "slight", "halka", "faint", "minor"]):
        severity = 2
        sev_conf = 0.82
    else:
        severity = 3
        sev_conf = 0.65

    # 7. Reproducibility
    if any(k in lower for k in ["every time", "always", "har baar", "consistent", "repeatable"]):
        reproducibility = "always"
    elif any(k in lower for k in ["once", "ek baar", "single"]):
        reproducibility = "single_occurrence"
    else:
        reproducibility = "intermittent"

    # 8. Normalized engineering summary
    speed_part = f" at ~{int(speed_kmph)} km/h" if speed_kmph is not None else ""
    surface_part = f" on {route_surface.replace('_', ' ')}" if route_surface != "unspecified" else ""
    latch_hint = " (latch/striker interface)" if "latch" in lower or "striker" in lower else ""
    summary = (
        f"Observed {symptom_category.replace('_', ' ')} near {cabin_zone.replace('_', ' ')}{latch_hint}"
        f"{speed_part}{surface_part} (severity {severity}/5, {reproducibility.replace('_', ' ')})."
    )

    # 9. Recommended follow-up check
    recommended_check = (
        "Inspect seatback latch mechanism, striker alignment, and apply felt/grease isolation test."
        if "latch" in lower or "striker" in lower
        else f"Inspect fasteners, trim clips, and weather-stripping around {cabin_zone.replace('_', ' ')}."
    )

    record: dict[str, Any] = {
        "vehicle_id": vehicle_id,
        "route_surface": route_surface,
        "speed_kmph": speed_kmph,
        "symptom_category": symptom_category,
        "cabin_zone": cabin_zone,
        "severity": severity,
        "reproducibility": reproducibility,
        "observation_summary": summary,
        "recommended_check": recommended_check,
    }
    confidence = {
        "vehicle_id": vehicle_conf,
        "route_surface": surface_conf,
        "speed_kmph": speed_conf,
        "symptom_category": symptom_conf,
        "cabin_zone": zone_conf,
        "severity": sev_conf,
        "reproducibility": 0.85,
        "observation_summary": 0.91,
        "recommended_check": 0.84,
    }
    return record, confidence


def _dry_run_extract_facility_maintenance(
    transcript: str,
    reference_context: Optional[str] = None,
) -> tuple[dict[str, Any], dict[str, float]]:
    """Deterministic dry-run parser for `facility_maintenance` schema."""
    combined = f"{reference_context or ''} {transcript}".strip()
    lower = combined.lower()

    asset_match = re.search(
        r"\b((?:ahu|hvac|gen|pump|chiller|panel|db|motor|lift)[-\s]?\d+[a-z]?)\b",
        combined,
        flags=re.IGNORECASE,
    )
    asset_id = re.sub(r"\s+", "-", asset_match.group(1).upper()) if asset_match else "ASSET-01"

    zone_rules = [
        ("rooftop_hvac", ["rooftop", "terrace", "ahu", "chiller"]),
        ("electrical_room", ["electrical room", "panel room", "switchgear", "transformer"]),
        ("basement_utilities", ["basement", "pump room", "sump", "utility"]),
        ("production_floor", ["production", "shop floor", "assembly floor"]),
        ("warehouse_bay", ["warehouse", "bay", "storage", "rack"]),
        ("loading_dock", ["loading dock", "dispatch", "dock"]),
        ("office_wing", ["office", "conference", "lobby"]),
    ]
    facility_zone = "production_floor"
    zone_conf = 0.62
    for enum_val, kws in zone_rules:
        if any(k in lower for k in kws):
            facility_zone = enum_val
            zone_conf = 0.93
            break

    issue_rules = [
        ("water_leak", ["leak", "water", "paani", "dripping", "seepage"]),
        ("abnormal_vibration", ["vibrat", "shaking", "rattle", "bearing"]),
        ("overheating", ["overheat", "hot", "garam", "thermal", "smoke"]),
        ("electrical_fault", ["spark", "trip", "breaker", "short", "voltage", "electrical"]),
        ("air_pressure_drop", ["pressure drop", "compressor", "pneumatic", "air leak"]),
        ("lighting_failure", ["light", "flicker", "lamp", "dark"]),
        ("structural_damage", ["crack", "broken", "railing", "ceiling", "floor tile"]),
    ]
    issue_category = "other"
    issue_conf = 0.60
    for enum_val, kws in issue_rules:
        if any(k in lower for k in kws):
            issue_category = enum_val
            issue_conf = 0.94
            break

    if any(k in lower for k in ["critical", "urgent", "immediate", "emergency", "turant", "danger"]):
        priority = "critical"
        prio_conf = 0.92
    elif any(k in lower for k in ["high", "severe", "major", "fast"]):
        priority = "high"
        prio_conf = 0.88
    elif any(k in lower for k in ["low", "minor", "routine"]):
        priority = "low"
        prio_conf = 0.85
    else:
        priority = "medium"
        prio_conf = 0.72

    safety_hazard = any(
        k in lower
        for k in ["hazard", "unsafe", "slip", "spark", "fire", "shock", "emergency", "danger", "safety"]
    )
    summary = (
        f"{issue_category.replace('_', ' ').title()} reported on {asset_id} in "
        f"{facility_zone.replace('_', ' ')} (priority: {priority}, "
        f"safety hazard: {'yes' if safety_hazard else 'no'})."
    )
    recommended_action = (
        f"Isolate {asset_id} and dispatch maintenance technician to {facility_zone.replace('_', ' ')}."
        if safety_hazard
        else f"Schedule inspection of {asset_id} in {facility_zone.replace('_', ' ')}."
    )

    record = {
        "asset_id": asset_id,
        "facility_zone": facility_zone,
        "issue_category": issue_category,
        "priority": priority,
        "safety_hazard": safety_hazard,
        "observation_summary": summary,
        "recommended_action": recommended_action,
    }
    confidence = {
        "asset_id": 0.95 if asset_match else 0.55,
        "facility_zone": zone_conf,
        "issue_category": issue_conf,
        "priority": prio_conf,
        "safety_hazard": 0.90 if safety_hazard else 0.80,
        "observation_summary": 0.91,
        "recommended_action": 0.84,
    }
    return record, confidence


def _dry_run_extract_manufacturing_qa(
    transcript: str,
    reference_context: Optional[str] = None,
) -> tuple[dict[str, Any], dict[str, float]]:
    """Deterministic dry-run parser for `manufacturing_qa` schema."""
    combined = f"{reference_context or ''} {transcript}".strip()
    lower = combined.lower()

    batch_match = re.search(
        r"\b((?:line|lot|batch)[-\s]?[a-z0-9]+)\b",
        combined,
        flags=re.IGNORECASE,
    )
    batch_id = re.sub(r"\s+", "-", batch_match.group(1).upper()) if batch_match else "LINE-01"

    station_rules = [
        ("incoming_qc", ["incoming", "iqc", "receiving"]),
        ("stamping_press", ["stamp", "press", "die"]),
        ("weld_cell", ["weld", "spot weld", "robot cell"]),
        ("paint_booth", ["paint", "primer", "booth", "clearcoat"]),
        ("trim_assembly", ["trim", "assembly", "sub-assembly", "torque"]),
        ("final_eol_test", ["eol", "end of line", "final test", "final qc"]),
        ("packaging", ["pack", "carton", "dispatch"]),
    ]
    station_name = "trim_assembly"
    station_conf = 0.60
    for enum_val, kws in station_rules:
        if any(k in lower for k in kws):
            station_name = enum_val
            station_conf = 0.93
            break

    defect_rules = [
        ("surface_scratch", ["scratch", "scuff", "dent", "mark"]),
        ("dimensional_out_of_spec", ["dimension", "tolerance", "gap", "out of spec", "oversize", "mm"]),
        ("misalignment", ["misalign", "skew", "offset", "flushness"]),
        ("missing_fastener", ["missing", "bolt", "screw", "clip", "fastener"]),
        ("paint_run_or_bubble", ["paint run", "bubble", "orange peel", "peel", "sag"]),
        ("weld_spatter", ["spatter", "porosity", "cold weld", "weld"]),
        ("functional_fail", ["fail", "not working", "no power", "sensor error"]),
    ]
    defect_category = "other"
    defect_conf = 0.58
    for enum_val, kws in defect_rules:
        if any(k in lower for k in kws):
            defect_category = enum_val
            defect_conf = 0.94
            break

    sev_match = re.search(r"(?:severity|sev|rating)\s*(?:is|of|:|=)?\s*([1-5])\b", lower)
    severity = int(sev_match.group(1)) if sev_match else (4 if "stop" in lower or "hold" in lower else 3)

    qty_match = re.search(r"\b(\d{1,4})\s*(?:units?|pcs|pieces|parts)\b", lower)
    affected_qty = int(qty_match.group(1)) if qty_match else 1

    disp_rules = [
        ("line_stop", ["line stop", "stop line", "andon", "halt"]),
        ("quarantine_hold", ["quarantine", "hold", "contain", "block"]),
        ("scrap", ["scrap", "reject", "discard"]),
        ("use_as_is", ["use as is", "concession", "accept"]),
        ("rework", ["rework", "touch up", "fix", "refit"]),
    ]
    disposition = "quarantine_hold" if severity >= 4 else "rework"
    disp_conf = 0.72
    for enum_val, kws in disp_rules:
        if any(k in lower for k in kws):
            disposition = enum_val
            disp_conf = 0.93
            break

    summary = (
        f"Detected {defect_category.replace('_', ' ')} on {batch_id} at "
        f"{station_name.replace('_', ' ')} ({affected_qty} unit(s), severity {severity}/5, "
        f"disposition: {disposition.replace('_', ' ')})."
    )
    recommended_action = f"Audit jig/tooling at {station_name.replace('_', ' ')} and verify next 5 units on {batch_id}."

    record = {
        "batch_or_line_id": batch_id,
        "station_name": station_name,
        "defect_category": defect_category,
        "severity": severity,
        "affected_qty": affected_qty,
        "disposition": disposition,
        "observation_summary": summary,
        "recommended_action": recommended_action,
    }
    confidence = {
        "batch_or_line_id": 0.95 if batch_match else 0.55,
        "station_name": station_conf,
        "defect_category": defect_conf,
        "severity": 0.95 if sev_match else 0.74,
        "affected_qty": 0.94 if qty_match else 0.60,
        "disposition": disp_conf,
        "observation_summary": 0.91,
        "recommended_action": 0.85,
    }
    return record, confidence


def _dry_run_extract_generic(
    transcript: str,
    schema: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, float]]:
    """Fallback dry-run extractor for any custom user-supplied schema.json."""
    record: dict[str, Any] = {}
    confidence: dict[str, float] = {}
    for key, prop in schema.get("properties", {}).items():
        if key not in schema.get("required", []) and "default" not in prop:
            continue
        if "default" in prop:
            record[key] = prop["default"]
            confidence[key] = 0.70
        elif "enum" in prop and prop["enum"]:
            record[key] = prop["enum"][0]
            confidence[key] = 0.65
        elif prop.get("type") == "boolean":
            record[key] = False
            confidence[key] = 0.65
        elif prop.get("type") in {"integer", "number"}:
            record[key] = prop.get("minimum", 1)
            confidence[key] = 0.65
        else:
            record[key] = transcript[:180]
            confidence[key] = 0.75
    return record, confidence


def transcribe_and_extract_voice(
    transcript: str,
    schema: dict[str, Any],
    reference_context: Optional[str] = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Extract a schema-conformant draft record from 10-20s voice transcript (English/Hinglish)."""
    if dry_run:
        schema_id = schema.get("schema_id", "vehicle_road_test")
        if schema_id == "vehicle_road_test":
            record, confidence = _dry_run_extract_vehicle_road_test(transcript, reference_context)
        elif schema_id == "facility_maintenance":
            record, confidence = _dry_run_extract_facility_maintenance(transcript, reference_context)
        elif schema_id == "manufacturing_qa":
            record, confidence = _dry_run_extract_manufacturing_qa(transcript, reference_context)
        else:
            record, confidence = _dry_run_extract_generic(transcript, schema)
        return {
            "mode": "dry-run",
            "draft_record": record,
            "field_confidence": confidence,
        }

    # Live Gemini Flash structured extraction
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    prompt = (
        "You are TrackLog AI. Convert the following field voice narration (which may contain "
        "Indian English or Hinglish shorthand) and optional reference context into a strict JSON object "
        "matching the target JSON Schema. Return ONLY a JSON object with two keys: "
        "`draft_record` (matching the target schema properties) and `field_confidence` "
        "(mapping each field name to a float between 0.0 and 1.0).\n\n"
        f"TARGET SCHEMA:\n{json.dumps(schema, indent=2)}\n\n"
        f"REFERENCE CONTEXT:\n{reference_context or 'None'}\n\n"
        f"VOICE TRANSCRIPT:\n{transcript}"
    )

    response = client.models.generate_content(
        model=settings.gemini_flash_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        ),
    )
    parsed = json.loads(response.text)
    raw_conf = parsed.get("field_confidence", {})
    normalized_conf: dict[str, float] = {}
    if isinstance(raw_conf, dict):
        for k, v in raw_conf.items():
            normalized_conf[str(k)] = _coerce_confidence(v)
    return {
        "mode": "live",
        "draft_record": parsed.get("draft_record", parsed),
        "field_confidence": normalized_conf,
    }


# ---------------------------------------------------------------------------
# Tool 3: analyze_media_context
# ---------------------------------------------------------------------------
def analyze_media_context(
    media_filename: Optional[str] = None,
    media_mime_type: Optional[str] = None,
    media_base64: Optional[str] = None,
    dry_run: bool = True,
    media_path: Optional[str] = None,
) -> dict[str, Any]:
    """Extract visual/audio context (and speech transcript if present) from an attached clip.

    Uses the Gemini Files API (`client.files.upload`) in live mode for large clips (`media_path`),
    and inline `Part.from_bytes` for small base64 payloads.
    """
    if not media_filename and not media_base64 and not media_path:
        return {"has_media": False, "media_context_notes": None, "inferred_transcript": None}

    if dry_run:
        return {
            "has_media": True,
            "media_context_notes": (
                f"[dry-run clip analysis] Attached '{media_filename or 'clip'}' "
                f"({media_mime_type or 'media/unknown'}): visual/acoustic context ready. "
                "Switch to live Gemini mode to transcribe speech and analyze video frames directly."
            ),
            "inferred_transcript": None,
        }

    from google import genai
    from google.genai import types
    import time as _time

    client = genai.Client(api_key=settings.gemini_api_key)
    uploaded_file = None
    media_part: Any = None

    try:
        if media_path and Path(media_path).exists():
            uploaded_file = client.files.upload(file=media_path)
            while getattr(uploaded_file, "state", None) and str(uploaded_file.state).endswith("PROCESSING"):
                _time.sleep(1.5)
                uploaded_file = client.files.get(name=uploaded_file.name)
            media_part = uploaded_file
        elif media_base64:
            raw_bytes = base64.b64decode(media_base64)
            media_part = types.Part.from_bytes(
                data=raw_bytes,
                mime_type=media_mime_type or "video/mp4",
            )
        else:
            return {
                "has_media": True,
                "media_context_notes": f"Clip '{media_filename}' referenced (no bytes uploaded).",
                "inferred_transcript": None,
            }

        prompt = (
            "Analyze this field inspection video/audio clip. Return ONLY a JSON object with two keys: "
            "`inferred_transcript` (verbatim transcription of any spoken narration in English/Hinglish, "
            "or empty string if none) and `media_context_notes` (1-2 concise technical sentences "
            "describing key visual/acoustic evidence such as sound localization or component movement)."
        )
        response = client.models.generate_content(
            model=settings.gemini_flash_model,
            contents=[media_part, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        parsed = json.loads(response.text)
        return {
            "has_media": True,
            "media_context_notes": str(parsed.get("media_context_notes", "")).strip(),
            "inferred_transcript": str(parsed.get("inferred_transcript", "")).strip() or None,
        }
    finally:
        if uploaded_file is not None:
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Tool 4: validate_structured_record
# ---------------------------------------------------------------------------
def validate_structured_record(
    record: dict[str, Any],
    schema: dict[str, Any],
) -> dict[str, Any]:
    """Validate a candidate structured record strictly against the active JSON Schema."""
    issues: list[dict[str, str]] = []

    if jsonschema is not None:
        validator = jsonschema.Draft202012Validator(schema)
        for err in sorted(validator.iter_errors(record), key=lambda e: list(e.path)):
            field_name = ".".join(str(p) for p in err.path) or "record"
            issues.append(
                {
                    "field": field_name,
                    "message": err.message,
                    "severity": "error",
                }
            )
    else:  # Lightweight fallback if jsonschema isn't installed
        for req in schema.get("required", []):
            if req not in record or record[req] in (None, ""):
                issues.append(
                    {
                        "field": req,
                        "message": f"'{req}' is a required property",
                        "severity": "error",
                    }
                )
        props = schema.get("properties", {})
        for k, v in record.items():
            if k not in props and schema.get("additionalProperties") is False:
                issues.append(
                    {
                        "field": k,
                        "message": f"Unexpected property '{k}'",
                        "severity": "error",
                    }
                )
            elif k in props and "enum" in props[k] and v not in props[k]["enum"]:
                issues.append(
                    {
                        "field": k,
                        "message": f"Value '{v}' is not one of {props[k]['enum']}",
                        "severity": "error",
                    }
                )

    return {
        "is_valid": len(issues) == 0,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# Tool 5: request_human_confirmation
# ---------------------------------------------------------------------------
def _coerce_confidence(val: Any) -> float:
    """Safely coerce model-returned confidence values (float, numeric string, or label) to [0.0, 1.0]."""
    if isinstance(val, (int, float)):
        return max(0.0, min(1.0, float(val)))
    if isinstance(val, str):
        s = val.strip().lower().rstrip("%")
        label_map = {"high": 0.92, "medium": 0.72, "med": 0.72, "low": 0.45}
        if s in label_map:
            return label_map[s]
        try:
            num = float(s)
            return max(0.0, min(1.0, num / 100.0 if num > 1.0 else num))
        except ValueError:
            return 0.65
    return 0.65


def request_human_confirmation(
    draft_record: dict[str, Any],
    field_confidence: dict[str, Any],
    validation_issues: list[dict[str, str]],
) -> dict[str, Any]:
    """Generate a concise spoken/visual confirmation prompt highlighting low-confidence or invalid fields."""
    low_conf = [k for k, v in field_confidence.items() if _coerce_confidence(v) < 0.75]
    if "observation_summary" in draft_record and draft_record["observation_summary"]:
        base = f"Ready to log: {draft_record['observation_summary']}"
    else:
        highlights = ", ".join(
            f"{k.replace('_', ' ')}={v}"
            for k, v in list(draft_record.items())[:4]
        )
        base = f"Ready to log draft ({highlights})."
    if validation_issues:
        fields = ", ".join(i["field"] for i in validation_issues)
        prompt = f"{base} Please fix validation issues on: {fields} before confirming."
    elif low_conf:
        prompt = f"{base} Please verify inferred fields ({', '.join(low_conf)}) or say a correction."
    else:
        prompt = f"{base} Confirm to save, or speak/type a barge-in correction."

    return {
        "status": "awaiting_human",
        "confirmation_prompt": prompt,
        "low_confidence_fields": low_conf,
    }


# ---------------------------------------------------------------------------
# Tool 6: commit_and_export_record
# ---------------------------------------------------------------------------
def commit_and_export_record(
    session_id: str,
    schema_id: str,
    record: dict[str, Any],
    transcript: str,
    confirmed_by: str = "field_inspector",
    mode: str = "dry-run",
) -> dict[str, Any]:
    """Persist a human-confirmed, schema-validated record and return export metadata."""
    confirmed = ConfirmedRecord(
        record_id=f"REC-{uuid.uuid4().hex[:8].upper()}",
        session_id=session_id,
        schema_id=schema_id,
        mode="dry-run" if mode == "dry-run" else "live",
        confirmed_by=confirmed_by,
        confirmed_at=utc_now_iso(),
        transcript=transcript,
        data=record,
    )
    store.append_record(confirmed)
    return {
        "record": confirmed.model_dump(),
        "export_urls": {
            "json": f"/api/records/export?format=json&schema_id={schema_id}",
            "csv": f"/api/records/export?format=csv&schema_id={schema_id}",
        },
    }


ALL_ADK_TOOLS = [
    load_domain_schema,
    transcribe_and_extract_voice,
    analyze_media_context,
    validate_structured_record,
    request_human_confirmation,
    commit_and_export_record,
]
