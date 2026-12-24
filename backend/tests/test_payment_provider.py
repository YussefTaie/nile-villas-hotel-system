from types import SimpleNamespace
from decimal import Decimal

from app.schemas.invoices import PaymentCreate
from tests.test_checkout import service


async def test_payment_records_fallback_provider():
    instance, session, repository = service()
    async def current(_currency):
        return SimpleNamespace(rate_to_usd=Decimal("0.9"), source="CENTRAL_BANK", provider="OPEN_ER_API")
    repository.get_current_exchange_rate = current
    payment = PaymentCreate(currency="EUR", amount_applied="90", exchange_rate="0.9",
                            amount_usd_equivalent="100", rate_source="CENTRAL_BANK", payment_method="CASH")
    await instance.checkout(9, [payment])
    assert session.payments[0].rate_provider == "OPEN_ER_API"
