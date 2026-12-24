from datetime import date
from decimal import Decimal

import pytest

from app.services.rate_providers import (
    PublishedRate, RateClient, RateProviderError, RateProvidersUnavailable, parse_cbe, parse_open,
)


def test_provider_dates_and_precision():
    rate = parse_cbe([{"base": "USD", "quote": "EGP", "date": "2026-12-23", "rate": "53.91675"}])
    assert rate == PublishedRate(Decimal("53.91675"), date(2026, 12, 23), "CBE")
    fallback = parse_open({"result": "success", "base_code": "USD", "time_last_update_unix": 0, "rates": {"EGP": 52}})
    assert fallback.rate_date == date(1970, 1, 1)


@pytest.mark.asyncio
async def test_fallback_and_both_down(monkeypatch):
    client = RateClient()
    async def down():
        raise RateProviderError("offline")
    async def fallback():
        return PublishedRate(Decimal("53"), date(2026, 12, 23), "OPEN_ER_API")
    monkeypatch.setattr(client, "primary", down)
    monkeypatch.setattr(client, "fallback", fallback)
    assert (await client.fetch()).provider == "OPEN_ER_API"
    monkeypatch.setattr(client, "fallback", down)
    with pytest.raises(RateProvidersUnavailable):
        await client.fetch()
