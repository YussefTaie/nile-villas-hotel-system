from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import make_url

from app.db import backup


@pytest.fixture
def skip_version_check(monkeypatch):
    monkeypatch.setattr(backup, "check_pg_dump", lambda _url: "pg_dump")


def test_backup_creates_timestamped_archive_before_returning(tmp_path, monkeypatch, skip_version_check):
    monkeypatch.setattr(backup.settings, "DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/example")

    def dump(args, *, env, check):
        assert args[:2] == ["pg_dump", "-Fc"]
        assert env["PGDATABASE"] == "example"
        assert check
        Path(args[-1]).write_bytes(b"archive")

    monkeypatch.setattr(backup.subprocess, "run", dump)
    path = backup.create_backup(tmp_path)
    assert path.suffix == ".dump" and path.read_bytes() == b"archive"


def test_backup_failure_stops_and_empty_archive_is_rejected(tmp_path, monkeypatch, skip_version_check):
    monkeypatch.setattr(backup.settings, "DATABASE_URL", "postgresql+psycopg://user@localhost/example")

    def fail(args, **_kwargs):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(backup.subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        backup.create_backup(tmp_path)
    monkeypatch.setattr(backup.subprocess, "run", lambda *_args, **_kwargs: None)
    with pytest.raises(RuntimeError, match="missing or empty"):
        backup.create_backup(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_failed_dump_removes_partial_file(tmp_path, monkeypatch, skip_version_check):
    def fail(args, **_kwargs):
        Path(args[-1]).write_bytes(b"partial")
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(backup.subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        backup.create_backup(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_backup_retention_deletes_only_old_archives(tmp_path, monkeypatch, caplog, skip_version_check):
    monkeypatch.setattr(backup.settings, "BACKUP_RETENTION_COUNT", 2)
    for name in ("nile-villas-old.dump", "nile-villas-older.dump", "other.dump"):
        (tmp_path / name).write_bytes(b"archive")
    monkeypatch.setattr(
        backup.subprocess, "run",
        lambda args, **_kwargs: Path(args[-1]).write_bytes(b"archive"),
    )
    path = backup.create_backup(tmp_path)
    assert path.is_file()
    assert (tmp_path / "other.dump").is_file()
    assert len(list(tmp_path.glob("nile-villas-*.dump"))) == 2
    assert "Deleted old backup" in caplog.text


@pytest.mark.parametrize("client,server,compatible", [
    ("16.4", 170003, False),
    ("17.2", 170003, True),
    ("18.1", 170003, True),
    ("9.5.9", 90612, False),
])
def test_pg_dump_version_checked_before_backup(tmp_path, monkeypatch, client, server, compatible):
    monkeypatch.setattr(backup.shutil, "which", lambda _name: "pg_dump")
    monkeypatch.setattr(backup, "server_version", lambda _url: server)
    monkeypatch.setattr(
        backup.subprocess, "run",
        lambda *_args, **_kwargs: SimpleNamespace(stdout=f"pg_dump (PostgreSQL) {client}"),
    )
    url = make_url("postgresql+psycopg://postgres@localhost/example")
    if compatible:
        assert backup.check_pg_dump(url) == "pg_dump"
    else:
        with pytest.raises(RuntimeError, match=r"pg_dump .* older than PostgreSQL server .* Install PostgreSQL"):
            backup.check_pg_dump(url)
