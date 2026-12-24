"""Single-operator authentication, signed session cookies, and login rate limiting."""

from __future__ import annotations

import base64
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time

from fastapi import HTTPException, Request, Response, status

from app.core.config import settings

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16

LOGIN_MAX_FAILURES = 5
LOGIN_GLOBAL_MAX_FAILURES = 20
LOGIN_FAILURE_WINDOW_SECONDS = 300.0
LOGIN_LOCKOUT_SECONDS = 60.0
LOGIN_GLOBAL_LOCKOUT_SECONDS = 120.0

_SESSION_DOMAIN = b"nile-villas-session-v1."
_MAX_TRACKED_SOURCES = 1024
_DEFAULT_AUTH_STATE_PATH = Path(__file__).resolve().parents[3] / ".runtime" / "auth_state.json"


def default_auth_state_path() -> Path:
    configured = settings.AUTH_STATE_PATH.strip()
    return Path(configured) if configured else _DEFAULT_AUTH_STATE_PATH


class AuthStateStore:
    """Atomically persists revoked session IDs and login rate-limit state to disk."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path if path is not None else default_auth_state_path()
        self._lock = threading.Lock()

    def load(self) -> dict:
        with self._lock:
            return self._read_unlocked()

    def update(self, mutator: Callable[[dict], None]) -> None:
        with self._lock:
            data = self._read_unlocked()
            mutator(data)
            self._write_unlocked(data)

    def clear(self) -> None:
        with self._lock:
            try:
                if self.path.exists():
                    self.path.unlink()
            except OSError:
                pass

    def _read_unlocked(self) -> dict:
        try:
            raw = self.path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_unlocked(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".auth_state.", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, separators=(",", ":"), sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise


def hash_password(password: str, *, salt: bytes | None = None) -> tuple[bytes, bytes]:
    """Hash a password with scrypt using a random salt when none is supplied."""
    actual_salt = salt if salt is not None else secrets.token_bytes(SCRYPT_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=actual_salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return actual_salt, digest


def verify_password(password: str, salt: bytes, expected_digest: bytes) -> bool:
    """Verify a password against a stored scrypt salt and digest in constant time."""
    _, candidate = hash_password(password, salt=salt)
    return hmac.compare_digest(candidate, expected_digest)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


@dataclass(frozen=True)
class SessionInfo:
    username: str
    session_id: str
    expires_at: int


class OperatorCredentials:
    """Holds only the scrypt salt and derived key for the configured operator password."""

    def __init__(self, password: str = "") -> None:
        self._salt: bytes | None = None
        self._digest: bytes | None = None
        self.configure(password)

    @property
    def is_configured(self) -> bool:
        return self._salt is not None and self._digest is not None

    def configure(self, password: str) -> None:
        if not password or not password.strip():
            self._salt = None
            self._digest = None
            return
        self._salt, self._digest = hash_password(password)

    def verify(self, submitted_username: str, submitted_password: str, expected_username: str) -> bool:
        if self._salt is None or self._digest is None:
            return False
        username_matches = hmac.compare_digest(
            submitted_username.strip().encode("utf-8"),
            expected_username.encode("utf-8"),
        )
        password_matches = verify_password(submitted_password, self._salt, self._digest)
        return username_matches and password_matches


class SessionManager:
    """Signs session cookies with HMAC-SHA256 and durably tracks logged-out session IDs."""

    def __init__(
        self,
        clock: Callable[[], float] = time.time,
        state_store: AuthStateStore | None = None,
    ) -> None:
        self._clock = clock
        self._state_store = state_store

    def _load_revoked(self, now: int) -> dict[str, int]:
        if self._state_store is None:
            return getattr(self, "_memory_revoked", {})
        raw = self._state_store.load().get("revoked", {})
        if not isinstance(raw, dict):
            return {}
        return {
            sid: exp
            for sid, exp in raw.items()
            if isinstance(sid, str) and isinstance(exp, int) and not isinstance(exp, bool) and exp > now
        }

    def _prune_revoked(self, now: int) -> None:
        if self._state_store is not None:
            return
        revoked = getattr(self, "_memory_revoked", None)
        if revoked is None:
            self._memory_revoked: dict[str, int] = {}
            return
        expired = [sid for sid, exp in revoked.items() if exp <= now]
        for sid in expired:
            del revoked[sid]

    def _sign(self, payload_b64: str, secret_key: str) -> bytes:
        return hmac.new(
            secret_key.encode("utf-8"),
            _SESSION_DOMAIN + payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()

    def create_token(self, username: str, secret_key: str, ttl_seconds: int) -> str:
        if not secret_key:
            raise ValueError("SECRET_KEY must not be empty")
        now = int(self._clock())
        payload = {
            "sub": username,
            "jti": secrets.token_urlsafe(16),
            "iat": now,
            "exp": now + ttl_seconds,
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        payload_b64 = _b64url_encode(raw)
        sig_b64 = _b64url_encode(self._sign(payload_b64, secret_key))
        return f"{payload_b64}.{sig_b64}"

    def verify_token(self, token: str, secret_key: str, expected_username: str) -> SessionInfo | None:
        if not token or not secret_key:
            return None
        parts = token.split(".")
        if len(parts) != 2:
            return None
        payload_b64, sig_b64 = parts
        try:
            expected_sig_b64 = _b64url_encode(self._sign(payload_b64, secret_key))
        except (ValueError, UnicodeEncodeError):
            return None
        if not hmac.compare_digest(sig_b64.encode("ascii", errors="replace"), expected_sig_b64.encode("ascii")):
            return None
        try:
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        username = payload.get("sub")
        session_id = payload.get("jti")
        expires_at = payload.get("exp")
        if (
            not isinstance(username, str)
            or not isinstance(session_id, str)
            or not session_id
            or not isinstance(expires_at, int)
            or isinstance(expires_at, bool)
        ):
            return None
        now = int(self._clock())
        if expires_at <= now:
            return None
        if not hmac.compare_digest(username.encode("utf-8"), expected_username.encode("utf-8")):
            return None
        self._prune_revoked(now)
        if session_id in self._load_revoked(now):
            return None
        return SessionInfo(username=username, session_id=session_id, expires_at=expires_at)

    def revoke(self, session: SessionInfo) -> None:
        now = int(self._clock())
        if self._state_store is not None:
            def mutate(state: dict) -> None:
                existing = state.get("revoked", {})
                cleaned = {
                    sid: exp
                    for sid, exp in (existing.items() if isinstance(existing, dict) else ())
                    if isinstance(sid, str) and isinstance(exp, int) and not isinstance(exp, bool) and exp > now
                }
                if session.expires_at > now:
                    cleaned[session.session_id] = session.expires_at
                state["revoked"] = cleaned

            self._state_store.update(mutate)
            return
        self._prune_revoked(now)
        if session.expires_at > now:
            self._memory_revoked[session.session_id] = session.expires_at

    def reset(self) -> None:
        if self._state_store is not None:
            def mutate(state: dict) -> None:
                state["revoked"] = {}

            self._state_store.update(mutate)
            return
        getattr(self, "_memory_revoked", {}).clear()


class LoginRateLimiter:
    """Tracks failed login attempts per source address and globally with durable lockouts."""

    def __init__(
        self,
        max_failures: int = LOGIN_MAX_FAILURES,
        global_max_failures: int = LOGIN_GLOBAL_MAX_FAILURES,
        window_seconds: float = LOGIN_FAILURE_WINDOW_SECONDS,
        lockout_seconds: float = LOGIN_LOCKOUT_SECONDS,
        global_lockout_seconds: float = LOGIN_GLOBAL_LOCKOUT_SECONDS,
        clock: Callable[[], float] = time.time,
        state_store: AuthStateStore | None = None,
    ) -> None:
        self.max_failures = max_failures
        self.global_max_failures = global_max_failures
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self.global_lockout_seconds = global_lockout_seconds
        self._clock = clock
        self._state_store = state_store
        self._failures: dict[str, deque[float]] = {}
        self._lockouts: dict[str, float] = {}
        self._global_failures: deque[float] = deque()
        self._global_lockout: float = 0.0
        if self._state_store is not None:
            self._load_state(self._state_store.load(), self._clock())

    def _load_state(self, state: dict, now: float) -> None:
        raw = state.get("rate_limit", {})
        if not isinstance(raw, dict):
            self._failures = {}
            self._lockouts = {}
            self._global_failures = deque()
            self._global_lockout = 0.0
            return
        cutoff = now - self.window_seconds
        raw_failures = raw.get("failures", {})
        failures: dict[str, deque[float]] = {}
        if isinstance(raw_failures, dict):
            for src, stamps in raw_failures.items():
                if isinstance(src, str) and isinstance(stamps, list):
                    valid = [float(t) for t in stamps if isinstance(t, (int, float)) and not isinstance(t, bool) and t > cutoff]
                    if valid:
                        failures[src] = deque(valid)
        raw_lockouts = raw.get("lockouts", {})
        lockouts: dict[str, float] = {}
        if isinstance(raw_lockouts, dict):
            for src, until in raw_lockouts.items():
                if isinstance(src, str) and isinstance(until, (int, float)) and not isinstance(until, bool) and until > now:
                    lockouts[src] = float(until)
        raw_global = raw.get("global_failures", [])
        global_failures = deque(
            float(t)
            for t in (raw_global if isinstance(raw_global, list) else ())
            if isinstance(t, (int, float)) and not isinstance(t, bool) and t > cutoff
        )
        raw_global_lockout = raw.get("global_lockout", 0.0)
        global_lockout = (
            float(raw_global_lockout)
            if isinstance(raw_global_lockout, (int, float)) and not isinstance(raw_global_lockout, bool) and raw_global_lockout > now
            else 0.0
        )
        self._failures = failures
        self._lockouts = lockouts
        self._global_failures = global_failures
        self._global_lockout = global_lockout

    def _sync_from_store(self, now: float) -> None:
        if self._state_store is not None:
            self._load_state(self._state_store.load(), now)

    def _persist(self, now: float) -> None:
        if self._state_store is None:
            return
        self._prune_all(now)
        snapshot = {
            "failures": {src: list(attempts) for src, attempts in self._failures.items()},
            "lockouts": dict(self._lockouts),
            "global_failures": list(self._global_failures),
            "global_lockout": self._global_lockout,
        }

        def mutate(state: dict) -> None:
            state["rate_limit"] = snapshot

        self._state_store.update(mutate)

    def _prune_source(self, source: str, now: float) -> None:
        cutoff = now - self.window_seconds
        attempts = self._failures.get(source)
        if attempts is not None:
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if not attempts:
                del self._failures[source]

    def _prune_global(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._global_failures and self._global_failures[0] <= cutoff:
            self._global_failures.popleft()
        if self._global_lockout <= now:
            self._global_lockout = 0.0

    def _prune_all(self, now: float) -> None:
        expired_lockouts = [src for src, until in self._lockouts.items() if until <= now]
        for src in expired_lockouts:
            del self._lockouts[src]
        for src in list(self._failures):
            self._prune_source(src, now)
        self._prune_global(now)

    def retry_after(self, source: str) -> int:
        now = self._clock()
        self._sync_from_store(now)
        changed = False
        source_remaining = 0.0
        until = self._lockouts.get(source)
        if until is not None:
            source_remaining = until - now
            if source_remaining <= 0:
                del self._lockouts[source]
                source_remaining = 0.0
                changed = True
        global_remaining = 0.0
        if self._global_lockout > 0:
            global_remaining = self._global_lockout - now
            if global_remaining <= 0:
                self._global_lockout = 0.0
                global_remaining = 0.0
                changed = True
        if changed:
            self._persist(now)
        remaining = max(source_remaining, global_remaining)
        return max(1, math.ceil(remaining)) if remaining > 0 else 0

    def record_failure(self, source: str) -> int:
        now = self._clock()
        self._sync_from_store(now)
        if len(self._failures) + len(self._lockouts) > _MAX_TRACKED_SOURCES:
            self._prune_all(now)
        self._prune_source(source, now)
        self._prune_global(now)
        attempts = self._failures.setdefault(source, deque())
        attempts.append(now)
        self._global_failures.append(now)
        lockout = 0
        if len(attempts) >= self.max_failures:
            self._lockouts[source] = now + self.lockout_seconds
            del self._failures[source]
            lockout = max(lockout, max(1, math.ceil(self.lockout_seconds)))
        if len(self._global_failures) >= self.global_max_failures:
            self._global_lockout = now + self.global_lockout_seconds
            self._global_failures.clear()
            lockout = max(lockout, max(1, math.ceil(self.global_lockout_seconds)))
        self._persist(now)
        return lockout

    def record_success(self, source: str) -> None:
        now = self._clock()
        self._sync_from_store(now)
        self._failures.pop(source, None)
        self._lockouts.pop(source, None)
        self._persist(now)

    def reset(self) -> None:
        self._failures.clear()
        self._lockouts.clear()
        self._global_failures.clear()
        self._global_lockout = 0.0
        if self._state_store is not None:
            def mutate(state: dict) -> None:
                state["rate_limit"] = {}

            self._state_store.update(mutate)


auth_state_store = AuthStateStore()
operator_credentials = OperatorCredentials(settings.OPERATOR_PASSWORD)
session_manager = SessionManager(state_store=auth_state_store)
login_rate_limiter = LoginRateLimiter(state_store=auth_state_store)


def is_https_request(request: Request) -> bool:
    return request.url.scheme.lower() == "https"


def client_source_address(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def set_session_cookie(response: Response, token: str, request: Request) -> None:
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.SESSION_TTL_SECONDS,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=settings.SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
    )


def session_from_request(request: Request) -> SessionInfo | None:
    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not token:
        return None
    return session_manager.verify_token(token, settings.SECRET_KEY, settings.OPERATOR_USERNAME)


def require_session(request: Request) -> SessionInfo:
    session = getattr(request.state, "session", None)
    if session is None:
        session = session_from_request(request)
        if session is not None:
            request.state.session = session
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return session
