from datetime import datetime, timezone
from decimal import Decimal

from app.schemas.exchange_rates import ExchangeRateCreate
from app.schemas.invoices import PaymentCreate


def test_manual_rate_defaults_to_pinned():
    rate = ExchangeRateCreate(currency="EGP", rate_to_usd=Decimal("50"),
                              effective_from=datetime.now(timezone.utc))
    assert rate.pinned


def test_invoice_override_reason_is_accepted():
    payment = PaymentCreate(currency="EGP", amount_applied="50.00", exchange_rate="50",
                            amount_usd_equivalent="1.00", rate_source="MANUAL",
                            payment_method="CASH", override_reason="Agreed rate")
    assert payment.override_reason == "Agreed rate"
