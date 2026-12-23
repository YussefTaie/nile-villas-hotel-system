$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root ".runtime/backend.json"
if (-not (Test-Path -LiteralPath $pidFile)) { Write-Output "No recorded process."; return }
$saved = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
$process = Get-Process -Id $saved.id -ErrorAction SilentlyContinue
if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $saved.started) {
    # The Windows virtual environment launcher can have a child Python process.
    & taskkill.exe /PID $process.Id /T /F | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not stop the recorded process." }
}
Remove-Item -LiteralPath $pidFile
Write-Output "Nile Villas stopped."
