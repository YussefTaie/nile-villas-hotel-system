"""Create a PostgreSQL archive for the Windows start script."""

from datetime import datetime, timezone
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
    subprocess.run(["pg_dump", "-Fc", "-f", str(path)], env=env, check=True)
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Backup is missing or empty: {path}")
    return path.resolve()


if __name__ == "__main__":
    print(create_backup(Path(__file__).resolve().parents[2] / "backups"))
