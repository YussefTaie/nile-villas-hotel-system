from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import text


async def test_legacy_manual_rates_are_unpinned_without_changing_history(db_session):
    await db_session.execute(text("""
        INSERT INTO exchange_rates
            (currency, rate_to_usd, source, pinned, is_current, effective_from, effective_to, rate_date)
        VALUES
            ('EGP', 49, 'MANUAL', TRUE, FALSE, now() - interval '3 days', now() - interval '2 days', NULL),
            ('EGP', 50, 'MANUAL', TRUE, TRUE, now() - interval '2 days', NULL, NULL),
            ('EUR', 0.9, 'MANUAL', TRUE, TRUE, now() - interval '1 day', NULL, current_date - 1)
    """))
    query = text("""
        SELECT id, currency, rate_to_usd, source, is_current, effective_from,
               effective_to, rate_date, fetched_at, provider, created_at, pinned
        FROM exchange_rates ORDER BY id
    """)
    before = (await db_session.execute(query)).all()
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision("d52a81b079e3").module
    connection = await db_session.connection()

    def apply_migration(sync_connection):
        with Operations.context(MigrationContext.configure(sync_connection)):
            script.upgrade()

    await connection.run_sync(apply_migration)
    after = (await db_session.execute(query)).all()
    assert [row[:-1] for row in after] == [row[:-1] for row in before]
    assert [row.pinned for row in after] == [False, False, True]
