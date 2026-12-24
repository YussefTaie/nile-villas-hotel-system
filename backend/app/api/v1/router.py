"""API v1 central router.

Every domain-specific router (rooms, bookings, guests, etc.) should be
included here so that ``app/main.py`` only needs to mount this single
router.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import router as auth_router
from app.api.v1.catalog import router as catalog_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.invoices import router as invoices_router
from app.api.v1.tips import router as tips_router
from app.api.v1.exchange_rates import router as exchange_rates_router
from app.db.session import get_db
from app.db.schema_revision import database_revisions, migration_heads, revision_label
from app.core.config import settings

router = APIRouter()
router.include_router(auth_router)
router.include_router(catalog_router)
router.include_router(invoices_router)
router.include_router(tips_router)
router.include_router(exchange_rates_router)
router.include_router(dashboard_router)


@router.get("/settings/reporting", tags=["settings"])
async def reporting_settings() -> dict[str, str]:
    return {"timezone": settings.REPORTING_TIMEZONE}


@router.get("/health", tags=["health"])
@router.get("/health/", tags=["health"], include_in_schema=False)
async def health_check(request: Request, db: AsyncSession = Depends(get_db)) -> JSONResponse:
    """Check PostgreSQL and report its migration revision."""
    state = getattr(request.app.state, "schema_status", None)
    expected = migration_heads()
    skipped = settings.SKIP_SCHEMA_REVISION_CHECK
    if state is not None and not state.ready:
        return JSONResponse(status_code=503, content={
            "status": "unhealthy", "schema_revision": state.actual_label,
            "expected_revision": revision_label(state.expected), "timezone": settings.REPORTING_TIMEZONE,
            "schema_check_skipped": skipped,
        })
    try:
        await db.execute(text("SELECT 1"))
        revisions = await db.run_sync(lambda session: database_revisions(session.connection()))
    except SQLAlchemyError:
        revisions = None
    healthy = revisions == expected
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "healthy" if healthy else "unhealthy",
            "schema_revision": revision_label(revisions) if revisions is not None else None,
            "expected_revision": revision_label(expected), "timezone": settings.REPORTING_TIMEZONE,
            "schema_check_skipped": skipped,
        },
    )


# ── Future domain routers are included below ─────────────────────────────
# from app.api.v1.endpoints import rooms, bookings, guests
# router.include_router(rooms.router, prefix="/rooms", tags=["rooms"])
# router.include_router(bookings.router, prefix="/bookings", tags=["bookings"])
# router.include_router(guests.router, prefix="/guests", tags=["guests"])

