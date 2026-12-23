from pathlib import Path
import subprocess

import pytest

from app.db import backup


def test_backup_creates_timestamped_archive_before_returning(tmp_path, monkeypatch):
    monkeypatch.setattr(backup.settings, "DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/example")

    def dump(args, *, env, check):
        assert args[:2] == ["pg_dump", "-Fc"]
        assert env["PGDATABASE"] == "example"
        assert check
        Path(args[-1]).write_bytes(b"archive")

    monkeypatch.setattr(backup.subprocess, "run", dump)
    path = backup.create_backup(tmp_path)
    assert path.suffix == ".dump" and path.read_bytes() == b"archive"


def test_backup_failure_stops_and_empty_archive_is_rejected(tmp_path, monkeypatch):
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


def test_failed_dump_removes_partial_file(tmp_path, monkeypatch):
    def fail(args, **_kwargs):
        Path(args[-1]).write_bytes(b"partial")
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(backup.subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        backup.create_backup(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_backup_retention_deletes_only_old_archives(tmp_path, monkeypatch, caplog):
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
