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

async def test_checkout_records_override_reason(db_session):
    from app.models.invoice import Invoice, InvoiceItem
    from app.services.invoices import InvoiceService

    invoice = Invoice(invoice_number="INV-OVERRIDE-TEST", status="OPEN", total_amount_usd=Decimal("10"))
    db_session.add(invoice)
    await db_session.flush()
    invoice_id = invoice.id
    db_session.add(InvoiceItem(invoice_id=invoice_id, product_name_snapshot="Item",
        category_name_snapshot="Test", unit_price_usd=Decimal("10"), quantity=1,
        line_total_usd=Decimal("10")))
    await db_session.commit()
    payment = PaymentCreate(currency="EGP", amount_applied="540.00", exchange_rate="54",
        amount_usd_equivalent="10.00", rate_source="MANUAL", payment_method="CASH",
        override_reason="Agreed rate")
    result = await InvoiceService(db_session).checkout(invoice_id, [payment])
    assert result.rate_overrides == [{"currency": "EGP", "rate": "54", "reason": "Agreed rate"}]

async def test_pin_changed_during_fetch_is_respected(db_session):
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from app.services.exchange_rates import ExchangeRateService
    from app.services.rate_providers import PublishedRate
    from datetime import date

    service = ExchangeRateService(db_session)
    now = datetime.now(timezone.utc)
    await service.store_published_rate(PublishedRate(Decimal("50"), date(2026, 12, 22), "CBE"), now)
    current = await service.repository.get_current("EGP")
    await db_session.commit()
    other_sessions = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with other_sessions() as other:
        async with other.begin():
            pinned = await ExchangeRateService(other).repository.get_current("EGP", for_update=True)
            pinned.pinned = True
    assert not current.pinned
    assert not await service.store_published_rate(PublishedRate(Decimal("51"), date(2026, 12, 23), "CBE"), now)
