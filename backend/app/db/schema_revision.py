"""Compare the database revision with the repository's Alembic head."""

from pathlib import Path
import asyncio
from dataclasses import dataclass

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, OperationalError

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


@dataclass(frozen=True)
class SchemaStatus:
    current: tuple[str, ...] | None
    expected: tuple[str, ...]
    skipped: bool = False

    @property
    def ready(self) -> bool:
        return self.skipped or (self.current is not None and self.current == self.expected)

    @property
    def actual_label(self) -> str | None:
        return None if self.current is None else revision_label(self.current)

    @property
    def message(self) -> str:
        actual = self.actual_label or "unavailable"
        return (
            f"Database revision {actual}; expected {revision_label(self.expected)}. "
            "Check PostgreSQL, then run alembic upgrade head."
        )


async def read_schema_status() -> SchemaStatus:
    expected = migration_heads()
    if settings.SKIP_SCHEMA_REVISION_CHECK:
        return SchemaStatus(None, expected, skipped=True)
    async with engine.connect() as connection:
        current = await connection.run_sync(database_revisions)
    return SchemaStatus(current, expected)


async def wait_for_schema() -> SchemaStatus:
    """Bound the entire startup wait, including connection attempts."""
    deadline = asyncio.get_running_loop().time() + settings.DATABASE_STARTUP_TIMEOUT_SECONDS
    for attempt in range(settings.DATABASE_STARTUP_ATTEMPTS):
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            break
        try:
            return await asyncio.wait_for(read_schema_status(), timeout=remaining)
        except (OperationalError, OSError, TimeoutError):
            pass
        except DBAPIError as exc:
            if not exc.connection_invalidated:
                raise
        remaining = deadline - asyncio.get_running_loop().time()
        if attempt + 1 < settings.DATABASE_STARTUP_ATTEMPTS and remaining > 0:
            await asyncio.sleep(min(2 ** min(attempt, 2), remaining))
    return SchemaStatus(None, migration_heads())
