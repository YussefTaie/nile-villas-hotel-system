from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.services.exchange_rates import ExchangeRateService
from app.services.rate_providers import PublishedRate
from app.services.rate_schedule import CAIRO


async def test_older_large_move_is_ignored_without_confirmation(db_session):
    now = datetime.now(timezone.utc)
    today = now.astimezone(CAIRO).date()
    service = ExchangeRateService(db_session)
    await service.store_published_rate(PublishedRate(Decimal("50"), today, "CBE"), now)
    assert not await service.store_published_rate(
        PublishedRate(Decimal("80"), today - timedelta(days=1), "CBE"), now)
    current = await service.repository.get_current("EGP")
    assert current.rate_to_usd == Decimal("50") and current.rate_date == today
