import logging
import os
from pathlib import Path
import subprocess
import sys

import pytest
from psycopg import errors
from sqlalchemy.exc import IntegrityError, ProgrammingError, SQLAlchemyError

from app.api.v1.invoices import get_invoice_service
from app.core.config import settings
from app.db import schema_revision
from app.db.session import get_db
from app.db.schema_revision import SchemaStatus
from app.main import app, configure_logging, lifespan, logger, recover_database, run_server


class Engine:
    async def dispose(self):
        pass


@pytest.fixture(autouse=True)
def capture_app_logs(caplog, monkeypatch):
    monkeypatch.setattr(logger, "propagate", False)
    logger.addHandler(caplog.handler)
    yield
    logger.removeHandler(caplog.handler)


def test_logging_uses_configured_level_and_stdout(monkeypatch):
    import io
    import sys

    class Output(io.StringIO):
        flushes = 0

        def flush(self):
            self.flushes += 1
            super().flush()

    output = Output()
    monkeypatch.setattr(settings, "LOG_LEVEL", "DEBUG")
    with monkeypatch.context() as context:
        context.setattr(sys, "stdout", output)
        configure_logging()
        logger.info("startup test")
    assert logger.name == "app.main"
    assert "app.main startup test" in output.getvalue()
    assert output.flushes >= 1


def test_production_server_uses_selector_loop(monkeypatch):
    import asyncio

    options = {}

    def run(coroutine, **kwargs):
        options.update(kwargs)
        coroutine.close()

    monkeypatch.setattr(asyncio, "run", run)
    run_server()
    assert options["loop_factory"] is asyncio.SelectorEventLoop


def test_run_server_reads_host_and_port_from_environment(monkeypatch):
    import asyncio

    options = {}

    class Config:
        def __init__(self, _app, **kwargs):
            options.update(kwargs)

    class Server:
        def __init__(self, _config):
            pass

        async def serve(self):
            pass

    import uvicorn
    monkeypatch.setattr(uvicorn, "Config", Config)
    monkeypatch.setattr(uvicorn, "Server", Server)
    monkeypatch.setattr(asyncio, "run", lambda coroutine, **_kwargs: coroutine.close())
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("PORT", "8123")
    monkeypatch.setattr(settings, "OPERATOR_PASSWORD", "test-password")
    run_server()
    assert options["host"] == "0.0.0.0"
    assert options["port"] == 8123


@pytest.mark.skipif(sys.platform != "win32", reason="Windows event loop policy regression")
def test_importing_app_switches_proactor_policy_before_database_layer():
    backend = Path(__file__).resolve().parents[1]
    code = """import asyncio
import sys
asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
import app.main
policy = asyncio.get_event_loop_policy()
assert isinstance(policy, asyncio.WindowsSelectorEventLoopPolicy), type(policy).__name__
print(type(policy).__name__)
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=backend, capture_output=True, text=True,
        env=os.environ.copy(), timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "WindowsSelectorEventLoopPolicy" in result.stdout


@pytest.mark.asyncio
async def test_recovery_logs_when_database_becomes_ready(monkeypatch, caplog):
    async def ready():
        return SchemaStatus(("head",), ("head",))

    async def no_delay(_seconds):
        pass

    monkeypatch.setattr("app.main.wait_for_schema", ready)
    monkeypatch.setattr("app.main.asyncio.sleep", no_delay)
    monkeypatch.setattr(app.state, "schema_status", SchemaStatus(("old",), ("head",)), raising=False)
    with caplog.at_level(logging.INFO, logger="app.main"):
        await recover_database(app)
    assert caplog.text.count("Database is ready; API routes are available.") == 1


@pytest.mark.asyncio
async def test_stale_schema_starts_degraded_and_blocks_api(client, monkeypatch):
    async def stale():
        return SchemaStatus(("old",), ("head",))

    monkeypatch.setattr("app.main.wait_for_schema", stale)
    monkeypatch.setattr("app.main.engine", Engine())
    monkeypatch.setattr(app.state, "schema_status", None, raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
    async with lifespan(app):
        health = await client.get("/health")
        assert health.status_code == 503
        assert health.json()["schema_revision"] == "old"
        assert health.json()["expected_revision"] == "head"
        response = await client.get("/api/v1/invoices")
        assert response.status_code == 503
        assert "alembic upgrade head" in response.json()["detail"]
        assert (await client.get("/api/v1/settings/reporting")).status_code == 503


@pytest.mark.asyncio
async def test_startup_retries_connection_and_bounds_attempts(monkeypatch):
    calls = []

    async def unavailable():
        calls.append(1)
        raise OSError("database not ready")

    async def no_delay(_seconds):
        pass

    monkeypatch.setattr(schema_revision, "read_schema_status", unavailable)
    monkeypatch.setattr(schema_revision.asyncio, "sleep", no_delay)
    monkeypatch.setattr(settings, "DATABASE_STARTUP_ATTEMPTS", 3)
    status = await schema_revision.wait_for_schema()
    assert len(calls) == 3
    assert not status.ready and status.current is None


@pytest.mark.asyncio
async def test_skipped_schema_check_warns_and_is_visible_in_health(client, monkeypatch, caplog):
    monkeypatch.setattr(settings, "SKIP_SCHEMA_REVISION_CHECK", True)
    monkeypatch.setattr("app.main.engine", Engine())
    monkeypatch.setattr(app.state, "schema_status", None, raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
    with caplog.at_level(logging.WARNING, logger="app.main"):
        async with lifespan(app):
            assert app.state.schema_status.skipped
    assert "SKIP_SCHEMA_REVISION_CHECK" in caplog.text

    class Session:
        async def execute(self, _statement):
            pass

        async def run_sync(self, _function):
            return ("old",)

    monkeypatch.setitem(app.dependency_overrides, get_db, Session)
    response = await client.get("/health")
    assert response.status_code == 503
    assert response.json()["schema_check_skipped"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("error,status,detail", [
    (SQLAlchemyError("database details"), 500, "A database error occurred."),
    (ProgrammingError(None, None, errors.UndefinedColumn("missing")), 500,
     "The database schema may be out of date. Run alembic upgrade head."),
    (ProgrammingError(None, None, errors.UndefinedTable("missing")), 500,
     "The database schema may be out of date. Run alembic upgrade head."),
    (IntegrityError(None, None, errors.UniqueViolation("duplicate")), 409,
     "A database constraint was violated."),
])
async def test_unhandled_database_error_is_classified_and_logged(client, monkeypatch, caplog, error, status, detail):
    class BrokenService:
        async def list_invoices(self, **_kwargs):
            raise error

    monkeypatch.setitem(app.dependency_overrides, get_invoice_service, BrokenService)
    with caplog.at_level(logging.ERROR, logger="app.main"):
        response = await client.get("/api/v1/invoices")
    assert response.status_code == status
    assert response.json() == {"detail": detail}
    assert "database details" not in response.text
    assert any(record.exc_info for record in caplog.records)
