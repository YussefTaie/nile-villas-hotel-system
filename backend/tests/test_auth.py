"""Tests for single-operator authentication, sessions, rate limiting, and host guards."""

import logging
import os
from pathlib import Path
import subprocess
import sys

from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
import pytest

from app.core.auth import (
    AuthStateStore,
    LoginRateLimiter,
    OperatorCredentials,
    SessionManager,
    hash_password,
    login_rate_limiter,
    operator_credentials,
    session_manager,
    verify_password,
)
from app.core.config import Settings, is_loopback_host, settings
from app.main import app, run_server
from app.db.schema_revision import SchemaStatus


@pytest.fixture
def configured_auth(monkeypatch):
    monkeypatch.setattr(settings, "OPERATOR_USERNAME", "desk-operator")
    monkeypatch.setattr(settings, "SECRET_KEY", "unit-test-only-random-secret-key-0123456789abcdef")
    operator_credentials.configure("correct-horse-battery-staple")
    session_manager.reset()
    login_rate_limiter.reset()
    yield
    operator_credentials.configure(settings.OPERATOR_PASSWORD)
    session_manager.reset()
    login_rate_limiter.reset()


def test_scrypt_password_hashing_and_no_plaintext_storage():
    password = "unique-operator-secret"
    salt_one, digest_one = hash_password(password)
    salt_two, digest_two = hash_password(password)
    assert salt_one != salt_two
    assert digest_one != digest_two
    assert verify_password(password, salt_one, digest_one)
    assert not verify_password("wrong-password", salt_one, digest_one)

    creds = OperatorCredentials(password)
    assert creds.is_configured
    assert password not in repr(creds.__dict__)
    assert creds.verify("desk", password, "desk")
    assert not creds.verify("other", password, "desk")
    assert not creds.verify("desk", "wrong", "desk")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/invoices",
        "/api/v1/products",
        "/api/v1/settings/reporting",
        "/api/v1/auth/me",
        "/api/v1/missing",
    ],
)
async def test_unauthenticated_api_routes_return_401_without_traceback(
    unauthenticated_client: AsyncClient, configured_auth, path: str
):
    response = await unauthenticated_client.get(path)
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}
    assert "Traceback" not in response.text


@pytest.mark.asyncio
async def test_unauthenticated_logout_returns_401(unauthenticated_client: AsyncClient, configured_auth):
    response = await unauthenticated_client.post("/api/v1/auth/logout")
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}


@pytest.mark.asyncio
async def test_unauthenticated_request_gets_401_even_when_schema_degraded(
    unauthenticated_client: AsyncClient, configured_auth, monkeypatch
):
    monkeypatch.setattr(app.state, "schema_status", SchemaStatus(("old",), ("head",)), raising=False)
    response = await unauthenticated_client.get("/api/v1/invoices")
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}


@pytest.mark.asyncio
async def test_login_sets_signed_cookie_and_logout_invalidates_replayed_session(
    unauthenticated_client: AsyncClient, configured_auth
):
    login = await unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "desk-operator", "password": "correct-horse-battery-staple"},
    )
    assert login.status_code == 200
    assert login.json() == {"username": "desk-operator"}

    set_cookie = login.headers["set-cookie"]
    lower = set_cookie.lower()
    assert f"{settings.SESSION_COOKIE_NAME}=" in set_cookie
    assert "httponly" in lower
    assert "samesite=lax" in lower
    assert "secure" not in lower

    saved_token = login.cookies[settings.SESSION_COOKIE_NAME]

    me = await unauthenticated_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json() == {"username": "desk-operator"}

    reporting = await unauthenticated_client.get("/api/v1/settings/reporting")
    assert reporting.status_code == 200

    logout = await unauthenticated_client.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    assert logout.json() == {"detail": "Logged out."}

    # Cookie cleared in client jar.
    assert (await unauthenticated_client.get("/api/v1/auth/me")).status_code == 401

    # Replaying the exact token that was previously valid must now fail with 401.
    replay = await unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.SESSION_COOKIE_NAME}={saved_token}"},
    )
    assert replay.status_code == 401
    assert replay.json() == {"detail": "Authentication required."}


