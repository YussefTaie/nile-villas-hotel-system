"""Transaction-scoped coordination for creation requests."""

from hashlib import sha256

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession


class IdempotencyConflict(Exception):
    pass


async def find_creation(session: AsyncSession, model, operation: str, key: str):
    # The operation is part of the lock key, and each table has its own unique key.
    digest = sha256(f"{operation}:{key}".encode()).digest()
    lock_id = int.from_bytes(digest[:8], "big", signed=True)
    await session.execute(text("SELECT pg_advisory_xact_lock(CAST(:id AS bigint))"), {"id": lock_id})
    return await session.scalar(select(model).where(model.idempotency_key == key))
