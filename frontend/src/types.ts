export interface HealthInfo {
  status: string;
  mode: "dry-run" | "live";
  flash_model: string;
  live_model: string;
  api_key_configured: boolean;
  available_schemas: string[];
}

export interface SchemaSummary {
  schema_id: string;
  title: string;
  version: string;
  description: string;
  required_fields: string[];
  total_fields: number;
}

export interface JsonSchemaProperty {
  type: string | string[];
  title?: string;
  description?: string;
  enum?: string[];
  minimum?: number;
  maximum?: number;
  minLength?: number;
  default?: unknown;
}

export interface DomainSchema {
  schema_id: string;
  title: string;
  version: string;
  description: string;
  required: string[];
  properties: Record<string, JsonSchemaProperty>;
}

export interface ToolTraceStep {
  tool_name: string;
  status: "ok" | "warning" | "error" | "awaiting_human";
  duration_ms: number;
  summary: string;
  output_preview: Record<string, unknown>;
}

export interface ValidationIssue {
  field: string;
  message: string;
  severity: "error" | "warning";
}

export interface DraftSession {
  session_id: string;
  schema_id: string;
  mode: "dry-run" | "live";
  status: "awaiting_confirmation" | "confirmed";
  transcript: string;
  draft_record: Record<string, unknown>;
  field_confidence: Record<string, number>;
  validation_issues: ValidationIssue[];
  confirmation_prompt: string;
  tool_trace: ToolTraceStep[];
  created_at: string;
}

export interface ConfirmedRecord {
  record_id: string;
  session_id: string;
  schema_id: string;
  mode: "dry-run" | "live";
  confirmed_by: string;
  confirmed_at: string;
  transcript: string;
  data: Record<string, unknown>;
}