@pytest.mark.asyncio
async def test_login_sets_secure_cookie_on_https(configured_auth):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://hotel.local") as https_client:
        login = await https_client.post(
            "/api/v1/auth/login",
            json={"username": "desk-operator", "password": "correct-horse-battery-staple"},
        )
    assert login.status_code == 200
    set_cookie = login.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" in set_cookie


@pytest.mark.asyncio
async def test_tampered_wrong_secret_and_expired_cookies_are_rejected(
    unauthenticated_client: AsyncClient, configured_auth
):
    now = [1000.0]
    manager = SessionManager(clock=lambda: now[0])
    token = manager.create_token("desk-operator", settings.SECRET_KEY, 60)

    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert manager.verify_token(tampered, settings.SECRET_KEY, "desk-operator") is None
    assert manager.verify_token(token, "different-secret", "desk-operator") is None
    assert manager.verify_token(token, settings.SECRET_KEY, "other-operator") is None

    now[0] = 1061.0
    assert manager.verify_token(token, settings.SECRET_KEY, "desk-operator") is None

    response = await unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.SESSION_COOKIE_NAME}={tampered}"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_failed_login_rate_limits_per_source_and_never_logs_password(
    configured_auth, caplog
):
    secret_attempt = "never-log-this-password-123"
    clock = [0.0]
    limiter = LoginRateLimiter(max_failures=3, window_seconds=300, lockout_seconds=60, clock=lambda: clock[0])
    assert limiter.retry_after("10.0.0.1") == 0
    assert limiter.record_failure("10.0.0.1") == 0
    assert limiter.record_failure("10.0.0.1") == 0
    assert limiter.record_failure("10.0.0.1") == 60
    assert limiter.retry_after("10.0.0.1") == 60
    assert limiter.retry_after("10.0.0.2") == 0
    clock[0] = 61.0
    assert limiter.retry_after("10.0.0.1") == 0

    with caplog.at_level(logging.DEBUG, logger="app.auth"):
        transport_a = ASGITransport(app=app, client=("192.168.1.50", 50000))
        async with AsyncClient(transport=transport_a, base_url="http://test") as client_a:
            for _ in range(5):
                resp = await client_a.post(
                    "/api/v1/auth/login",
                    json={"username": "desk-operator", "password": secret_attempt},
                )
                assert resp.status_code == 401
            # Locked out even with the correct password.
            locked = await client_a.post(
                "/api/v1/auth/login",
                json={"username": "desk-operator", "password": "correct-horse-battery-staple"},
            )
            assert locked.status_code == 429
            assert int(locked.headers["retry-after"]) > 0
            assert "Too many failed login attempts" in locked.json()["detail"]

            # Malformed login request must not echo submitted password back.
            bad_payload = await client_a.post(
                "/api/v1/auth/login",
                json={"username": "desk-operator", "password": {"secret": secret_attempt}},
            )
            assert bad_payload.status_code == 422
            assert secret_attempt not in bad_payload.text

        # A different source address is not locked out.
        transport_b = ASGITransport(app=app, client=("192.168.1.51", 50001))
        async with AsyncClient(transport=transport_b, base_url="http://test") as client_b:
            ok = await client_b.post(
                "/api/v1/auth/login",
                json={"username": "desk-operator", "password": "correct-horse-battery-staple"},
            )
            assert ok.status_code == 200

    assert secret_attempt not in caplog.text
    assert "correct-horse-battery-staple" not in caplog.text


@pytest.mark.asyncio
async def test_login_refuses_when_password_not_configured(unauthenticated_client: AsyncClient, configured_auth):
    operator_credentials.configure("")
    response = await unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "desk-operator", "password": ""},
    )
    assert response.status_code == 503
    assert "OPERATOR_PASSWORD" not in response.text or "not configured" in response.text


