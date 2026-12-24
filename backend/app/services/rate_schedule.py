"""Banking-day schedule and durable fetch attempts."""
import asyncio
from contextlib import suppress
from datetime import date, datetime, timedelta
import logging
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.core.config import settings
from app.db.session import async_session_factory
from app.services.exchange_rates import ExchangeRateService
from app.services.rate_providers import RateClient, RateProviderError

CAIRO = ZoneInfo("Africa/Cairo")
log = logging.getLogger(__name__)


def banking_age(start: date | None, today: date) -> int | None:
    if start is None:
        return None
    if start >= today:
        return 0
    weeks, days = divmod((today - start).days, 7)
    return weeks * 5 + sum((start + timedelta(days=i)).weekday() not in (4, 5)
                           for i in range(1, days + 1))


def due_slot(now: datetime, rate_date: date | None, attempts: set[str], startup: bool) -> str | None:
    if now.weekday() in (4, 5):
        return None
    today = now.date()
    if not attempts:
        if now.hour >= settings.RATE_FETCH_HOUR or (startup and (rate_date is None or rate_date < today)):
            return "retry" if now.hour >= settings.RATE_RETRY_HOUR else "daily"
    elif "retry" not in attempts and now.hour >= settings.RATE_RETRY_HOUR and (rate_date is None or rate_date < today):
        return "retry"
    return None


async def run_due(now: datetime, startup: bool = False) -> None:
    async with async_session_factory() as session:
        service = ExchangeRateService(session)
        current = await service.repository.get_current("EGP")
        rate_date = current.rate_date if current else None
        if current and (current.pinned or current.source == "MANUAL"):
            return
        rows = await session.execute(text("SELECT slot FROM rate_fetch_attempts WHERE banking_date = :day"),
                                     {"day": now.date()})
        slot = due_slot(now, rate_date, set(rows.scalars()), startup)
        if slot is None:
            return
        claim = await session.execute(text("""
            INSERT INTO rate_fetch_attempts (banking_date, slot, status)
            VALUES (:day, :slot, 'RUNNING') ON CONFLICT DO NOTHING RETURNING slot
        """), {"day": now.date(), "slot": slot})
        claimed = claim.scalar_one_or_none()
        await session.commit()
        if not claimed:
            return
        message = None
        status = "OK"
        try:
            published = await RateClient().fetch()
            await service.store_published_rate(published, datetime.now(CAIRO))
        except RateProviderError as exc:
            status, message = "FAILED", str(exc)
            log.warning("%s; retaining stored EGP rate", message)
        except Exception:
            await session.rollback()
            status, message = "FAILED", "Exchange-rate update failed"
            log.exception(message)
        await session.execute(text("""
            UPDATE rate_fetch_attempts SET status = :status, message = :message
            WHERE banking_date = :day AND slot = :slot
        """), {"status": status, "message": message, "day": now.date(), "slot": slot})
        await session.commit()


async def rate_scheduler() -> None:
    startup = True
    while True:
        try:
            await run_due(datetime.now(CAIRO), startup)
        except Exception:
            log.exception("Exchange-rate scheduler could not run")
        startup = False
        await asyncio.sleep(60)
