from decimal import Decimal

import pytest

from app.schemas.invoices import PaymentCreate
from app.services.invoices import CheckoutValidationError
from tests.test_checkout import service


def override(confirmed=False, name=None):
    return PaymentCreate(currency="EUR", amount_applied="120.00", exchange_rate="1.2",
                         amount_usd_equivalent="100", rate_source="MANUAL", payment_method="CASH",
                         override_reason="Agreed rate", override_confirmed=confirmed, confirmed_by=name)


async def test_large_override_requires_explicit_confirmation():
    instance, _, _ = service()
    with pytest.raises(CheckoutValidationError, match="10% band"):
        await instance.checkout(9, [override()])
    with pytest.raises(CheckoutValidationError, match="operator name"):
        await instance.checkout(9, [override(True)])


async def test_confirmed_override_records_name_time_and_reason():
    instance, _, _ = service()
    invoice = await instance.checkout(9, [override(True, "Operator")])
    record = invoice.rate_overrides[0]
    assert record["confirmed_by"] == "Operator"
    assert record["confirmed_at"] and record["reason"] == "Agreed rate"
