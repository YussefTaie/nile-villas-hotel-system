"""Banking-day schedule and durable fetch attempts."""
import asyncio
from contextlib import suppress
from datetime import date, datetime, timedelta
import logging
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.core.config import settings
from app.db.session import async_session_factory
from app.services.exchange_rates import ExchangeRateService, RateSanityError, exceeds_rate_band
from app.services.banking_days import banking_age
from app.services.rate_providers import RateClient, RateProviderError

CAIRO = ZoneInfo("Africa/Cairo")
log = logging.getLogger(__name__)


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
        if current and (current.pinned):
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
            client = RateClient()
            published = await client.fetch()
            confirmation = None
            if (current and (current.rate_date is None or published.rate_date >= current.rate_date)
                and exceeds_rate_band(published.rate, current.rate_to_usd)):
                if published.provider == "CBE":
                    try:
                        confirmation = await client.fallback()
                    except RateProviderError:
                        pass
            await service.store_published_rate(published, datetime.now(CAIRO), confirmation)
        except (RateProviderError, RateSanityError) as exc:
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


async def reconcile_attempts(session) -> int:
    result = await session.execute(text("""
        UPDATE rate_fetch_attempts SET status = 'FAILED',
            message = 'Application stopped before the rate fetch completed'
        WHERE status = 'RUNNING'
    """))
    return result.rowcount


async def reconcile_on_startup() -> None:
    async with async_session_factory() as session:
        async with session.begin():
            await reconcile_attempts(session)


async def rate_scheduler() -> None:
    startup = True
    while True:
        try:
            await run_due(datetime.now(CAIRO), startup)
        except Exception:
            log.exception("Exchange-rate scheduler could not run")
        startup = False
        await asyncio.sleep(60)
