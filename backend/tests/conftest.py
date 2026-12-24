"""Shared test fixtures for the Nile Villas Hotel System test suite."""

import asyncio
from collections.abc import AsyncGenerator
import atexit
import os
import sys
import subprocess
import tempfile
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Ensure app.main can be imported in test environments whose local .env omits OPERATOR_PASSWORD.
os.environ.setdefault("OPERATOR_PASSWORD", "test-suite-operator-password-123")
os.environ.setdefault("SECRET_KEY", "unit-test-only-random-secret-key-0123456789abcdef")
_test_auth_state_dir = tempfile.TemporaryDirectory(prefix="nile-villas-auth-test-")
atexit.register(_test_auth_state_dir.cleanup)
os.environ.setdefault("AUTH_STATE_PATH", str(Path(_test_auth_state_dir.name) / "auth_state.json"))

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app.core.auth import session_manager
from app.core.config import settings
from app.db.session import get_db
from app.main import app


# Database tests require an explicit, distinct disposable database. Never fall
# back to DATABASE_URL: setup_database drops the public schema.
test_database_url = os.environ.get("TEST_DATABASE_URL")
test_engine = None
TestSessionLocal = None
if test_database_url:
    configured = make_url(settings.DATABASE_URL)
    isolated = make_url(test_database_url)
    if (
        configured.host == isolated.host
        and configured.port == isolated.port
        and configured.database == isolated.database
    ):
        raise RuntimeError("TEST_DATABASE_URL must point to a database distinct from DATABASE_URL")
    if not isolated.database or not isolated.database.lower().endswith(("_test", "_testing")):
        raise RuntimeError("TEST_DATABASE_URL database name must end in _test or _testing")
    test_engine = create_async_engine(test_database_url, echo=False, poolclass=NullPool)
    TestSessionLocal = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    """Select the asyncio backend for pytest-asyncio."""
    return "asyncio"


@pytest.fixture
async def setup_database() -> AsyncGenerator[None, None]:
    """Migrate and remove the schema only in the explicitly configured test database.

    Explicitly request this fixture (or `db_session`) in tests that require
    a real database connection.
    """
    if test_engine is None:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated *_test database for database tests")
    async with test_engine.begin() as conn:
        occupied = await conn.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                UNION ALL
                SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'public'
            )
        """))
        if occupied:
            raise RuntimeError("TEST_DATABASE_URL must initially have an empty public schema")
    try:
        env = {**os.environ, "DATABASE_URL": test_database_url}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=Path(__file__).resolve().parents[1], env=env, check=True,
        )
        yield
    finally:
        async with test_engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))


@pytest.fixture
async def db_session(setup_database: None) -> AsyncGenerator[AsyncSession, None]:
    """Provide a test-scoped database session."""
    assert TestSessionLocal is not None
    async with TestSessionLocal() as session:
        yield session


async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
    """Provide a test-scoped session that rolls back after each test."""
    if TestSessionLocal is None:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated *_test database for database-backed API tests")
    async with TestSessionLocal() as session:
        yield session


# Swap the production DB dependency for the test one.
app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture
async def unauthenticated_client() -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client without a session cookie."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client wired to the test application with a valid operator session."""
    transport = ASGITransport(app=app)
    token = session_manager.create_token(
        settings.OPERATOR_USERNAME,
        settings.SECRET_KEY,
        settings.SESSION_TTL_SECONDS,
    )
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={settings.SESSION_COOKIE_NAME: token},
    ) as ac:
        yield ac

