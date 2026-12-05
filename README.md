# TrackLog AI

**Open-source, schema-driven voice-to-record agentic app built with Google Gemini & Google ADK.**

TrackLog AI converts 10–20 second field voice narrations (including Indian English / Hinglish shorthand), optional short video/audio clips, and reference context into validated, human-confirmed structured records (`JSON` / `CSV`) driven by a plug-and-play `schema.json`.

> **Clean-room open-source starter:** Ships with a generic, vendor-neutral `vehicle_road_test.schema.json` preset. Swap in any domain schema (facility audit, manufacturing QA, field inspection) without changing pipeline code.

## Architecture

- **Frontend (`frontend/`)**: React + TypeScript + Vite PWA with 10–20s voice capture (Web Speech API / MediaRecorder + instant demo presets), optional clip attachment, live ADK 6-tool trace viewer, human-in-the-loop review/barge-in correction card, and 1-click JSON/CSV export.
- **Backend (`backend/`)**: Python FastAPI service + Google ADK 6-tool pipeline (`load_domain_schema`, `transcribe_and_extract_voice`, `analyze_media_context`, `validate_structured_record`, `request_human_confirmation`, `commit_and_export_record`).
- **Dual Execution Mode**:
  - `--dry-run` (default for instant local demos & CI): Deterministic mock extraction with realistic Hinglish/shorthand parsing, full schema validation, human confirmation gate, and real JSON/CSV export—zero API key required.
  - **Live Mode**: Uses `google-genai` + `google-adk` with your `GEMINI_API_KEY` from `.env` for real structured extraction and multimodal clip analysis.
- **Schemas (`schemas/`)**: Plug-and-play JSON Schema definitions (`vehicle_road_test.schema.json`).

## Quick Start (`--dry-run` Mode — No API Key Needed)

### 1. Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Copy env template
cp ../.env.example ../.env

# Start FastAPI in --dry-run mode (port 8000)
python -m app.main --dry-run
```

### 2. Frontend PWA
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Use a built-in Hinglish/road-test voice preset or your microphone to test the full voice -> extract -> validate -> confirm -> export loop.

## Switching to Live Gemini API & Google ADK

1. Edit `.env` at the repo root:
   ```env
   GEMINI_API_KEY=your_actual_key_here
   TRACKLOG_DRY_RUN=false
   GEMINI_FLASH_MODEL=gemini-2.5-flash
   GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-09-2025
   ```
2. Restart the backend without `--dry-run`:
   ```bash
   cd backend
   python -m app.main
   ```

## Running Tests
```bash
cd backend
pytest -v
```

## API Endpoints
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service status, active mode (`dry-run` or `live`), and configured models |
| `GET` | `/api/schemas` | List available plug-and-play domain schemas |
| `GET` | `/api/schemas/{schema_id}` | Fetch full JSON schema definition |
| `POST` | `/api/sessions/extract` | Run ADK extraction + media context + validation pipeline (returns draft record + tool trace) |
| `POST` | `/api/sessions/{session_id}/revise` | Apply voice/text barge-in correction to a pending draft record |
| `POST` | `/api/sessions/{session_id}/confirm` | Human confirmation gate: validate and commit structured record |
| `GET` | `/api/records` | List confirmed records |
| `GET` | `/api/records/export?format=csv\|json` | Export confirmed records as CSV or JSON |
| `WS` | `/ws/live` | WebSocket relay endpoint for live voice barge-in sessions |

## License
MIT
