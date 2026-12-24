from sqlalchemy import text

from app.services.rate_schedule import reconcile_attempts


async def test_startup_reconciles_only_running_attempts(db_session):
    await db_session.execute(text("""
        INSERT INTO rate_fetch_attempts (banking_date, slot, status)
        VALUES ('2026-12-23', 'daily', 'RUNNING'), ('2026-12-23', 'retry', 'OK')
    """))
    assert await reconcile_attempts(db_session) == 1
    rows = (await db_session.execute(text("SELECT status, message FROM rate_fetch_attempts ORDER BY slot"))).all()
    assert rows[0].status == "FAILED" and "stopped" in rows[0].message
    assert rows[1].status == "OK"
    assert await reconcile_attempts(db_session) == 0
