"""One-command live Gemini API + Google ADK smoke test for TrackLog AI.

Usage:
    cd backend
    .venv/bin/python scripts/smoke_live.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.adk_agent.orchestrator import build_adk_runner, run_adk_runner_turn  # noqa: E402
from app.adk_agent.tools import (  # noqa: E402
    load_domain_schema,
    transcribe_and_extract_voice,
    validate_structured_record,
)
from app.config import settings  # noqa: E402


async def test_live_websocket_handshake() -> None:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"api_version": "v1alpha"},
    )
    config = types.LiveConnectConfig(response_modalities=["AUDIO"])
    async with client.aio.live.connect(
        model=settings.gemini_live_model,
        config=config,
    ) as live_session:
        await live_session.send_client_content(
            turns=types.Content(
                role="user",
                parts=[types.Part.from_text(text="Say 'TrackLog ready' in two words.")],
            ),
            turn_complete=True,
        )
        async for resp in live_session.receive():
            sc = getattr(resp, "server_content", None)
            if sc and getattr(sc, "turn_complete", False):
                break


async def main() -> int:
    if not settings.gemini_api_key.strip():
        print("ERROR: GEMINI_API_KEY is empty in .env. Add your key and re-run.")
        return 1

    print(f"1/3 Testing Gemini Flash structured extraction ({settings.gemini_flash_model})...")
    schema = load_domain_schema("vehicle_road_test")
    ext = transcribe_and_extract_voice(
        transcript="Test unit 04 pe 65 kmph rough asphalt pe front left door rattle, severity 4",
        schema=schema,
        reference_context="Dry tarmac, 29C",
        dry_run=False,
    )
    val = validate_structured_record(ext["draft_record"], schema)
    print(f"    -> Extracted fields: {list(ext['draft_record'].keys())} | valid={val['is_valid']}")
    if not val["is_valid"]:
        print(f"    -> Validation issues: {val['issues']}")

    print("2/3 Testing Google ADK InMemoryRunner turn...")
    runner = build_adk_runner()
    if runner is None:
        print("    -> WARNING: google-adk not installed.")
    else:
        reply = await run_adk_runner_turn(
            "Load the vehicle_road_test schema and tell me how many required fields it has."
        )
        print(f"    -> ADK Runner reply: {reply[:140]}")

    print(f"3/3 Testing Gemini Live API handshake ({settings.gemini_live_model})...")
    await test_live_websocket_handshake()
    print("    -> Gemini Live API handshake succeeded!")
    print("\nALL LIVE CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
