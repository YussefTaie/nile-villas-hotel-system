import pytest
from pydantic import ValidationError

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
        Settings(_env_file=None, DATABASE_URL="postgresql+psycopg://localhost/example", SECRET_KEY="test")
