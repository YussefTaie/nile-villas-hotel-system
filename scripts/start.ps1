$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root ".runtime"
$pidFile = Join-Path $runtime "backend.json"
$python = Join-Path $root "backend/.venv/Scripts/python.exe"
$index = Join-Path $root "frontend/dist/index.html"

if (-not (Test-Path -LiteralPath $python)) { throw "Create the backend virtual environment first." }
if (-not (Test-Path -LiteralPath $index)) { throw "Build the frontend first." }
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
if (Test-Path -LiteralPath $pidFile) {
    $saved = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
    $existing = Get-Process -Id $saved.id -ErrorAction SilentlyContinue
    if ($existing -and $existing.StartTime.ToUniversalTime().Ticks.ToString() -eq $saved.started) {
        throw "Nile Villas is already running."
    }
}
Write-Output "Checking pg_dump compatibility and creating PostgreSQL backup..."
Push-Location (Join-Path $root "backend")
try {
    $backup = & $python -m app.db.backup
    if ($LASTEXITCODE -ne 0) { throw "Backup failed. Backend was not started." }
    Write-Output "Backup saved to $backup"
    Write-Output "Applying Alembic migrations..."
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Migration failed. Backup: $backup" }
} finally {
    Pop-Location
}
Write-Output "Starting backend..."
$process = Start-Process -FilePath $python -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") `
    -WorkingDirectory (Join-Path $root "backend") -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $runtime "backend.out.log") `
    -RedirectStandardError (Join-Path $runtime "backend.err.log")
Start-Sleep -Seconds 2
if ($process.HasExited) { throw "Backend exited. See .runtime/backend.err.log." }
@{ id = $process.Id; started = $process.StartTime.ToUniversalTime().Ticks.ToString() } |
    ConvertTo-Json | Set-Content -LiteralPath $pidFile -Encoding utf8
Write-Output "Nile Villas started at http://127.0.0.1:8000"
