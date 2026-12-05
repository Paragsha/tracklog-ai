import React from "react";
import { Cpu } from "lucide-react";
import type { ToolTraceStep } from "../types";

interface AgentTracePanelProps {
  trace: ToolTraceStep[];
}

export const AgentTracePanel: React.FC<AgentTracePanelProps> = ({ trace }) => {
  return (
    <section className="card" style={{ marginBottom: 20 }}>
      <div className="card-header">
        <h2 className="card-title">
          <Cpu size={18} /> Google ADK 6-Tool Execution Trace
        </h2>
        <span className="muted">{trace.length} tool call(s)</span>
      </div>

      {trace.length === 0 ? (
        <p className="muted">
          Tool trace will appear here showing each strict-schema ADK step:
          <code> load_domain_schema</code> →{" "}
          <code>transcribe_and_extract_voice</code> →{" "}
          <code>analyze_media_context</code> →{" "}
          <code>validate_structured_record</code> →{" "}
          <code>request_human_confirmation</code> →{" "}
          <code>commit_and_export_record</code>.
        </p>
      ) : (
        <div className="trace-list">
          {trace.map((step, idx) => (
            <div key={`${step.tool_name}-${idx}`} className="trace-step">
              <div className="trace-head">
                <span className="trace-name">
                  {idx + 1}. {step.tool_name}
                </span>
                <span className="muted">
                  {step.status.toUpperCase()} · {step.duration_ms} ms
                </span>
              </div>
              <div>{step.summary}</div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
};