@pytest.mark.parametrize(
    "host,expected",
    [
        ("127.0.0.1", True),
        ("127.0.0.2", True),
        ("localhost", True),
        ("::1", True),
        ("[::1]", True),
        ("0.0.0.0", False),
        ("::", False),
        ("192.168.1.10", False),
        ("hotel-pc.local", False),
    ],
)
def test_is_loopback_host(host: str, expected: bool):
    assert is_loopback_host(host) is expected


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0", "::", "192.168.1.20"])
def test_settings_reject_empty_password_regardless_of_host(host: str):
    with pytest.raises(ValidationError, match="OPERATOR_PASSWORD"):
        Settings(
            _env_file=None,
            DATABASE_URL="postgresql+psycopg://localhost/example",
            SECRET_KEY="unit-test-only-random-secret-key-0123456789abcdef",
            HOST=host,
            OPERATOR_PASSWORD="",
            ALLOW_NO_AUTH=False,
        )


def test_allow_no_auth_permits_empty_password_and_prints_warning(monkeypatch, capsys):
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://localhost/unused",
        "SECRET_KEY": "unit-test-only-random-secret-key-0123456789abcdef",
        "HOST": "127.0.0.1",
        "OPERATOR_PASSWORD": "",
        "ALLOW_NO_AUTH": "1",
    }
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.core.config import settings; assert settings.ALLOW_NO_AUTH is True",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1
    assert "login is disabled" in lines[0].lower()
    assert "ALLOW_NO_AUTH=1" in lines[0]


