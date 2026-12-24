"""Business operations for current and historical exchange rates."""

from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exchange_rate import ExchangeRate
from app.repositories.exchange_rates import ExchangeRateRepository
from app.schemas.exchange_rates import ExchangeRateCreate


class RateSanityError(Exception):
    pass


class ExchangeRateConflict(Exception):
    pass


def exceeds_rate_band(rate: Decimal, reference: Decimal) -> bool:
    return abs(rate - reference) > reference / 10


def rate_matches_current(current: ExchangeRate | None, rate: Decimal, source: str) -> bool:
    return current is not None and current.rate_to_usd == rate and current.source == source


class ExchangeRateService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = ExchangeRateRepository(session)

    async def list_rates(
        self, *, currency: str | None, current_only: bool, offset: int, limit: int,
    ) -> dict[str, object]:
        items, total = await self.repository.list_rates(
            currency=currency, current_only=current_only, offset=offset, limit=limit
        )
        return {"items": items, "total": total, "offset": offset, "limit": limit}

    async def get_current_rates(self) -> list[ExchangeRate]:
        items, _ = await self.repository.list_rates(currency=None, current_only=True, offset=0, limit=2)
        return items

    async def set_current_rate(self, payload: ExchangeRateCreate) -> ExchangeRate:
        effective_from = payload.effective_from
        if effective_from.tzinfo is None or effective_from.utcoffset() is None:
            raise ExchangeRateConflict("effective_from must include a timezone")
        if effective_from > datetime.now(timezone.utc):
            raise ExchangeRateConflict("effective_from cannot be in the future")

        try:
            async with self.session.begin():
                current = await self.repository.get_current(payload.currency, for_update=True)
                if current is not None:
                    if effective_from <= current.effective_from:
                        raise ExchangeRateConflict("effective_from must be later than the current rate")
                    current.is_current = False
                    current.effective_to = effective_from
                    await self.session.flush()
                rate = ExchangeRate(
                    currency=payload.currency,
                    rate_to_usd=payload.rate_to_usd,
                    source=payload.source,
                    pinned=payload.pinned or payload.source == "MANUAL",
                    is_current=True,
                    effective_from=effective_from,
                    effective_to=None,
                )
                return await self.repository.add_rate(rate)
        except IntegrityError as exc:
            await self.session.rollback()
            raise ExchangeRateConflict("A current rate already exists for this currency") from exc

    async def store_published_rate(self, published, fetched_at: datetime, confirmation=None) -> bool:
        """Close the previous interval only when the feed has a new rate date or value."""
        async with self.session.begin():
            if published.rate_date > fetched_at.astimezone(ZoneInfo("Africa/Cairo")).date():
                raise RateSanityError("Exchange-rate publication date is in the future")
            current = await self.repository.get_current("EGP", for_update=True)
            if current and (current.pinned):
                return False
            if current and current.rate_date and published.rate_date < current.rate_date:
                return False
            if current and exceeds_rate_band(published.rate, current.rate_to_usd):
                if (confirmation is None or confirmation.provider == published.provider
                    or abs(confirmation.rate - published.rate) > published.rate / 10):
                    raise RateSanityError("Exchange-rate change exceeds 10%; second provider did not confirm it")
            if current and current.rate_date == published.rate_date and current.rate_to_usd == published.rate:
                return False
            if current:
                current.is_current = False
                current.effective_to = fetched_at
                await self.session.flush()
            await self.repository.add_rate(ExchangeRate(
                currency="EGP", rate_to_usd=published.rate, source="CENTRAL_BANK",
                rate_date=published.rate_date, fetched_at=fetched_at, provider=published.provider,
                pinned=False, is_current=True, effective_from=fetched_at,
            ))
            return True
