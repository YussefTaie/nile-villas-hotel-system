"""Application configuration loaded from environment variables."""

from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import field_validator
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve .env relative to the backend root (two levels up from this file).
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Central configuration for the Nile Villas system.

    Values are read from environment variables first, then from the `.env`
    file.  Every field without a default is **required** — the application
    will refuse to start if it is missing.
    """

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    # ── General ──────────────────────────────────────────────────────────
    PROJECT_NAME: str = "Nile Villas System"
    API_V1_PREFIX: str = "/api/v1"
    REPORTING_TIMEZONE: str = "Africa/Cairo"
    SKIP_SCHEMA_REVISION_CHECK: bool = False
    DATABASE_STARTUP_ATTEMPTS: int = Field(default=10, ge=1, le=100)
    DATABASE_STARTUP_TIMEOUT_SECONDS: float = Field(default=30, gt=0)
    BACKUP_RETENTION_COUNT: int = Field(default=10, ge=1)
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @field_validator("REPORTING_TIMEZONE")
    @classmethod
    def validate_reporting_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("REPORTING_TIMEZONE must be a valid IANA timezone") from exc
        return value

    # ── Database ─────────────────────────────────────────────────────────
    DATABASE_URL: str  # e.g. postgresql+psycopg://user:pass@host:5432/db
    ECHO_SQL: bool = False

    # ── Security ─────────────────────────────────────────────────────────
    SECRET_KEY: str


# Single, shared instance — import this wherever settings are needed.
settings = Settings()  # type: ignore[call-arg]

