import React, { useEffect, useState } from "react";
import { AudioWaveform, ShieldCheck } from "lucide-react";
import { api } from "./api";
import { AgentTracePanel } from "./components/AgentTracePanel";
import { LiveVoicePanel } from "./components/LiveVoicePanel";
import { RecordReviewCard } from "./components/RecordReviewCard";
import { RecordsTable } from "./components/RecordsTable";
import { VoiceCaptureCard } from "./components/VoiceCaptureCard";
import type {
  ConfirmedRecord,
  DomainSchema,
  DraftSession,
  HealthInfo,
  SchemaSummary,
} from "./types";

export default function App() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [schemas, setSchemas] = useState<SchemaSummary[]>([]);
  const [activeSchemaId, setActiveSchemaId] = useState("vehicle_road_test");
  const [schema, setSchema] = useState<DomainSchema | null>(null);
  const [session, setSession] = useState<DraftSession | null>(null);
  const [records, setRecords] = useState<ConfirmedRecord[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [h, list] = await Promise.all([
          api.getHealth(),
          api.listSchemas(),
        ]);
        setHealth(h);
        setSchemas(list);
        if (list.length > 0 && !list.some((s) => s.schema_id === activeSchemaId)) {
          setActiveSchemaId(list[0].schema_id);
        }
      } catch (err) {
        setError(
          `Backend unreachable on /api/health. Start FastAPI first (${
            err instanceof Error ? err.message : String(err)
          }).`
        );
      }
    })();
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const [detail, recs] = await Promise.all([
          api.getSchema(activeSchemaId),
          api.listRecords(activeSchemaId),
        ]);
        setSchema(detail);
        setRecords(recs);
      } catch {
        // handled by health banner
      }
    })();
  }, [activeSchemaId]);

  const handleExtract = async (payload: {
    transcript: string;
    referenceContext: string;
    mediaFile?: File;
  }) => {
    setBusy(true);
    setError(null);
    try {
      const draft = payload.mediaFile
        ? await api.extractSessionMedia({
            schema_id: activeSchemaId,
            file: payload.mediaFile,
            transcript: payload.transcript || undefined,
            reference_context: payload.referenceContext || undefined,
          })
        : await api.extractSession({
            schema_id: activeSchemaId,
            transcript: payload.transcript,
            reference_context: payload.referenceContext || undefined,
          });
      setSession(draft);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRevise = async (
    correctionText: string,
    editedFields: Record<string, unknown>
  ) => {
    if (!session) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.reviseSession(session.session_id, {
        correction_text: correctionText,
        edited_fields: editedFields,
      });
      setSession(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async (
    record: Record<string, unknown>,
    confirmedBy: string
  ) => {
    if (!session) return;
    setBusy(true);
    setError(null);
    try {
      const confirmed = await api.confirmSession(session.session_id, {
        record,
        confirmed_by: confirmedBy,
      });
      setRecords((prev) => [confirmed, ...prev]);
      setSession((prev) =>
        prev
          ? {
              ...prev,
              status: "confirmed",
              draft_record: record,
              validation_issues: [],
              tool_trace: [
                ...prev.tool_trace,
                {
                  tool_name: "commit_and_export_record",
                  status: "ok",
                  duration_ms: 4,
                  summary: `Committed ${confirmed.record_id} to local store.`,
                  output_preview: { record_id: confirmed.record_id },
                },
              ],
            }
          : null
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <AudioWaveform size={22} />
          </div>
          <div>
            <h1>TrackLog AI</h1>
            <p>Schema-driven voice-to-record PWA · Google Gemini &amp; ADK</p>
          </div>
        </div>

        <div className="badges">
          {schemas.length > 0 && (
            <select
              aria-label="Active Domain Schema"
              value={activeSchemaId}
              onChange={(e) => {
                setActiveSchemaId(e.target.value);
                setSession(null);
              }}
              style={{ width: "auto", padding: "6px 10px", fontSize: "0.82rem" }}
            >
              {schemas.map((s) => (
                <option key={s.schema_id} value={s.schema_id}>
                  Schema: {s.title}
                </option>
              ))}
            </select>
          )}

          <span
            className={`badge ${
              health?.mode === "live" ? "live" : "dry-run"
            }`}
          >
            <ShieldCheck size={14} />
            {health
              ? health.mode === "live"
                ? `LIVE (${health.flash_model})`
                : "DRY-RUN MOCK MODE"
              : "Connecting..."}
          </span>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}

      <LiveVoicePanel
        schemaId={activeSchemaId}
        onDraftReceived={(draft) => {
          setSession(draft);
          setError(null);
        }}
      />

      <div className="grid-2">
        <VoiceCaptureCard
          schemaId={activeSchemaId}
          loading={busy}
          onExtract={handleExtract}
        />
        <RecordReviewCard
          schema={schema}
          session={session}
          busy={busy}
          onRevise={handleRevise}
          onConfirm={handleConfirm}
        />
      </div>

      <AgentTracePanel trace={session?.tool_trace ?? []} />

      <RecordsTable
        records={records}
        schemaId={activeSchemaId}
        schema={schema}
      />
    </div>
  );
}
