from types import SimpleNamespace
import asyncio

import pytest

from app.schemas.tips import TipCreate
from app.services.idempotency import IdempotencyConflict
from app.services.invoices import InvoiceService
from app.services.tips import TipService
from tests.test_financial_apis import FakeSession, TipRepo
from tests.conftest import TestSessionLocal


@pytest.mark.asyncio
async def test_invoice_creation_reuses_key(monkeypatch):
    rows = []

    async def find(_session, _model, _operation, key):
        return next((row for row in rows if row.idempotency_key == key), None)

    class Repository:
        async def create_invoice(self):
            row = SimpleNamespace(id=len(rows) + 1, idempotency_key=None)
            rows.append(row)
            return row

        async def get_invoice_detail(self, invoice_id):
            return next(row for row in rows if row.id == invoice_id)

    monkeypatch.setattr("app.services.invoices.find_creation", find)
    service = InvoiceService(FakeSession())
    service.repository = Repository()
    first = await service.create_invoice("one")
    assert (await service.create_invoice("one")).id == first.id
    assert (await service.create_invoice("two")).id != first.id
    assert len(rows) == 2


@pytest.mark.asyncio
async def test_tip_creation_reuses_key_and_rejects_changed_payload(monkeypatch):
    repo = TipRepo()

    async def find(_session, _model, _operation, key):
        return next((row for row in repo.tips if row.idempotency_key == key), None)

    monkeypatch.setattr("app.services.tips.find_creation", find)
    service = TipService(FakeSession())
    service.repository = repo
    payload = TipCreate(currency="USD", amount_received="5", exchange_rate="1",
                        amount_usd_equivalent="5", rate_source="BASE", payment_method="CASH")
    first = await service.create_tip(payload, "one")
    assert (await service.create_tip(payload, "one")).id == first.id
    with pytest.raises(IdempotencyConflict):
        await service.create_tip(payload.model_copy(update={"payment_method": "VISA"}), "one")
    assert (await service.create_tip(payload, "two")).id != first.id
    assert len(repo.tips) == 2


@pytest.mark.asyncio
async def test_concurrent_creation_keys_in_postgres(setup_database):
    assert TestSessionLocal is not None
    payload = TipCreate(currency="USD", amount_received="5", exchange_rate="1",
                        amount_usd_equivalent="5", rate_source="BASE", payment_method="CASH")

    async def invoice(key):
        async with TestSessionLocal() as session:
            return (await InvoiceService(session).create_invoice(key)).id

    async def tip(key):
        async with TestSessionLocal() as session:
            return (await TipService(session).create_tip(payload, key)).id

    for create in (invoice, tip):
        first, retry = await asyncio.gather(create("same"), create("same"))
        assert first == retry
        assert await create("different") != first


@pytest.mark.asyncio
async def test_creation_headers_reuse_records_and_reject_changed_tip(client, setup_database):
    headers = {"Idempotency-Key": "request-one"}
    first = await client.post("/api/v1/invoices", headers=headers)
    retry = await client.post("/api/v1/invoices", headers=headers)
    assert first.status_code == retry.status_code == 201
    assert first.json()["id"] == retry.json()["id"]
    payload = {"currency": "USD", "amount_received": "5", "exchange_rate": "1",
               "amount_usd_equivalent": "5", "rate_source": "BASE", "payment_method": "CASH"}
    tip = await client.post("/api/v1/tips", headers=headers, json=payload)
    repeated = await client.post("/api/v1/tips", headers=headers, json=payload)
    changed = await client.post("/api/v1/tips", headers=headers, json={**payload, "payment_method": "VISA"})
    assert tip.status_code == repeated.status_code == 201
    assert tip.json()["id"] == repeated.json()["id"]
    assert changed.status_code == 409
