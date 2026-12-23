import logging

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.invoices import get_invoice_service
from app.core.config import settings
from app.db import schema_revision
from app.main import app, lifespan


class Connection:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def run_sync(self, _function):
        return ("old",)


class Engine:
    def connect(self):
        return Connection()

    async def dispose(self):
        pass


@pytest.mark.asyncio
async def test_startup_refuses_mismatched_revision_and_can_be_skipped(monkeypatch):
    monkeypatch.setattr(settings, "SKIP_SCHEMA_REVISION_CHECK", False)
    monkeypatch.setattr(schema_revision, "engine", Engine())
    monkeypatch.setattr(schema_revision, "migration_heads", lambda: ("head",))
    monkeypatch.setattr("app.main.engine", Engine())
    with pytest.raises(RuntimeError, match="old.*head"):
        async with lifespan(app):
            pytest.fail("Startup should have been refused")
    monkeypatch.setattr(schema_revision, "migration_heads", lambda: ("old",))
    async with lifespan(app):
        pass
    monkeypatch.setattr(settings, "SKIP_SCHEMA_REVISION_CHECK", True)
    async with lifespan(app):
        pass


@pytest.mark.asyncio
async def test_unhandled_database_error_is_json_and_logged(client, monkeypatch, caplog):
    class BrokenService:
        async def list_invoices(self, **_kwargs):
            raise SQLAlchemyError("database details")

    monkeypatch.setitem(app.dependency_overrides, get_invoice_service, BrokenService)
    with caplog.at_level(logging.ERROR, logger="app.main"):
        response = await client.get("/api/v1/invoices")
    assert response.status_code == 500
    assert response.json() == {"detail": "A database error occurred. The schema may be out of date."}
    assert "database details" not in response.text
    assert any(record.exc_info for record in caplog.records)
