"""Local JSONL persistence and JSON/CSV export for TrackLog AI."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Optional

from app.config import settings
from app.models import ConfirmedRecord, DraftSessionResponse


class LocalStore:
    """Thread-safe lightweight local storage for pending sessions and confirmed records."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = data_dir or settings.data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.records_file = self.data_dir / "confirmed_records.jsonl"
        self._sessions: dict[str, DraftSessionResponse] = {}

    def save_session(self, session: DraftSessionResponse) -> DraftSessionResponse:
        self._sessions[session.session_id] = session
        return session

    def get_session(self, session_id: str) -> Optional[DraftSessionResponse]:
        return self._sessions.get(session_id)

    def append_record(self, record: ConfirmedRecord) -> ConfirmedRecord:
        with self.records_file.open("a", encoding="utf-8") as fh:
            fh.write(record.model_dump_json() + "\n")
        return record

    def list_records(self, schema_id: Optional[str] = None) -> list[ConfirmedRecord]:
        if not self.records_file.exists():
            return []
        records: list[ConfirmedRecord] = []
        with self.records_file.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = ConfirmedRecord.model_validate_json(line)
                if schema_id is None or rec.schema_id == schema_id:
                    records.append(rec)
        return list(reversed(records))

    def export_json(self, schema_id: Optional[str] = None) -> str:
        records = [r.model_dump() for r in self.list_records(schema_id=schema_id)]
        return json.dumps(records, indent=2, ensure_ascii=False)

    def export_csv(self, schema_id: Optional[str] = None, schema_fields: Optional[list[str]] = None) -> str:
        records = self.list_records(schema_id=schema_id)
        meta_cols = ["record_id", "schema_id", "mode", "confirmed_by", "confirmed_at"]
        data_cols: list[str] = list(schema_fields or [])
        if not data_cols:
            seen: set[str] = set()
            for r in records:
                for k in r.data.keys():
                    if k not in seen:
                        seen.add(k)
                        data_cols.append(k)

        fieldnames = meta_cols + data_cols + ["transcript"]
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for r in records:
            row: dict[str, Any] = {
                "record_id": r.record_id,
                "schema_id": r.schema_id,
                "mode": r.mode,
                "confirmed_by": r.confirmed_by,
                "confirmed_at": r.confirmed_at,
                "transcript": r.transcript,
            }
            row.update(r.data)
            writer.writerow(row)
        return buf.getvalue()


store = LocalStore()
