# TrackLog AI — 60-Second Hackathon Demo Script

Use this script for a crisp, zero-fluff judge walkthrough (works identically in `--dry-run` or live Gemini mode).

## Setup (Before Recording)
```bash
# Terminal 1
cd backend && .venv/bin/python -m app.main --dry-run

# Terminal 2
cd frontend && npm run dev
```
Open `http://localhost:5173`.

## 60-Second Flow
1. **0:00–0:10 — Problem & Schema-Driven Hook**
   - Point to the topbar schema selector (`Vehicle Road Test Inspection`) and mode badge.
   - *"Field engineers lose hours turning messy 15-second voice notes into structured logs. TrackLog AI turns voice + optional clips into schema-validated records driven by any plug-and-play `schema.json`."*
2. **0:10–0:25 — Hinglish Voice Capture + Live ADK 6-Tool Trace**
   - Click **"Hinglish Door Rattle (65 km/h)"** (or speak via mic) and click **Extract & Validate Draft**.
   - Show the **Google ADK 6-Tool Execution Trace** pausing cleanly at `5. request_human_confirmation` and the **Human Confirmation Gate** showing extracted fields with confidence pills (`TEST-UNIT-04`, `65 km/h`, `front left door`, `rattle`, `severity 4`).
3. **0:25–0:40 — Bidirectional `/ws/live` + Voice Barge-In**
   - Click **Connect Live WS** → **Simulate PCM + Barge-In Demo** (or speak and interrupt live).
   - Highlight the `[barge-in]` interrupt event and the draft updating live from `95 km/h / sev 3` → `105 km/h / sev 4`.
4. **0:40–0:50 — Confirm & Export**
   - Click **Confirm & Commit Record** → show `6. commit_and_export_record` complete → click **Export CSV**.
5. **0:50–1:00 — Plug-and-Play Domain Switch**
   - Switch the topbar dropdown to **Manufacturing Quality Inspection** or **Facility & Field Maintenance Audit**, click a preset, and extract — showing the form, validation, and table columns adapt automatically with zero code changes.
