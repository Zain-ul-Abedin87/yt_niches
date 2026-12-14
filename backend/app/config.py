"""Environment-based configuration. Secrets come from env vars / .env only."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="YTI_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    youtube_api_key: str = Field(default="", repr=False)
    database_url: str = "sqlite:///data/yti.db"
    daily_quota_budget: int = Field(default=9000, ge=0)
    search_daily_budget: int = Field(default=100, ge=0)
    search_unit_cost: int = Field(default=100, ge=1)
    # YouTube API Developer Policies: non-authorized statistics may not be kept
    # longer than 30 days unless Google approves you under the derived-metrics
    # policy. Snapshots older than this are purged on every run.
    snapshot_retention_days: int = Field(default=30, ge=1)
    recent_uploads_per_channel: int = Field(default=50, ge=1, le=500)
    log_level: str = "INFO"
    http_timeout_seconds: float = 20.0

    def resolved_database_url(self) -> str:
        """Make relative SQLite paths relative to the repo root, not the CWD."""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            raw = self.database_url[len(prefix):]
            if raw and raw != ":memory:" and not Path(raw).is_absolute():
                path = REPO_ROOT / raw
                path.parent.mkdir(parents=True, exist_ok=True)
                return f"{prefix}{path.as_posix()}"
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
