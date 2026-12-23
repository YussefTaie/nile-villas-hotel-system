"""Create a PostgreSQL archive for the Windows start script."""

from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from sqlalchemy.engine import make_url

from app.core.config import settings


def create_backup(directory: Path) -> Path:
    url = make_url(settings.DATABASE_URL)
    if not url.database:
        raise ValueError("DATABASE_URL must specify a database")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"nile-villas-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}-{uuid4().hex[:8]}.dump"
    env = os.environ.copy()
    for name, value in (("PGHOST", url.host), ("PGPORT", url.port),
                        ("PGUSER", url.username), ("PGPASSWORD", url.password)):
        if value is not None:
            env[name] = str(value)
    env["PGDATABASE"] = url.database
    temporary = path.with_suffix(".dump.partial")
    try:
        subprocess.run(["pg_dump", "-Fc", "-f", str(temporary)], env=env, check=True)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError(f"Backup is missing or empty: {temporary}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    backups = sorted(
        directory.glob("nile-villas-*.dump"),
        key=lambda item: (item == path, item.stat().st_mtime_ns, item.name),
        reverse=True,
    )
    for old in backups[settings.BACKUP_RETENTION_COUNT:]:
        old.unlink()
        logging.getLogger(__name__).warning("Deleted old backup %s", old)
    return path.resolve()


if __name__ == "__main__":
    print(create_backup(Path(__file__).resolve().parents[2] / "backups"))
