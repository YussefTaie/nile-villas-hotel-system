"""Nile Villas Hotel System — FastAPI application entry point."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import sys
import logging
from pathlib import Path

# On Windows, Psycopg 3's async driver requires the SelectorEventLoop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import health_check, router as v1_router
from app.core.config import settings
from app.db.session import engine
from app.db.schema_revision import check_schema_revision
from app.frontend import serve_frontend


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application-wide startup and shutdown resources."""
    # ── Startup ──────────────────────────────────────────────────────────
    try:
        await check_schema_revision()
        yield
    finally:
        await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    lifespan=lifespan,
)

logger = logging.getLogger(__name__)


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("Unhandled database error", exc_info=(type(exc), exc, exc.__traceback__))
    return JSONResponse(
        status_code=500,
        content={"detail": "A database error occurred. The schema may be out of date."},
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

