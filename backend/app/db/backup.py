"""Create a PostgreSQL archive for the Windows start script."""

from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
from uuid import uuid4

import psycopg
from sqlalchemy.engine import make_url

from app.core.config import settings


def server_version(url) -> int:
    conninfo = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(conninfo, connect_timeout=5) as connection:
        return connection.info.server_version


def check_pg_dump(url) -> str:
    executable = shutil.which("pg_dump")
    if executable is None:
        raise RuntimeError("pg_dump was not found. Install PostgreSQL client tools and add their bin directory to PATH.")
    result = subprocess.run([executable, "--version"], capture_output=True, text=True, check=True)
    match = re.search(r"PostgreSQL\)?\s+(\d+)(?:\.(\d+))?", result.stdout)
    if not match:
        raise RuntimeError(f"Cannot determine pg_dump version from: {result.stdout.strip()}")
    major, minor = int(match[1]), int(match[2] or 0)
    client = (major,) if major >= 10 else (major, minor)
    version = server_version(url)
    server = (version // 10000,) if version >= 100000 else (version // 10000, version // 100 % 100)
    if client < server:
        client_label = ".".join(map(str, client))
        server_label = ".".join(map(str, server))
        raise RuntimeError(
            f"pg_dump {client_label} is older than PostgreSQL server {server_label}. "
            f"Install PostgreSQL {server_label} client tools and put their bin directory first on PATH."
        )
    return executable


def create_backup(directory: Path) -> Path:
    url = make_url(settings.DATABASE_URL)
    if not url.database:
        raise ValueError("DATABASE_URL must specify a database")
    executable = check_pg_dump(url)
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
        subprocess.run([executable, "-Fc", "-f", str(temporary)], env=env, check=True)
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
    try:
        print(create_backup(Path(__file__).resolve().parents[2] / "backups"))
    except (RuntimeError, OSError, subprocess.CalledProcessError, psycopg.Error) as exc:
        raise SystemExit(str(exc)) from exc
