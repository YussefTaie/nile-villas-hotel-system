from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.schemas.invoices import PaymentCreate
from app.services.invoices import CheckoutValidationError
from tests.test_checkout import service
from app.services.rate_schedule import CAIRO


async def test_stale_rate_requires_confirmation_and_records_it():
    instance, _, repository = service()
    repository.get_current_exchange_rate = lambda currency: stale_rate()
    payment = PaymentCreate(currency="EUR", amount_applied="90", exchange_rate="0.9",
                            amount_usd_equivalent="100", rate_source="MANUAL", payment_method="CASH")
    with pytest.raises(CheckoutValidationError, match="Stale"):
        await instance.checkout(9, [payment])
    invoice = await instance.checkout(9, [payment], stale_rate_confirmed=True)
    assert invoice.stale_rate_confirmations[0]["currency"] == "EUR"
    assert invoice.stale_rate_confirmations[0]["confirmed_at"]


async def stale_rate():
    return SimpleNamespace(rate_to_usd=Decimal("0.9"), source="MANUAL",
                           rate_date=datetime.now(CAIRO).date() - timedelta(days=14))
