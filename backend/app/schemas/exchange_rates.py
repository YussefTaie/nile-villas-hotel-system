"""Request and response schemas for historical exchange rates."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field
from zoneinfo import ZoneInfo
from app.services.banking_days import banking_age


class ExchangeRateCreate(BaseModel):
    currency: Literal["EUR", "EGP"]
    rate_to_usd: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    source: Literal["MANUAL", "CENTRAL_BANK"] = "MANUAL"
    effective_from: datetime
    pinned: bool = True


class ExchangeRateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    currency: Literal["EUR", "EGP"]
    rate_to_usd: Decimal
    source: Literal["MANUAL", "CENTRAL_BANK"]
    is_current: bool
    effective_from: datetime
    effective_to: datetime | None
    created_at: datetime
    rate_date: date | None = None
    fetched_at: datetime | None = None
    provider: str | None = None
    pinned: bool = False

    @computed_field
    @property
    def age_banking_days(self) -> int | None:
        cairo = ZoneInfo("Africa/Cairo")
        day = self.rate_date or self.effective_from.astimezone(cairo).date()
        return banking_age(day, datetime.now(cairo).date())

    @computed_field
    @property
    def stale(self) -> bool:
        age = self.age_banking_days
        return age is not None and age > 4


class ExchangeRatePage(BaseModel):
    items: list[ExchangeRateRead]
    total: int
    offset: int
    limit: int
