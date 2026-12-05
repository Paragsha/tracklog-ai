import type {
  ConfirmedRecord,
  DomainSchema,
  DraftSession,
  HealthInfo,
  SchemaSummary,
} from "./types";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      // ignore parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<HealthInfo>("/api/health"),
  listSchemas: () => requestJson<SchemaSummary[]>("/api/schemas"),
  getSchema: (schemaId: string) =>
    requestJson<DomainSchema>(`/api/schemas/${encodeURIComponent(schemaId)}`),
  extractSession: (payload: {
    schema_id: string;
    transcript: string;
    reference_context?: string;
    media_filename?: string;
    media_mime_type?: string;
    media_base64?: string;
  }) =>
    requestJson<DraftSession>("/api/sessions/extract", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  extractSessionMedia: async (payload: {
    schema_id: string;
    file: File;
    transcript?: string;
    reference_context?: string;
  }): Promise<DraftSession> => {
    const form = new FormData();
    form.append("file", payload.file);
    form.append("schema_id", payload.schema_id);
    if (payload.transcript) form.append("transcript", payload.transcript);
    if (payload.reference_context) {
      form.append("reference_context", payload.reference_context);
    }
    const res = await fetch("/api/sessions/extract-media", {
      method: "POST",
      body: form,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        detail = body.detail || detail;
      } catch {
        // ignore parse error
      }
      throw new Error(detail);
    }
    return res.json() as Promise<DraftSession>;
  },
  reviseSession: (
    sessionId: string,
    payload: { correction_text: string; edited_fields?: Record<string, unknown> }
  ) =>
    requestJson<DraftSession>(
      `/api/sessions/${encodeURIComponent(sessionId)}/revise`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  confirmSession: (
    sessionId: string,
    payload: { record: Record<string, unknown>; confirmed_by: string }
  ) =>
    requestJson<ConfirmedRecord>(
      `/api/sessions/${encodeURIComponent(sessionId)}/confirm`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  listRecords: (schemaId?: string) =>
    requestJson<ConfirmedRecord[]>(
      schemaId
        ? `/api/records?schema_id=${encodeURIComponent(schemaId)}`
        : "/api/records"
    ),
  exportUrl: (format: "csv" | "json", schemaId?: string) => {
    const params = new URLSearchParams({ format });
    if (schemaId) params.set("schema_id", schemaId);
    return `/api/records/export?${params.toString()}`;
  },
};
