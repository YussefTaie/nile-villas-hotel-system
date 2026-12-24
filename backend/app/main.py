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
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError

from app.api.v1.router import health_check, router as v1_router
from app.core.config import settings, parse_port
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
        # StreamHandler flushes its stream after every emitted record.
        _stdout_handler = logging.StreamHandler(sys.stdout)
        _stdout_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(_stdout_handler)
    logger.setLevel(settings.LOG_LEVEL)
    logger.propagate = False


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
)

@app.middleware("http")
async def require_ready_database(request: Request, call_next):
    path = request.url.path
    prefix = settings.API_V1_PREFIX
    status = getattr(request.app.state, "schema_status", None)
    if (
        status is not None and not status.ready
        and (path == prefix or path.startswith(prefix + "/"))
        and path != prefix + "/health"
    ):
        return JSONResponse(status_code=503, content={"detail": status.message})
    return await call_next(request)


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
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "Idempotency-Key"],
)

# Mount the v1 API router under its versioned prefix.
app.include_router(v1_router, prefix=settings.API_V1_PREFIX)
app.add_api_route("/health", health_check, methods=["GET"], tags=["health"])
serve_frontend(app, Path(__file__).resolve().parents[2] / "frontend" / "dist", settings.API_V1_PREFIX)


def run_server(port: int | None = None) -> None:
    """Run the single-PC server with a Psycopg-compatible event loop."""
    import uvicorn

    host = os.environ.get("HOST", "127.0.0.1")
    try:
        server_port = parse_port(port if port is not None else os.environ.get("PORT", settings.PORT))
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=server_port))
    asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    run_server()

