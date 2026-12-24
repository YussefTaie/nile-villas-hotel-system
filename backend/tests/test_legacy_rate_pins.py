from decimal import Decimal

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import text


async def test_legacy_manual_rates_are_unpinned_without_changing_history(db_session):
    await db_session.execute(text("""
        INSERT INTO exchange_rates (currency, rate_to_usd, source, pinned, is_current, effective_from)
        VALUES ('EGP', 50, 'MANUAL', TRUE, TRUE, now())
    """))
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision("d52a81b079e3").module
    connection = await db_session.connection()

    def apply_migration(sync_connection):
        with Operations.context(MigrationContext.configure(sync_connection)):
            script.upgrade()

    await connection.run_sync(apply_migration)
    row = (await db_session.execute(text(
        "SELECT rate_to_usd, source, pinned, is_current, effective_to FROM exchange_rates"
    ))).one()
    assert row == (Decimal("50"), "MANUAL", False, True, None)
