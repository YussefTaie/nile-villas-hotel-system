"""Compare the database revision with the repository's Alembic head."""

from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection

from app.core.config import settings
from app.db.session import engine


def migration_heads() -> tuple[str, ...]:
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    return tuple(sorted(ScriptDirectory.from_config(config).get_heads()))


def database_revisions(connection: Connection) -> tuple[str, ...]:
    return tuple(sorted(MigrationContext.configure(connection).get_current_heads()))


def revision_label(revisions: tuple[str, ...]) -> str:
    return ", ".join(revisions) if revisions else "unversioned"


async def check_schema_revision() -> None:
    if settings.SKIP_SCHEMA_REVISION_CHECK:
        return
    expected = migration_heads()
    async with engine.connect() as connection:
        current = await connection.run_sync(database_revisions)
    if current != expected:
        raise RuntimeError(
            f"Database schema revision {revision_label(current)} does not match "
            f"migration head {revision_label(expected)}. Run alembic upgrade head "
            "before starting the application."
        )
