import React, { useEffect, useState } from "react";
import { CheckCircle2, MessageSquareWarning, Send } from "lucide-react";
import type { DomainSchema, DraftSession } from "../types";

interface RecordReviewCardProps {
  schema: DomainSchema | null;
  session: DraftSession | null;
  busy: boolean;
  onRevise: (
    correctionText: string,
    editedFields: Record<string, unknown>
  ) => Promise<void>;
  onConfirm: (
    record: Record<string, unknown>,
    confirmedBy: string
  ) => Promise<void>;
}

export const RecordReviewCard: React.FC<RecordReviewCardProps> = ({
  schema,
  session,
  busy,
  onRevise,
  onConfirm,
}) => {
  const [formData, setFormData] = useState<Record<string, unknown>>({});
  const [correction, setCorrection] = useState("");
  const [inspectorName, setInspectorName] = useState("Field Inspector");

  useEffect(() => {
    if (session) {
      setFormData({ ...session.draft_record });
    }
  }, [session]);

  if (!session || !schema) {
    return (
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">
            <CheckCircle2 size={18} /> 2. Human Confirmation & Schema Review
          </h2>
        </div>
        <p className="muted">
          Run a voice extraction on the left to generate a schema-validated
          draft record for review, barge-in correction, and confirmation.
        </p>
      </section>
    );
  }

  const updateField = (key: string, value: unknown) => {
    setFormData((prev) => ({ ...prev, [key]: value }));
  };

  const handleApplyCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!correction.trim()) return;
    await onRevise(correction.trim(), formData);
    setCorrection("");
  };

  const handleConfirm = async () => {
    await onConfirm(formData, inspectorName.trim() || "field_inspector");
  };

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <CheckCircle2 size={18} /> 2. Human Confirmation Gate
        </h2>
        <span className="badge">{session.session_id}</span>
      </div>

      <div className="prompt-banner">{session.confirmation_prompt}</div>

      {session.validation_issues.length > 0 && (
        <div className="error-banner">
          <strong>Validation issues:</strong>
          <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>
            {session.validation_issues.map((issue, idx) => (
              <li key={idx}>
                <code>{issue.field}</code>: {issue.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="form-grid" style={{ marginBottom: 14 }}>
        {Object.entries(schema.properties).map(([key, prop]) => {
          const isRequired = schema.required.includes(key);
          const conf = session.field_confidence[key];
          const val = formData[key] ?? "";

          return (
            <div
              key={key}
              className="field"
              style={
                key === "observation_summary" ||
                key === "recommended_check" ||
                key === "media_context_notes"
                  ? { gridColumn: "1 / -1" }
                  : undefined
              }
            >
              <label htmlFor={`field-${key}`}>
                {prop.title || key}
                {isRequired ? " *" : ""}
                {typeof conf === "number" && (
                  <span
                    className={`conf-pill ${
                      conf >= 0.75 ? "conf-high" : "conf-low"
                    }`}
                  >
                    {Math.round(conf * 100)}%
                  </span>
                )}
              </label>

              {prop.enum ? (
                <select
                  id={`field-${key}`}
                  value={String(val)}
                  onChange={(e) => updateField(key, e.target.value)}
                >
                  {prop.enum.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt.replace(/_/g, " ")}
                    </option>
                  ))}
                </select>
              ) : prop.type === "boolean" ? (
                <select
                  id={`field-${key}`}
                  value={val ? "true" : "false"}
                  onChange={(e) => updateField(key, e.target.value === "true")}
                >
                  <option value="true">Yes (True)</option>
                  <option value="false">No (False)</option>
                </select>
              ) : prop.type === "integer" ||
                prop.type === "number" ||
                (Array.isArray(prop.type) &&
                  (prop.type.includes("number") ||
                    prop.type.includes("integer"))) ? (
                <input
                  id={`field-${key}`}
                  type="number"
                  min={prop.minimum}
                  max={prop.maximum}
                  placeholder="Not specified"
                  value={val === "" || val === null ? "" : Number(val)}
                  onChange={(e) => {
                    if (e.target.value === "") {
                      updateField(key, null);
                      return;
                    }
                    const isInt =
                      prop.type === "integer" ||
                      (Array.isArray(prop.type) &&
                        prop.type.includes("integer"));
                    const num = isInt
                      ? parseInt(e.target.value, 10)
                      : parseFloat(e.target.value);
                    updateField(key, Number.isNaN(num) ? null : num);
                  }}
                />
              ) : key === "observation_summary" ||
                key === "media_context_notes" ? (
                <textarea
                  id={`field-${key}`}
                  rows={2}
                  value={String(val)}
                  onChange={(e) => updateField(key, e.target.value)}
                />
              ) : (
                <input
                  id={`field-${key}`}
                  value={String(val)}
                  onChange={(e) => updateField(key, e.target.value)}
                />
              )}
            </div>
          );
        })}
      </div>

      <form onSubmit={handleApplyCorrection} className="field">
        <label htmlFor="barge-in">
          <MessageSquareWarning size={13} style={{ verticalAlign: "middle" }} />{" "}
          Voice / Text Barge-In Correction
        </label>
        <div className="btn-row">
          <input
            id="barge-in"
            style={{ flex: 1 }}
            value={correction}
            onChange={(e) => setCorrection(e.target.value)}
            placeholder="e.g., Actually speed 70 kmph tha and severity 3"
          />
          <button type="submit" disabled={busy || !correction.trim()}>
            <Send size={14} /> Apply
          </button>
        </div>
      </form>

      <div className="btn-row" style={{ marginTop: 14 }}>
        <input
          value={inspectorName}
          onChange={(e) => setInspectorName(e.target.value)}
          placeholder="Confirmed by"
          style={{ maxWidth: 200 }}
        />
        <button
          type="button"
          className="btn-success"
          disabled={busy || session.status === "confirmed"}
          onClick={handleConfirm}
          style={{ flex: 1 }}
        >
          <CheckCircle2 size={16} />
          {session.status === "confirmed"
            ? "Record Confirmed & Saved"
            : "Confirm & Commit Record"}
        </button>
      </div>
    </section>
  );
};
