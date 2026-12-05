import React from "react";
import { Download, Table2 } from "lucide-react";
import { api } from "../api";
import type { ConfirmedRecord, DomainSchema } from "../types";

interface RecordsTableProps {
  records: ConfirmedRecord[];
  schemaId: string;
  schema: DomainSchema | null;
}

export const RecordsTable: React.FC<RecordsTableProps> = ({
  records,
  schemaId,
  schema,
}) => {
  const columns = schema
    ? Object.entries(schema.properties)
        .filter(([k]) => k !== "recommended_check" && k !== "recommended_action" && k !== "media_context_notes")
        .slice(0, 7)
    : [];

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <Table2 size={18} /> Confirmed Records ({records.length})
        </h2>
        <div className="btn-row">
          <a
            className="btn-link"
            href={api.exportUrl("csv", schemaId)}
            download={`${schemaId}_records.csv`}
          >
            <Download size={14} /> Export CSV
          </a>
          <a
            className="btn-link"
            href={api.exportUrl("json", schemaId)}
            download={`${schemaId}_records.json`}
          >
            <Download size={14} /> Export JSON
          </a>
        </div>
      </div>

      {records.length === 0 ? (
        <p className="muted">
          No confirmed records yet for <code>{schemaId}</code>. Confirm a draft
          above to save and export.
        </p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Record ID</th>
                {columns.map(([key, prop]) => (
                  <th key={key}>{prop.title || key}</th>
                ))}
                <th>Mode</th>
              </tr>
            </thead>
            <tbody>
              {records.map((rec) => (
                <tr key={rec.record_id}>
                  <td>
                    <code>{rec.record_id}</code>
                  </td>
                  {columns.map(([key]) => {
                    const raw = rec.data[key];
                    const display =
                      typeof raw === "boolean"
                        ? raw
                          ? "Yes"
                          : "No"
                        : typeof raw === "string"
                        ? raw.replace(/_/g, " ")
                        : String(raw ?? "-");
                    return <td key={key}>{display}</td>;
                  })}
                  <td>{rec.mode}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
};
