import pytest
from pydantic import ValidationError
import os
from pathlib import Path
import subprocess
import sys

from app.core.config import Settings


@pytest.mark.parametrize("name,value", [
    ("DATABASE_STARTUP_ATTEMPTS", "0"),
    ("DATABASE_STARTUP_ATTEMPTS", "-1"),
    ("DATABASE_STARTUP_TIMEOUT_SECONDS", "0"),
    ("DATABASE_STARTUP_TIMEOUT_SECONDS", "-1"),
])
def test_startup_settings_reject_nonpositive_environment_values(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL="postgresql+psycopg://localhost/example",
            SECRET_KEY="test",
            OPERATOR_PASSWORD="valid-test-password",
        )


def test_invalid_settings_at_startup_print_one_readable_line():
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://localhost/unused",
        "SECRET_KEY": "test-only",
        "OPERATOR_PASSWORD": "valid-test-password",
        "DATABASE_STARTUP_ATTEMPTS": "0",
        "BACKUP_RETENTION_COUNT": "-1",
    }
    result = subprocess.run(
        [sys.executable, "-m", "app.main"],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert len(result.stderr.strip().splitlines()) == 1
    assert "DATABASE_STARTUP_ATTEMPTS" in result.stderr
    assert "BACKUP_RETENTION_COUNT" in result.stderr
    assert "greater than or equal to 1" in result.stderr
    assert "Traceback" not in result.stderr
