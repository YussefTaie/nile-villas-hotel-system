# Local schema upgrade · 2026-12-23

The local database was backed up before applying the missing migration.
The archive was saved under `backend/backups` and verified non-empty
(28,982 bytes). The archive is excluded from version control.

Before the upgrade, `alembic current` reported `9f41d6b30a72`.
The migration history was

```text
<base> -> 46720e92d170
46720e92d170 -> 9f41d6b30a72
9f41d6b30a72 -> 2b81a5c46d90 (head)
```

`alembic upgrade head` applied `2b81a5c46d90`. Afterwards, current
matched head, both `invoices` and `tips` had their `idempotency_key`
column and unique constraint, and the read-only invoice list returned HTTP 200.
No application rows were changed.