@pytest.mark.asyncio
async def test_allow_no_auth_disables_login_requirement(unauthenticated_client: AsyncClient, configured_auth, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_NO_AUTH", True)
    monkeypatch.setattr(settings, "OPERATOR_PASSWORD", "")
    response = await unauthenticated_client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json() == {"username": "desk-operator"}
    reporting = await unauthenticated_client.get("/api/v1/settings/reporting")
    assert reporting.status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
def test_app_refuses_to_start_with_empty_password(host: str):
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://localhost/unused",
        "SECRET_KEY": "unit-test-only-random-secret-key-0123456789abcdef",
        "HOST": host,
        "OPERATOR_PASSWORD": "",
        "ALLOW_NO_AUTH": "0",
    }
    result = subprocess.run(
        [sys.executable, "-m", "app.main"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert len(result.stderr.strip().splitlines()) == 1
    assert "OPERATOR_PASSWORD" in result.stderr
    assert "Traceback" not in result.stderr


def test_logout_revocation_and_rate_limits_survive_restart(tmp_path):
    state_path = tmp_path / "auth_state.json"
    now = [2000.0]
    secret = "unit-test-only-random-secret-key-0123456789abcdef"

    store_one = AuthStateStore(state_path)
    sessions_one = SessionManager(clock=lambda: now[0], state_store=store_one)
    limiter_one = LoginRateLimiter(
        max_failures=2,
        window_seconds=300,
        lockout_seconds=60,
        clock=lambda: now[0],
        state_store=store_one,
    )

    token = sessions_one.create_token("desk-operator", secret, 600)
    session = sessions_one.verify_token(token, secret, "desk-operator")
    assert session is not None
    sessions_one.revoke(session)

    assert limiter_one.record_failure("10.0.0.9") == 0
    assert limiter_one.record_failure("10.0.0.9") == 60

    # Simulate a full process restart with fresh instances reading the same state file.
    store_two = AuthStateStore(state_path)
    sessions_two = SessionManager(clock=lambda: now[0], state_store=store_two)
    limiter_two = LoginRateLimiter(
        max_failures=2,
        window_seconds=300,
        lockout_seconds=60,
        clock=lambda: now[0],
        state_store=store_two,
    )

    assert sessions_two.verify_token(token, secret, "desk-operator") is None
    assert limiter_two.retry_after("10.0.0.9") == 60

    now[0] = 2061.0
    assert limiter_two.retry_after("10.0.0.9") == 0


def test_global_failed_login_cap_blocks_rotating_source_addresses(tmp_path):
    state_path = tmp_path / "global_rate_limit.json"
    now = [3000.0]
    store = AuthStateStore(state_path)
    limiter = LoginRateLimiter(
        max_failures=5,
        global_max_failures=4,
        window_seconds=300,
        lockout_seconds=60,
        global_lockout_seconds=120,
        clock=lambda: now[0],
        state_store=store,
    )
    assert limiter.record_failure("10.0.0.1") == 0
    assert limiter.record_failure("10.0.0.2") == 0
    assert limiter.record_failure("10.0.0.3") == 0
    assert limiter.record_failure("10.0.0.4") == 120
    # A brand-new IP is also locked out by the global cap, even after a restart.
    restarted = LoginRateLimiter(
        max_failures=5,
        global_max_failures=4,
        window_seconds=300,
        lockout_seconds=60,
        global_lockout_seconds=120,
        clock=lambda: now[0],
        state_store=AuthStateStore(state_path),
    )
    assert restarted.retry_after("10.0.0.99") == 120
    now[0] = 3121.0
    assert restarted.retry_after("10.0.0.99") == 0


@pytest.mark.parametrize("short_password", ["short", "a" * 11])
def test_settings_reject_short_operator_password(short_password: str):
    with pytest.raises(ValidationError, match="12 characters"):
        Settings(
            _env_file=None,
            DATABASE_URL="postgresql+psycopg://localhost/example",
            SECRET_KEY="unit-test-only-random-secret-key-0123456789abcdef",
            OPERATOR_PASSWORD=short_password,
        )


def test_app_refuses_to_start_with_short_password():
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://localhost/unused",
        "SECRET_KEY": "unit-test-only-random-secret-key-0123456789abcdef",
        "OPERATOR_PASSWORD": "too-short",
    }
    result = subprocess.run(
        [sys.executable, "-m", "app.main"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert len(result.stderr.strip().splitlines()) == 1
    assert "OPERATOR_PASSWORD" in result.stderr
    assert "12 characters" in result.stderr
    assert "Traceback" not in result.stderr


def test_run_server_guard_rejects_empty_password(monkeypatch, capsys):
    monkeypatch.setattr(settings, "OPERATOR_PASSWORD", "")
    monkeypatch.setattr(settings, "ALLOW_NO_AUTH", False)
    with pytest.raises(SystemExit) as exc:
        run_server(port=8000)
    assert exc.value.code == 1
    stderr = capsys.readouterr().err
    assert "OPERATOR_PASSWORD" in stderr
    assert "Traceback" not in stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/docs", "/docs/", "/redoc", "/openapi.json"])
async def test_docs_and_openapi_require_session(
    unauthenticated_client: AsyncClient, configured_auth, path: str
):
    denied = await unauthenticated_client.get(path)
    assert denied.status_code == 401
    assert denied.json() == {"detail": "Authentication required."}

    login = await unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "desk-operator", "password": "correct-horse-battery-staple"},
    )
    assert login.status_code == 200
    allowed = await unauthenticated_client.get(path.rstrip("/") or "/")
    assert allowed.status_code == 200


@pytest.mark.asyncio
async def test_trailing_slash_accepted_on_login_and_health(
    unauthenticated_client: AsyncClient, configured_auth, monkeypatch
):
    class FakeSession:
        async def execute(self, _statement):
            pass

        async def run_sync(self, _function):
            from app.db.schema_revision import migration_heads
            return migration_heads()

    async def override_get_db():
        yield FakeSession()

    from app.db.session import get_db
    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)

    health = await unauthenticated_client.get("/api/v1/health/")
    assert health.status_code == 200

    login = await unauthenticated_client.post(
        "/api/v1/auth/login/",
        json={"username": "desk-operator", "password": "correct-horse-battery-staple"},
    )
    assert login.status_code == 200
    assert login.json() == {"username": "desk-operator"}


@pytest.mark.asyncio
async def test_oversized_login_body_is_rejected(unauthenticated_client: AsyncClient, configured_auth):
    oversized_password = "x" * 5000
    response = await unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "desk-operator", "password": oversized_password},
    )
    assert response.status_code == 413
    assert response.json() == {"detail": "Request body too large."}

    async def chunked_body():
        yield b'{"username":"desk-operator","password":"'
        yield b"a" * 5000
        yield b'"}'

    chunked = await unauthenticated_client.post(
        "/api/v1/auth/login",
        content=chunked_body(),
        headers={"content-type": "application/json"},
    )
    assert chunked.status_code == 413
    assert chunked.json() == {"detail": "Request body too large."}
