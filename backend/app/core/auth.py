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
import secrets
import time

from fastapi import HTTPException, Request, Response, status

from app.core.config import settings

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16

LOGIN_MAX_FAILURES = 5
LOGIN_FAILURE_WINDOW_SECONDS = 300.0
LOGIN_LOCKOUT_SECONDS = 60.0

_SESSION_DOMAIN = b"nile-villas-session-v1."
_MAX_TRACKED_SOURCES = 1024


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
    """Signs session cookies with HMAC-SHA256 and tracks logged-out session IDs."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._revoked: dict[str, int] = {}

    def _prune_revoked(self, now: int) -> None:
        expired = [sid for sid, exp in self._revoked.items() if exp <= now]
        for sid in expired:
            del self._revoked[sid]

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
            provided_sig = _b64url_decode(sig_b64)
            expected_sig = self._sign(payload_b64, secret_key)
        except (ValueError, UnicodeEncodeError):
            return None
        if not hmac.compare_digest(provided_sig, expected_sig):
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
        if session_id in self._revoked:
            return None
        return SessionInfo(username=username, session_id=session_id, expires_at=expires_at)

    def revoke(self, session: SessionInfo) -> None:
        now = int(self._clock())
        self._prune_revoked(now)
        if session.expires_at > now:
            self._revoked[session.session_id] = session.expires_at

    def reset(self) -> None:
        self._revoked.clear()


class LoginRateLimiter:
    """Tracks failed login attempts per source address with a temporary lockout."""

    def __init__(
        self,
        max_failures: int = LOGIN_MAX_FAILURES,
        window_seconds: float = LOGIN_FAILURE_WINDOW_SECONDS,
        lockout_seconds: float = LOGIN_LOCKOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._lockouts: dict[str, float] = {}

    def _prune_source(self, source: str, now: float) -> None:
        cutoff = now - self.window_seconds
        attempts = self._failures.get(source)
        if attempts is not None:
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if not attempts:
                del self._failures[source]

    def _prune_all(self, now: float) -> None:
        expired_lockouts = [src for src, until in self._lockouts.items() if until <= now]
        for src in expired_lockouts:
            del self._lockouts[src]
        for src in list(self._failures):
            self._prune_source(src, now)

    def retry_after(self, source: str) -> int:
        now = self._clock()
        until = self._lockouts.get(source)
        if until is None:
            return 0
        remaining = until - now
        if remaining <= 0:
            del self._lockouts[source]
            return 0
        return max(1, math.ceil(remaining))

    def record_failure(self, source: str) -> int:
        now = self._clock()
        if len(self._failures) + len(self._lockouts) > _MAX_TRACKED_SOURCES:
            self._prune_all(now)
        self._prune_source(source, now)
        attempts = self._failures.setdefault(source, deque())
        attempts.append(now)
        if len(attempts) >= self.max_failures:
            self._lockouts[source] = now + self.lockout_seconds
            del self._failures[source]
            return max(1, math.ceil(self.lockout_seconds))
        return 0

    def record_success(self, source: str) -> None:
        self._failures.pop(source, None)
        self._lockouts.pop(source, None)

    def reset(self) -> None:
        self._failures.clear()
        self._lockouts.clear()


operator_credentials = OperatorCredentials(settings.OPERATOR_PASSWORD)
session_manager = SessionManager()
login_rate_limiter = LoginRateLimiter()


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
