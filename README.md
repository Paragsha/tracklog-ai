# TrackLog AI

**Open-source, schema-driven voice-to-record agentic PWA built with Google Gemini & Google ADK.**

TrackLog AI converts 10–20 second field voice narrations (including Indian English / Hinglish shorthand), optional short video/audio clips, and reference context into validated, human-confirmed structured records (`JSON` / `CSV`) driven by any plug-and-play `schema.json`.

![TrackLog AI Architecture](docs/architecture.svg)

> **100% Clean-Room Open-Source:** Ships with 3 vendor-neutral JSON Schema presets out of the box—swap or drop in any custom `*.schema.json` in `schemas/` without changing pipeline or UI code.

## Plug-and-Play Schemas (`schemas/`)

| Schema ID | Domain | Key Fields |
| :--- | :--- | :--- |
| `vehicle_road_test` | Vehicle Road Test Inspection | `vehicle_id`, `route_surface`, `speed_kmph`, `symptom_category`, `cabin_zone`, `severity`, `reproducibility` |
| `facility_maintenance` | Facility & Field Maintenance Audit | `asset_id`, `facility_zone`, `issue_category`, `priority`, `safety_hazard`, `observation_summary` |
| `manufacturing_qa` | Manufacturing Quality Inspection | `batch_or_line_id`, `station_name`, `defect_category`, `severity`, `affected_qty`, `disposition` |

## Architecture Highlights

- **Frontend PWA (`frontend/`)**: Installable React + TypeScript + Vite PWA (`manifest.json`, `sw.js`, 192px/512px icons) with:
  - **Bidirectional `/ws/live` Audio Panel**: 16 kHz mono PCM16 mic streaming (`liveAudio.ts`), 24 kHz PCM16 playback queue, automatic local RMS VAD barge-in interrupt, and a 1-click **Simulate PCM + Barge-In Demo** button.
  - **Schema-Driven Review & Table**: Dynamically adapts form fields (strings, numbers, enums, booleans), confidence pills, barge-in revisions, and confirmed-record table columns to the active `schema.json`.
- **Backend (`backend/`)**: Python FastAPI + **Google ADK (`google-adk`)** 6-tool pipeline:
  1. `load_domain_schema`
  2. `transcribe_and_extract_voice`
  3. `analyze_media_context`
  4. `validate_structured_record` (JSON Schema Draft 2020-12)
  5. `request_human_confirmation` (mandatory human gate)
  6. `commit_and_export_record` (JSONL store + CSV/JSON export)
  - Includes `build_google_adk_agent()` + `build_adk_runner()` (`InMemoryRunner`) for live ADK agent execution alongside deterministic 6-tool gating so no unconfirmed or invalid record can ever be committed.
- **Dual Execution Mode**:
  - `--dry-run`: Offline deterministic extraction (supports Indian English & Hinglish shorthand across all 3 schemas + generic fallback), WebSocket PCM + barge-in simulation, strict validation, and real CSV/JSON export—zero API key required.
  - **Live Mode**: Uses `google-genai` (`client.aio.live.connect` for `/ws/live` + Flash structured JSON extraction + multimodal clip analysis) and `google-adk` via `.env`.

## Quick Start (`--dry-run` Mode — No API Key Needed)

### 1. Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env
python -m app.main --dry-run
```

### 2. Frontend PWA
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. See [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) for the 60-second hackathon walkthrough.

## Live Gemini API & ADK Verification

1. Edit `.env` at the repo root:
   ```env
   GEMINI_API_KEY=your_actual_key_here
   TRACKLOG_DRY_RUN=false
   GEMINI_FLASH_MODEL=gemini-3.5-flash-lite
   GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-09-2025
   ```
2. Run the 1-command live smoke test (Flash extraction + ADK `InMemoryRunner` + Gemini Live WebSocket handshake):
   ```bash
   cd backend
   .venv/bin/python scripts/smoke_live.py
   ```
3. Start the backend in live mode:
   ```bash
   cd backend
   .venv/bin/python -m app.main
   ```

## Running Automated Tests
```bash
cd backend
.venv/bin/pytest -v
```

## API Endpoints
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service status, active mode (`dry-run` or `live`), and configured models |
| `GET` | `/api/schemas` | List available plug-and-play domain schemas |
| `GET` | `/api/schemas/{schema_id}` | Fetch full JSON schema definition |
| `POST` | `/api/sessions/extract` | Run ADK extraction + media context + validation pipeline (returns draft + 5-step trace) |
| `POST` | `/api/sessions/{session_id}/revise` | Apply voice/text barge-in correction to a pending draft record |
| `POST` | `/api/sessions/{session_id}/confirm` | Human confirmation gate: validate and commit structured record |
| `GET` | `/api/records` | List confirmed records (optional `?schema_id=...`) |
| `GET` | `/api/records/export?format=csv\|json` | Export confirmed records as CSV or JSON |
| `WS` | `/ws/live` | Bidirectional 16 kHz PCM audio streaming & voice barge-in endpoint |

## License
MIT — see [`LICENSE`](LICENSE).
