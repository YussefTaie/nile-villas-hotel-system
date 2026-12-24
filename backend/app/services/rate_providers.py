"""USD/EGP provider clients. Dates describe the provider's published rate."""
import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx

from app.core.config import settings


@dataclass(frozen=True)
class PublishedRate:
    rate: Decimal
    rate_date: date
    provider: str


class RateProviderError(Exception):
    pass


class RateProvidersUnavailable(RateProviderError):
    pass


def parse_rate(value: object) -> Decimal:
    try:
        rate = Decimal(str(value))
        if not rate.is_finite() or rate <= 0 or rate >= Decimal("1000000000000"):
            raise ValueError("invalid rate")
        if rate.as_tuple().exponent < -6:
            raise ValueError("rate exceeds six decimal places")
        return rate
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("invalid rate") from exc


def parse_cbe(data: object) -> PublishedRate:
    if not isinstance(data, list) or len(data) != 1:
        raise ValueError("expected one CBE rate")
    row = data[0]
    if row["base"] != "USD" or row["quote"] != "EGP":
        raise ValueError("unexpected currencies")
    return PublishedRate(parse_rate(row["rate"]), date.fromisoformat(row["date"]), "CBE")


def parse_open(data: object) -> PublishedRate:
    if data["result"] != "success" or data["base_code"] != "USD":
        raise ValueError("invalid fallback response")
    published = datetime.fromtimestamp(int(data["time_last_update_unix"]), timezone.utc).date()
    return PublishedRate(parse_rate(data["rates"]["EGP"]), published, "OPEN_ER_API")


class RateClient:
    async def _fetch(self, url, parser, params=None) -> PublishedRate:
        async with httpx.AsyncClient(timeout=settings.RATE_TIMEOUT_SECONDS) as client:
            for attempt in range(3):
                try:
                    response = await client.get(url, params=params)
                    response.raise_for_status()
                    import json
                    return parser(json.loads(response.text, parse_float=Decimal))
                except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError, OSError) as exc:
                    if attempt == 2:
                        raise RateProviderError(f"Rate provider failed: {url}") from exc
                    await asyncio.sleep(2 ** attempt)
        raise AssertionError("unreachable")

    async def primary(self) -> PublishedRate:
        return await self._fetch(settings.RATE_PRIMARY_URL, parse_cbe, {"base": "USD", "quotes": "EGP"})

    async def fallback(self) -> PublishedRate:
        return await self._fetch(settings.RATE_FALLBACK_URL, parse_open)

    async def fetch(self) -> PublishedRate:
        try:
            return await self.primary()
        except RateProviderError:
            try:
                return await self.fallback()
            except RateProviderError as exc:
                raise RateProvidersUnavailable("Both USD exchange-rate providers are unavailable") from exc
