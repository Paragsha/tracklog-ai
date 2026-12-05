import React from "react";
import { Download, Table2 } from "lucide-react";
import { api } from "../api";
import type { ConfirmedRecord } from "../types";

interface RecordsTableProps {
  records: ConfirmedRecord[];
  schemaId: string;
}

export const RecordsTable: React.FC<RecordsTableProps> = ({
  records,
  schemaId,
}) => {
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
            download="tracklog_records.csv"
          >
            <Download size={14} /> Export CSV
          </a>
          <a
            className="btn-link"
            href={api.exportUrl("json", schemaId)}
            download="tracklog_records.json"
          >
            <Download size={14} /> Export JSON
          </a>
        </div>
      </div>

      {records.length === 0 ? (
        <p className="muted">
          No confirmed records yet. Confirm a draft above to save and export.
        </p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Record ID</th>
                <th>Unit</th>
                <th>Speed</th>
                <th>Surface</th>
                <th>Symptom</th>
                <th>Zone</th>
                <th>Sev</th>
                <th>Summary</th>
                <th>Mode</th>
              </tr>
            </thead>
            <tbody>
              {records.map((rec) => (
                <tr key={rec.record_id}>
                  <td>
                    <code>{rec.record_id}</code>
                  </td>
                  <td>{String(rec.data.vehicle_id ?? "-")}</td>
                  <td>{String(rec.data.speed_kmph ?? "-")} km/h</td>
                  <td>{String(rec.data.route_surface ?? "-").replace(/_/g, " ")}</td>
                  <td>{String(rec.data.symptom_category ?? "-").replace(/_/g, " ")}</td>
                  <td>{String(rec.data.cabin_zone ?? "-").replace(/_/g, " ")}</td>
                  <td>{String(rec.data.severity ?? "-")}/5</td>
                  <td>{String(rec.data.observation_summary ?? "")}</td>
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
