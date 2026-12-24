from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.services.exchange_rates import ExchangeRateService, RateSanityError
from app.services.rate_providers import PublishedRate


async def test_large_move_requires_independent_confirmation(db_session):
    service = ExchangeRateService(db_session)
    now = datetime.now(timezone.utc)
    await service.store_published_rate(PublishedRate(Decimal("50"), date(2026, 12, 22), "CBE"), now)
    candidate = PublishedRate(Decimal("60"), date(2026, 12, 23), "CBE")
    with pytest.raises(RateSanityError):
        await service.store_published_rate(candidate, now)
    assert await service.store_published_rate(
        candidate, now, PublishedRate(Decimal("61"), date(2026, 12, 23), "OPEN_ER_API"))
