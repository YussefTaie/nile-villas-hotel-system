"""Nile Villas Hotel System — FastAPI application entry point."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import os
import sys
import logging
from pathlib import Path
from contextlib import suppress

# On Windows, Psycopg 3's async driver requires the SelectorEventLoop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError

from app.api.v1.router import health_check, router as v1_router
from app.core.auth import SessionInfo, session_from_request
from app.core.config import is_auth_disabled, parse_port, settings, validate_operator_password
from app.db.session import engine
from app.db.schema_revision import wait_for_schema
from app.frontend import serve_frontend
from app.services.rate_schedule import rate_scheduler, reconcile_on_startup


logger = logging.getLogger("app.main")
_stdout_handler: logging.StreamHandler | None = None


def configure_logging() -> None:
    global _stdout_handler
    if _stdout_handler is None or _stdout_handler.stream is not sys.stdout:
        if _stdout_handler is not None:
            logger.removeHandler(_stdout_handler)
            logging.getLogger("app.auth").removeHandler(_stdout_handler)
        # StreamHandler flushes its stream after every emitted record.
        _stdout_handler = logging.StreamHandler(sys.stdout)
        _stdout_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(_stdout_handler)
        logging.getLogger("app.auth").addHandler(_stdout_handler)
    logger.setLevel(settings.LOG_LEVEL)
    logger.propagate = False
    auth_logger = logging.getLogger("app.auth")
    auth_logger.setLevel(settings.LOG_LEVEL)
    auth_logger.propagate = False


async def recover_database(app: FastAPI) -> None:
    while not app.state.schema_status.ready:
        await asyncio.sleep(10)
        app.state.schema_status = await wait_for_schema()
    logger.info("Database is ready; API routes are available.")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application-wide startup and shutdown resources."""
    configure_logging()
    # ── Startup ──────────────────────────────────────────────────────────
    recovery = None
    scheduler = None
    try:
        _app.state.schema_status = await wait_for_schema()
        if _app.state.schema_status.skipped:
            logger.warning("Application started with schema check disabled by SKIP_SCHEMA_REVISION_CHECK.")
        elif _app.state.schema_status.ready:
            logger.info("Application started; database schema is ready.")
        else:
            logger.warning("Starting in degraded mode. %s", _app.state.schema_status.message)
            recovery = asyncio.create_task(recover_database(_app))
        async def schedule_when_ready():
            if recovery is not None:
                await recovery
            try:
                await reconcile_on_startup()
            except Exception:
                logger.exception("Could not reconcile exchange-rate fetch attempts")
            if settings.RATE_SCHEDULE_ENABLED:
                await rate_scheduler()
        scheduler = asyncio.create_task(schedule_when_ready())
        yield
    finally:
        if scheduler is not None:
            scheduler.cancel()
            with suppress(asyncio.CancelledError):
                await scheduler
        if recovery is not None:
            recovery.cancel()
            with suppress(asyncio.CancelledError):
                await recovery
        await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

_MAX_LOGIN_BODY_BYTES = 4096
_PROTECTED_DOC_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"})


@app.middleware("http")
async def require_ready_database(request: Request, call_next):
    path = request.url.path
    normalized = path.rstrip("/") or "/"
    prefix = settings.API_V1_PREFIX
    status = getattr(request.app.state, "schema_status", None)
    if (
        status is not None and not status.ready
        and (path == prefix or path.startswith(prefix + "/"))
        and normalized != prefix + "/health"
        and not (normalized == prefix + "/auth" or normalized.startswith(prefix + "/auth/"))
    ):
        return JSONResponse(status_code=503, content={"detail": status.message})
    return await call_next(request)


@app.middleware("http")
async def require_authenticated_session(request: Request, call_next):
    path = request.url.path
    normalized = path.rstrip("/") or "/"
    prefix = settings.API_V1_PREFIX
    is_api = path == prefix or path.startswith(prefix + "/")
    is_doc = normalized in _PROTECTED_DOC_PATHS
    is_login = request.method == "POST" and normalized == prefix + "/auth/login"

    if is_login:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                length = int(content_length)
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
            if length > _MAX_LOGIN_BODY_BYTES:
                return JSONResponse(status_code=413, content={"detail": "Request body too large."})
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > _MAX_LOGIN_BODY_BYTES:
                return JSONResponse(status_code=413, content={"detail": "Request body too large."})
        raw_body = bytes(body)

        async def receive():
            return {"type": "http.request", "body": raw_body, "more_body": False}

        request._receive = receive
        request._body = raw_body

    if is_api or is_doc:
        if is_auth_disabled(settings):
            request.state.session = SessionInfo(
                username=settings.OPERATOR_USERNAME,
                session_id="dev-no-auth",
                expires_at=0,
            )
            return await call_next(request)
        is_health = request.method == "GET" and normalized == prefix + "/health"
        if not is_health and not is_login and request.method != "OPTIONS":
            session = session_from_request(request)
            if session is None:
                return JSONResponse(status_code=401, content={"detail": "Authentication required."})
            request.state.session = session
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    if (request.url.path.rstrip("/") or "/") == settings.API_V1_PREFIX + "/auth/login":
        return JSONResponse(status_code=422, content={"detail": "Username and password are required."})
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("Unhandled database error", exc_info=(type(exc), exc, exc.__traceback__))
    if isinstance(exc, IntegrityError):
        return JSONResponse(status_code=409, content={"detail": "A database constraint was violated."})
    if isinstance(exc, DBAPIError) and getattr(exc.orig, "sqlstate", None) in {"42703", "42P01"}:
        return JSONResponse(
            status_code=500,
            content={"detail": "The database schema may be out of date. Run alembic upgrade head."},
        )
    return JSONResponse(
        status_code=500,
        content={"detail": "A database error occurred."},
    )

# Local Vite origins only. Normal browser requests use the Vite /api/v1 proxy;
# these entries support direct local API access during development and preview.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "Idempotency-Key"],
)

@app.get("/openapi.json", include_in_schema=False)
async def openapi_schema() -> JSONResponse:
    return JSONResponse(app.openapi())


@app.get("/docs", include_in_schema=False)
async def swagger_docs():
    return get_swagger_ui_html(openapi_url="/openapi.json", title=f"{app.title} - Docs")


@app.get("/redoc", include_in_schema=False)
async def redoc_docs():
    return get_redoc_html(openapi_url="/openapi.json", title=f"{app.title} - ReDoc")


# Mount the v1 API router under its versioned prefix.
app.include_router(v1_router, prefix=settings.API_V1_PREFIX)
app.add_api_route("/health", health_check, methods=["GET"], tags=["health"])
serve_frontend(app, Path(__file__).resolve().parents[2] / "frontend" / "dist", settings.API_V1_PREFIX)


def run_server(port: int | None = None) -> None:
    """Run the single-PC server with a Psycopg-compatible event loop."""
    import uvicorn

    host = os.environ.get("HOST", settings.HOST)
    try:
        validate_operator_password(settings.OPERATOR_PASSWORD, settings.ALLOW_NO_AUTH)
        server_port = parse_port(port if port is not None else os.environ.get("PORT", settings.PORT))
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=server_port))
    asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    run_server()

