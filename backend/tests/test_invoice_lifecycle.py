from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.services.invoices import InvoiceConflict
from app.services.invoices import InvoiceService
from app.models.category import Category
from app.models.product import Product
from app.repositories.dashboard import DashboardRepository
from tests.test_checkout import payment, service


@pytest.mark.asyncio
async def test_cancel_open_invoice_prevents_edit_and_checkout():
    instance, _session, repository = service()
    invoice = await instance.cancel(9)
    assert repository.locked
    assert invoice.status == "CANCELLED"
    assert invoice.cancelled_at.tzinfo == timezone.utc
    with pytest.raises(InvoiceConflict):
        await instance.add_item(9, 1, 1)
    with pytest.raises(InvoiceConflict):
        await instance.checkout(9, [payment("USD", "100", "1", "100", "BASE")])


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["PAID", "CANCELLED"])
async def test_cancellation_rejects_non_open_invoices(status):
    instance, _session, _repository = service(status=status)
    with pytest.raises(InvoiceConflict):
        await instance.cancel(9)


@pytest.mark.asyncio
async def test_resume_and_cancel_in_postgres(db_session):
    category = Category(name="Drinks")
    db_session.add(category)
    await db_session.flush()
    product = Product(category_id=category.id, name="Coffee", unit_price_usd=Decimal("10"))
    db_session.add(product)
    await db_session.commit()
    product_id = product.id
    service = InvoiceService(db_session)
    invoice_id = (await service.create_invoice()).id
    await service.add_item(invoice_id, product_id, 1)
    assert (await service.get_invoice(invoice_id)).status == "OPEN"
    # Finish the saved invoice through the same checkout service.
    await db_session.commit()
    paid = await service.checkout(invoice_id, [payment("USD", "10", "1", "10", "BASE")])
    assert paid.status == "PAID"
    with pytest.raises(InvoiceConflict):
        await service.cancel(invoice_id)
    cancelled_id = (await service.create_invoice()).id
    await service.add_item(cancelled_id, product_id, 1)
    cancelled = await service.cancel(cancelled_id)
    assert cancelled.status == "CANCELLED" and cancelled.cancelled_at is not None
    with pytest.raises(InvoiceConflict):
        await service.add_item(cancelled_id, product_id, 1)
    with pytest.raises(InvoiceConflict):
        await service.checkout(cancelled_id, [payment("USD", "10", "1", "10", "BASE")])
    await db_session.commit()
    now = datetime.now(timezone.utc)
    report = await DashboardRepository(db_session).summarize(
        interval_start=now - timedelta(days=1), interval_end=now + timedelta(days=1)
    )
    assert report["invoice_sales"]["completed_invoice_count"] == 1
    assert report["invoice_sales"]["total_sales_usd"] == Decimal("10")
