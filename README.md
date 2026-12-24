# Nile Villas hotel billing

Nile Villas records guest invoices, payments and independent tips. Staff manage
the product catalog and exchange rates, resume or cancel open invoices, and
review sales and collections by reporting date. The backend uses FastAPI,
SQLAlchemy, Alembic and PostgreSQL. The frontend uses React and Vite.

## Windows prerequisites

Install Python 3.13, Node.js 22.13 or newer, and PostgreSQL 18. Make
`python`, `node`, `npm.cmd`, `psql`, `createdb`, `pg_dump` and
`pg_restore` available in PowerShell. Open PowerShell in the repository root.
The commands below assume PostgreSQL is on this PC at port 5432.

## Install and initialize

Create the database using your PostgreSQL administrator account. Enter its
password when prompted. Use a separate application database account if one is
already provisioned and substitute its name and password in the URL.

```powershell
createdb -h localhost -p 5432 -U postgres -W nile_villas_system
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example backend/.env
notepad backend/.env
```

Set these values in `backend/.env`. Replace the example password and secret.
URL-encode special characters in the database username and password.

```dotenv
PROJECT_NAME=Nile Villas System
API_V1_PREFIX=/api/v1
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/nile_villas_system
SECRET_KEY=REPLACE_WITH_A_RANDOM_VALUE
OPERATOR_USERNAME=operator
OPERATOR_PASSWORD=REPLACE_WITH_A_STRONG_PASSWORD
REPORTING_TIMEZONE=Africa/Cairo
ECHO_SQL=False
SKIP_SCHEMA_REVISION_CHECK=False
```

`OPERATOR_PASSWORD` is required at startup regardless of `HOST` and must be
at least 12 characters. For local development without a login screen,
explicitly set `ALLOW_NO_AUTH=1`; the server prints a startup warning stating
that login is disabled.

`SECRET_KEY` must be at least 32 characters and must not be a placeholder
value. Generate one with:

```powershell
backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Logged-out session revocations and login rate-limit counters persist across
restarts in `.runtime/auth_state.json` (override with `AUTH_STATE_PATH`).

The timezone must be an IANA name. Restart the backend and reload the browser
after changing it. Environment variables override the file. The frontend uses
`/api/v1` by default. For development, `frontend/.env` can override
`VITE_API_BASE_URL` and `VITE_API_PROXY_TARGET`. Keep the default API path
for the single-PC production build.

Startup checks that the database revision matches the Alembic head. Connection
attempts are bounded by `DATABASE_STARTUP_ATTEMPTS` (default 10) and
`DATABASE_STARTUP_TIMEOUT_SECONDS` (default 30). If PostgreSQL is unavailable
or the revision differs, the UI remains available and API requests return 503.
The app periodically retries and resumes API service when the database is ready. Run
`alembic upgrade head` from the backend directory after updating code.
`SKIP_SCHEMA_REVISION_CHECK=True` bypasses the startup check when explicitly
needed. The health endpoint still reports the database revision and returns 503
when it differs from head. The response includes `schema_check_skipped` and
startup logs a warning when the check is disabled. Check `/health` or
`/api/v1/health`.

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m alembic upgrade head
Set-Location ../frontend
npm.cmd ci
Set-Location ..
```

## Development

Run the backend in one PowerShell window.

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Run the frontend in another window from the repository root.

```powershell
Set-Location frontend
npm.cmd run dev
```

Open http://127.0.0.1:5173. The Vite server forwards API requests to port 8000.
The API documentation is at http://127.0.0.1:8000/docs. Use Ctrl+C to stop
each development server.

## Run on one Windows PC

Stop development servers first. From the repository root, build and start.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run build
Set-Location ..
./scripts/start.ps1
```

Open http://127.0.0.1:8000 in the browser on that PC. FastAPI serves the built
frontend and API together. The start script creates a timestamped PostgreSQL
dump, applies migrations, and starts the backend in the background. If backup
or migration fails it stops before launching the backend. Logs are under
`.runtime`. PostgreSQL and `pg_dump` must be available. Stop the app with

```powershell
./scripts/stop.ps1
```

After updating code, stop the app, rebuild the frontend as above, then start it
again. The start script handles backup and migration. The stop script terminates
the recorded backend process tree. This setup is intended for the local PC.

For a foreground launch without the backup wrapper, build the frontend and
apply migrations as above, then run the backend directly:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 on that PC. Stop the server with Ctrl+C.

## Expose the app on the local network

On a trusted private network, bind the backend to all interfaces. These
environment variables also configure the `python -m app.main` launcher:

```powershell
Set-Location backend
$env:HOST = "0.0.0.0"
$env:PORT = "8000"
./.venv/Scripts/python.exe -m uvicorn app.main:app --host $env:HOST --port $env:PORT
```

Allow inbound TCP traffic on the chosen port in Windows Defender Firewall
(run PowerShell as Administrator):

```powershell
New-NetFirewallRule -DisplayName "Nile Villas" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -Profile Private
```

Run `ipconfig` on the server PC and open `http://<server-ip>:8000` from a
device on the same network. Remove the firewall rule when access is no longer
needed:

