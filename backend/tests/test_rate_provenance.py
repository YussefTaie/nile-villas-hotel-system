"""Provider provenance is retained when storing a feed observation."""
from datetime import date, datetime, timezone
from decimal import Decimal

from app.services.rate_providers import PublishedRate
from app.services.exchange_rates import ExchangeRateService
from app.schemas.exchange_rates import ExchangeRateRead


def test_provenance_fields_are_optional_for_legacy_rows():
    row = ExchangeRateRead(id=1, currency="EGP", rate_to_usd="53", source="CENTRAL_BANK",
                           is_current=True, effective_from=datetime.now(timezone.utc),
                           effective_to=None, created_at=datetime.now(timezone.utc))
    assert row.rate_date is None and row.fetched_at is None


async def test_published_history_and_pin(db_session):
    service = ExchangeRateService(db_session)
    published = PublishedRate(Decimal("53.91675"), date(2026, 12, 23), "CBE")
    now = datetime.now(timezone.utc)
    assert await service.store_published_rate(published, now)
    async with db_session.begin():
        current = await service.repository.get_current("EGP")
        assert current.rate_date == published.rate_date
        current.pinned = True
    assert not await service.store_published_rate(
        PublishedRate(Decimal("54"), date(2026, 12, 24), "CBE"), now)
