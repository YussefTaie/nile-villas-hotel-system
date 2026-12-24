from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import text


async def test_legacy_manual_rates_are_unpinned_without_changing_history(db_session):
    # Exercise the corrective migration against rows present at its predecessor.
    await db_session.execute(text("UPDATE alembic_version SET version_num = 'c47f260ad931'"))
    await db_session.execute(text("""
        INSERT INTO exchange_rates (currency, rate_to_usd, source, pinned, is_current, effective_from)
        VALUES ('EGP', 50, 'MANUAL', TRUE, TRUE, now())
    """))
    await db_session.commit()
    from alembic import command
    from alembic.config import Config
    from pathlib import Path
    import os
    from sqlalchemy.engine import make_url
    from app.core.config import settings
    # The fixture's connection identifies the disposable database.
    url = db_session.bind.url
    assert url.database.endswith(("_test", "_testing"))
    import subprocess, sys
    env = {**os.environ, "DATABASE_URL": url.render_as_string(hide_password=False)}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=Path(__file__).resolve().parents[1], env=env, check=True)
    row = (await db_session.execute(text(
        "SELECT rate_to_usd, source, pinned, is_current, effective_to FROM exchange_rates"
    ))).one()
    assert row == (Decimal("50"), "MANUAL", False, True, None)