```powershell
Remove-NetFirewallRule -DisplayName "Nile Villas"
```

## PostgreSQL backup and restore

The start script retains the most recent 10 successful dumps in
`backend/backups/`. Set `BACKUP_RETENTION_COUNT` in `backend/.env` to change
the count. Failed backups are removed and are never included in retention.

Set `LOG_LEVEL` in `backend/.env` to control application logging
(`INFO` by default, with `DEBUG`, `WARNING`, `ERROR`, or `CRITICAL` available).

Run these commands in PowerShell from the repository root. Keep backups in a
separate protected location and retain copies off the PC. Enter the database
password when prompted. The example saves a custom-format archive locally.

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
$backup = "backups/nile-villas-$(Get-Date -Format yyyyMMdd-HHmmss).dump"
pg_dump -h localhost -p 5432 -U postgres -W -Fc -f $backup nile_villas_system
if ($LASTEXITCODE -ne 0) { throw "Backup failed" }
pg_restore --list $backup
```

Restore into a new, empty database. Replace the archive path with the file
you intend to restore. This leaves the existing database untouched.

```powershell
$backup = "backups/nile-villas-YYYYMMDD-HHMMSS.dump"
createdb -h localhost -p 5432 -U postgres -W nile_villas_restore
if ($LASTEXITCODE -ne 0) { throw "Database creation failed" }
pg_restore -h localhost -p 5432 -U postgres -W --exit-on-error --no-owner -d nile_villas_restore $backup
if ($LASTEXITCODE -ne 0) { throw "Restore failed" }
```

Verify the restored database before switching `DATABASE_URL` to it. Stop the
app before switching, then run `alembic upgrade head` against the restored
database and restart. Retain the original database until verification is complete.

## Tests and maintenance

Create a new, empty disposable database with a name ending in `_test`. Tests
drop and recreate its public schema. Never use a database containing hotel data.

```powershell
createdb -h localhost -p 5432 -U postgres -W nile_villas_system_test
$env:TEST_DATABASE_URL = "postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/nile_villas_system_test"
Set-Location backend
./.venv/Scripts/python.exe -m pytest -q
Set-Location ../frontend
node --experimental-strip-types --test tests/*.test.mjs
npm.cmd run typecheck
Set-Location ..
Remove-Item Env:TEST_DATABASE_URL
```

Creation request keys and retry behavior are described in
[`backend/IDEMPOTENCY.md`](backend/IDEMPOTENCY.md). The manual schema recovery
script in `backend/scripts` is only for the specific missing-table situation
described in its header. Inspect and back up the database before using it.
Normal installations use Alembic.

## Automatic USD to EGP exchange rates

The application fetches EGP per USD from the
[Frankfurter CBE provider route](https://api.frankfurter.dev/v2/providers/cbe/rates?base=USD&quotes=EGP).
CBE publishes its buy and sell rates in a website table. The mirrored rate is
their midpoint. The [blended Frankfurter route](https://api.frankfurter.dev/v2/rates?base=USD&quotes=EGP)
averages multiple central banks and is unsuitable for this billing rate.

If CBE is unavailable, the app uses the EGP rate and publication timestamp
from ExchangeRate-API Open Access. Its required attribution is
[Rates By Exchange Rate API](https://www.exchangerate-api.com).
This fallback is a reference rate from a different provider.

The app attempts an update at 14:00 Africa/Cairo on Sunday through Thursday.
It retries at 16:00 if the stored publication date has not advanced to today.
On startup it catches up if the stored date is from an earlier banking day.
Friday and Saturday do not count toward rate age. Rates older than four
banking days are marked stale. The app records fetch attempts across restarts.

Configure RATE_PRIMARY_URL, RATE_FALLBACK_URL, RATE_TIMEOUT_SECONDS,
RATE_SCHEDULE_ENABLED, RATE_FETCH_HOUR and RATE_RETRY_HOUR in backend/.env.
Set RATE_SCHEDULE_ENABLED=false to disable automatic updates. Existing manual
rates are unpinned by the corrective migration. Use the pin control on the
Exchange Rates page to pin a rate or resume automatic updates. Newly entered
manual rates are pinned by default. Invoice overrides require a reason.
Changes exceeding 10% require explicit confirmation and an operator name.
Stale rates require confirmation at checkout. Confirmations are recorded
with the invoice.

Without internet, the app retains the last stored rate and displays the
failure. Checkout reads stored rates and remains available, including USD
payments when no foreign rate has been configured. Large changes exceeding
10% require independent provider confirmation. Rates retain up to six decimal
places and converted amounts round to two decimals.

PORT must be an integer from 1 to 65535. The default is 8000.
