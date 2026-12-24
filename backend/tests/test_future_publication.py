from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.services.exchange_rates import ExchangeRateService, RateSanityError
from app.services.rate_providers import PublishedRate
from app.services.rate_schedule import CAIRO


async def test_future_publication_is_not_stored(db_session):
    now = datetime.now(timezone.utc)
    published = PublishedRate(Decimal("50"), now.astimezone(CAIRO).date() + timedelta(days=1), "CBE")
    service = ExchangeRateService(db_session)
    with pytest.raises(RateSanityError, match="future"):
        await service.store_published_rate(published, now)
    assert await service.repository.get_current("EGP") is None
