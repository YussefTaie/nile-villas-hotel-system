"""Transactional invoice and line-item business operations."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.invoice import Invoice, InvoiceItem
from app.models.product import Product
from app.models.payment import Payment
from app.models.tip import Tip
from app.repositories.invoices import InvoiceRepository
from app.schemas.invoices import InvoiceStatus, PaymentCreate
from app.services.exchange_rates import exceeds_rate_band, rate_matches_current
from app.services.currency_conversion import converted_usd
from app.services.banking_days import banking_age
from app.services.rate_schedule import CAIRO
from app.services.idempotency import find_creation


class InvoiceNotFound(Exception):
    pass


class InvoiceItemNotFound(Exception):
    pass


class InvoiceProductNotFound(Exception):
    pass


class InvoiceConflict(Exception):
    pass


class InvoiceProductUnavailable(Exception):
    pass


class CheckoutValidationError(Exception):
    pass


class InvoiceService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = InvoiceRepository(session)

    async def create_invoice(self, idempotency_key: str | None = None) -> Invoice:
        async with self.session.begin():
            if idempotency_key is not None:
                existing = await find_creation(self.session, Invoice, "create_invoice", idempotency_key)
                if existing is not None:
                    detail = await self.repository.get_invoice_detail(existing.id)
                    assert detail is not None
                    return detail
            invoice = await self.repository.create_invoice()
            invoice.idempotency_key = idempotency_key
            await self.session.flush()
            detail = await self.repository.get_invoice_detail(invoice.id)
            assert detail is not None
            return detail

    async def list_invoices(
        self,
        *,
        invoice_status: InvoiceStatus | None,
        created_from: datetime | None,
        created_to: datetime | None,
        offset: int,
        limit: int,
        invoice_number: str | None = None,
    ) -> dict[str, object]:
        normalized_invoice_number = invoice_number.strip() if invoice_number else None
        invoices, total = await self.repository.list_invoices(
            invoice_status=invoice_status,
            created_from=created_from,
            created_to=created_to,
            invoice_number=normalized_invoice_number or None,
            offset=offset,
            limit=limit,
        )
        return {"items": invoices, "total": total, "offset": offset, "limit": limit}

    async def get_invoice(self, invoice_id: int) -> Invoice:
        invoice = await self.repository.get_invoice_detail(invoice_id)
        if invoice is None:
            raise InvoiceNotFound
        return invoice

    async def cancel(self, invoice_id: int) -> Invoice:
        async with self.session.begin():
            invoice = await self.repository.get_invoice(invoice_id, for_update=True)
            if invoice is None:
                raise InvoiceNotFound
            if invoice.status != "OPEN":
                raise InvoiceConflict("Only OPEN invoices can be cancelled")
            invoice.status = "CANCELLED"
            invoice.cancelled_at = datetime.now(timezone.utc)
            await self.session.flush()
            await self.session.refresh(invoice, attribute_names=["updated_at"])
            return invoice

    async def _lock_open_invoice(self, invoice_id: int) -> Invoice:
        invoice = await self.repository.get_invoice(invoice_id, for_update=True)
        if invoice is None:
            raise InvoiceNotFound
        if invoice.status != "OPEN":
            raise InvoiceConflict("Items can only be changed on OPEN invoices")
        return invoice

    async def _detail_after_update(self, invoice: Invoice) -> Invoice:
        await self.repository.recalculate_total(invoice)
        await self.session.flush()
        detail = await self.repository.get_invoice_detail(invoice.id)
        assert detail is not None
        return detail

    async def add_item(self, invoice_id: int, product_id: int, quantity: int) -> Invoice:
        async with self.session.begin():
            invoice = await self._lock_open_invoice(invoice_id)
            product_info = await self.repository.get_product_for_invoice(product_id)
            if product_info is None:
                raise InvoiceProductNotFound
            product, category_name = product_info
            if not product.is_active or not product.is_available:
                raise InvoiceProductUnavailable("Product is inactive or unavailable")
            line_total = product.unit_price_usd * quantity
            await self.repository.add_item(
                InvoiceItem(
                    invoice_id=invoice.id,
                    product_id=product.id,
                    product_name_snapshot=product.name,
                    category_name_snapshot=category_name,
                    unit_price_usd=product.unit_price_usd,
                    quantity=quantity,
                    line_total_usd=line_total,
                )
            )
            await self.session.flush()
            return await self._detail_after_update(invoice)

    async def update_item_quantity(
        self, invoice_id: int, item_id: int, quantity: int
    ) -> Invoice:
        async with self.session.begin():
            invoice = await self._lock_open_invoice(invoice_id)
            item = await self.repository.get_invoice_item(invoice_id, item_id, for_update=True)
            if item is None:
                raise InvoiceItemNotFound
            item.quantity = quantity
            item.line_total_usd = item.unit_price_usd * quantity
            await self.session.flush()
            return await self._detail_after_update(invoice)

    async def remove_item(self, invoice_id: int, item_id: int) -> Invoice:
        async with self.session.begin():
            invoice = await self._lock_open_invoice(invoice_id)
            item = await self.repository.get_invoice_item(invoice_id, item_id, for_update=True)
            if item is None:
                raise InvoiceItemNotFound
            await self.repository.delete_item(item)
            await self.session.flush()
            return await self._detail_after_update(invoice)

    async def list_payments(self, invoice_id: int) -> list[Payment]:
        if await self.repository.get_invoice(invoice_id) is None:
            raise InvoiceNotFound
        return await self.repository.list_payments(invoice_id)

    async def checkout(self, invoice_id: int, payments: list[PaymentCreate], stale_rate_confirmed: bool = False,
                       tip_amount: Decimal | None = None) -> Invoice:
        async with self.session.begin():
            invoice = await self._lock_open_invoice(invoice_id)
            if invoice.total_amount_usd <= 0:
                raise InvoiceConflict("Invoice total must be greater than zero")
            # Load line items inside the transaction after the invoice row lock.
            detail = await self.repository.get_invoice_detail(invoice.id)
            if detail is None or not detail.items:
                raise InvoiceConflict("Invoice must contain at least one item")
            total = Decimal(invoice.total_amount_usd).quantize(Decimal("0.01"))
            locked_rates = {}
            foreign_currencies = sorted({
                payment.currency for payment in payments if payment.currency != "USD"
            })
            for currency in foreign_currencies:
                locked_rates[currency] = await self.repository.get_current_exchange_rate(currency)
            stale_rates = {}
            today = datetime.now(CAIRO).date()
            for payment in payments:
                if payment.currency == "USD":
                    continue
                current = locked_rates[payment.currency]
                if current is None or (payment.override_reason is not None and payment.exchange_rate != current.rate_to_usd):
                    continue
                published = getattr(current, "rate_date", None)
                effective = getattr(current, "effective_from", None)
                rate_day = published or (effective.astimezone(CAIRO).date() if effective else None)
                age = banking_age(rate_day, today)
                if age is not None and age > 4:
                    stale_rates[payment.currency] = {"currency": payment.currency, "rate": str(current.rate_to_usd),
                                                     "rate_date": rate_day.isoformat()}
            if stale_rates and not stale_rate_confirmed:
                raise CheckoutValidationError("Stale exchange rates require explicit confirmation")
            converted: list[Decimal] = []
            for payment in payments:
                if payment.currency == "USD":
                    if payment.override_reason is not None:
                        raise CheckoutValidationError("USD payments cannot override the base rate")
                    if payment.exchange_rate != Decimal("1") or payment.rate_source != "BASE":
                        raise CheckoutValidationError("USD payments must use exchange_rate 1 and rate_source BASE")
                elif payment.rate_source not in {"MANUAL", "CENTRAL_BANK"}:
                    raise CheckoutValidationError("Foreign currency payments must use MANUAL or CENTRAL_BANK rates")
                else:
                    current_rate = locked_rates[payment.currency]
                    if payment.override_reason is not None:
                        if payment.rate_source != "MANUAL" or not payment.override_reason.strip():
                            raise CheckoutValidationError("A manual override requires a reason")
                        if payment.override_confirmed and not (payment.confirmed_by or "").strip():
                            raise CheckoutValidationError("Enter the confirming operator name")
                        if current_rate and exceeds_rate_band(payment.exchange_rate, current_rate.rate_to_usd):
                            if not payment.override_confirmed or not (payment.confirmed_by or "").strip():
                                raise CheckoutValidationError("Rate exceeds the 10% band; explicit confirmation and operator name required")
                    elif current_rate is None:
                        raise CheckoutValidationError(f"No current {payment.currency} exchange rate exists")
                    elif not rate_matches_current(current_rate, payment.exchange_rate, payment.rate_source):
                        raise CheckoutValidationError(
                            f"{payment.currency} exchange rate changed; refresh rates and retry checkout"
                        )
                computed = converted_usd(payment.amount_applied, payment.exchange_rate)
                if computed <= 0:
                    raise CheckoutValidationError("Payment USD equivalent rounds to zero")
                converted.append(computed)

            if len(payments) == 1:
                if payments[0].amount_usd_equivalent not in {converted[0], total}:
                    raise CheckoutValidationError(
                        "amount_usd_equivalent must match the rounded conversion"
                    )
                if abs(converted[0] - total) > Decimal("0.01"):
                    raise InvoiceConflict("Payment rounding difference cannot exceed 0.01 USD")
                converted[0] = total
            else:
                for payment, computed in zip(payments[:-1], converted[:-1], strict=True):
                    if payment.amount_usd_equivalent != computed:
                        raise CheckoutValidationError(
                            "amount_usd_equivalent must match the rounded conversion for each payment"
                        )
                prior_total = sum(converted[:-1], Decimal("0.00"))
                if prior_total >= total:
                    raise InvoiceConflict("Payments exceed the invoice total")
                remainder = total - prior_total
                if abs(converted[-1] - remainder) > Decimal("0.01"):
                    raise InvoiceConflict(
                        "Split payments must settle the invoice; last payment rounding difference cannot exceed 0.01 USD"
                    )
                if payments[-1].amount_usd_equivalent not in {converted[-1], remainder}:
                    raise CheckoutValidationError(
                        "Last payment USD equivalent must match its rounded conversion or the remaining balance"
                    )
                converted[-1] = remainder

            if any(value <= 0 for value in converted) or sum(converted, Decimal("0.00")) != total:
                raise InvoiceConflict("Payments must equal the invoice total without overpayment")

            for payment, equivalent in zip(payments, converted, strict=True):
                await self.repository.add_payment(Payment(
                    invoice_id=invoice.id,
                    currency=payment.currency,
                    amount_applied=payment.amount_applied,
                    exchange_rate=payment.exchange_rate,
                    amount_usd_equivalent=equivalent,
                    rate_source=payment.rate_source,
                    rate_provider=("BASE" if payment.currency == "USD" else "MANUAL" if payment.override_reason is not None
                                   else getattr(locked_rates.get(payment.currency), "provider", None) or payment.rate_source),
                    payment_method=payment.payment_method,
                ))
            if tip_amount is not None:
                last = payments[-1]
                tip_usd = converted_usd(tip_amount, last.exchange_rate)
                if tip_amount <= 0 or tip_usd <= 0:
                    raise CheckoutValidationError("Tip must convert to at least $0.01 USD")
                self.session.add(Tip(
                    invoice_id=invoice.id, currency=last.currency, amount_received=tip_amount,
                    exchange_rate=last.exchange_rate, amount_usd_equivalent=tip_usd,
                    rate_source=last.rate_source, payment_method=last.payment_method,
                ))
            invoice.rate_overrides = [
                {"currency": p.currency, "rate": str(p.exchange_rate), "reason": p.override_reason.strip(),
                 **({"confirmed_by": p.confirmed_by.strip(), "confirmed_at": datetime.now(timezone.utc).isoformat()}
                    if p.override_confirmed and p.confirmed_by else {})}
                for p in payments if p.currency != "USD" and p.override_reason
            ] or None
            invoice.stale_rate_confirmations = [
                {**record, "confirmed_at": datetime.now(timezone.utc).isoformat()}
                for record in stale_rates.values()
            ] or None
            invoice.status = "PAID"
            invoice.completed_at = datetime.now(timezone.utc)
            await self.session.flush()
            # The database trigger updates this server-managed field and SQLAlchemy
            # expires it after flush; refresh it before FastAPI serializes the model.
            await self.session.refresh(invoice, attribute_names=["updated_at"])
            return invoice
