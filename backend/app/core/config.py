"""Application configuration loaded from environment variables."""

import ipaddress
from pathlib import Path
import sys
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve .env relative to the backend root (two levels up from this file).
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


MIN_SECRET_KEY_LENGTH = 32
MIN_OPERATOR_PASSWORD_LENGTH = 12
_PLACEHOLDER_SECRET_KEYS = frozenset({
    "replace-with-a-strong-random-secret",
    "replace_with_a_random_value",
    "change-me",
    "change_me",
    "changeme",
    "secret",
    "your-secret-key",
    "your_secret_key",
    "placeholder",
    "development",
    "dev-secret",
    "test-secret",
})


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
    HOST: str = "127.0.0.1"
    OPERATOR_USERNAME: str = "operator"
    OPERATOR_PASSWORD: str = Field(default="", repr=False)
    ALLOW_NO_AUTH: bool = False
    SESSION_COOKIE_NAME: str = "nile_villas_session"
    SESSION_TTL_SECONDS: int = Field(default=12 * 60 * 60, ge=60, le=7 * 24 * 60 * 60)
    AUTH_STATE_PATH: str = ""

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or len(cleaned) < MIN_SECRET_KEY_LENGTH:
            raise ValueError(f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters long")
        if cleaned.lower() in _PLACEHOLDER_SECRET_KEYS:
            raise ValueError("SECRET_KEY must not be a placeholder value")
        return value

    @field_validator("OPERATOR_USERNAME")
    @classmethod
    def validate_operator_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("OPERATOR_USERNAME must not be empty")
        return cleaned

    @model_validator(mode="after")
    def validate_auth_configuration(self) -> "Settings":
        validate_operator_password(self.OPERATOR_PASSWORD, self.ALLOW_NO_AUTH)
        return self


def is_loopback_host(host: str) -> bool:
    candidate = host.strip().strip("[]").lower()
    if candidate == "localhost":
        return True
    try:
        return ipaddress.ip_address(candidate).is_loopback
    except ValueError:
        return False


def validate_operator_password(password: str, allow_no_auth: bool = False) -> None:
    if not password or not password.strip():
        if allow_no_auth:
            return
        raise ValueError(
            "OPERATOR_PASSWORD is required (set ALLOW_NO_AUTH=1 only for local development)"
        )
    if len(password) < MIN_OPERATOR_PASSWORD_LENGTH:
        raise ValueError(
            f"OPERATOR_PASSWORD must be at least {MIN_OPERATOR_PASSWORD_LENGTH} characters long"
        )


def is_auth_disabled(settings_obj: Settings) -> bool:
    return settings_obj.ALLOW_NO_AUTH and not settings_obj.OPERATOR_PASSWORD.strip()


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
        loaded = Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        problems = [
            f"{'.'.join(map(str, error['loc']))}: {' '.join(error['msg'].split())}"
            if error["loc"]
            else " ".join(error["msg"].split()).removeprefix("Value error, ")
            for error in exc.errors(include_input=False, include_url=False, include_context=False)
        ]
        print(f"Configuration error: {'; '.join(problems)}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
    if is_auth_disabled(loaded):
        print("WARNING: Login is disabled because ALLOW_NO_AUTH=1 is set.", file=sys.stderr, flush=True)
    return loaded


# Single, shared instance — import this wherever settings are needed.
settings = load_settings()

