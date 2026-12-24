"""Application configuration loaded from environment variables."""

from pathlib import Path
import sys
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError, field_validator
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
    PORT: int = Field(default=8000, ge=1, le=65535)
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
    RATE_PRIMARY_URL: str = "https://api.frankfurter.dev/v2/providers/cbe/rates"
    RATE_FALLBACK_URL: str = "https://open.er-api.com/v6/latest/USD"
    RATE_TIMEOUT_SECONDS: float = Field(default=6, ge=5, le=8)
    RATE_SCHEDULE_ENABLED: bool = True
    RATE_FETCH_HOUR: int = Field(default=14, ge=0, le=22)
    RATE_RETRY_HOUR: int = Field(default=16, ge=1, le=23)

    DATABASE_URL: str  # e.g. postgresql+psycopg://user:pass@host:5432/db
    ECHO_SQL: bool = False

    # ── Security ─────────────────────────────────────────────────────────
    SECRET_KEY: str


def parse_port(value: str | int) -> int:
    try:
        port = int(value)
        if not 1 <= port <= 65535:
            raise ValueError
        return port
    except (ValueError, TypeError):
        raise ValueError("PORT must be an integer between 1 and 65535") from None


def load_settings() -> Settings:
    try:
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        problems = [
            f"{'.'.join(map(str, error['loc']))}: {' '.join(error['msg'].split())}"
            for error in exc.errors(include_input=False, include_url=False, include_context=False)
        ]
        print(f"Configuration error: {'; '.join(problems)}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None


# Single, shared instance — import this wherever settings are needed.
settings = load_settings()

