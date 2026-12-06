"""Runtime configuration for TrackLog AI backend."""

from __future__ import annotations

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tracklog_dry_run: bool = True
    gemini_api_key: str = ""
    gemini_flash_model: str = "gemini-3.5-flash-lite"
    gemini_live_model: str = "gemini-2.5-flash-native-audio-preview-09-2025"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def schemas_dir(self) -> Path:
        return REPO_ROOT / "schemas"

    @property
    def data_dir(self) -> Path:
        path = REPO_ROOT / "backend" / "data"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_dry_run(self) -> bool:
        """Use dry-run when explicitly enabled or when no API key is configured."""
        if os.environ.get("TRACKLOG_FORCE_DRY_RUN", "").lower() in {"1", "true", "yes"}:
            return True
        if self.tracklog_dry_run:
            return True
        return not bool(self.gemini_api_key.strip())


settings = Settings()
