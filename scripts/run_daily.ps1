# Daily run: collect tracked channels, observe discovered ones, run due discovery searches, build reports. Called by Windows Task Scheduler (see register_task.ps1).
# Exit codes: 0 = succeeded, 2 = partial (quota stop or some channels failed), other = failure.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Virtualenv not found at $Python. See README setup." }

# Back up the SQLite DB before touching it (keep 14 newest).
$Db = Join-Path $Root "data\yti.db"
$BackupDir = Join-Path $Root "database\backups"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
if (Test-Path $Db) {
    Copy-Item $Db (Join-Path $BackupDir ("yti-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".db"))
    Get-ChildItem $BackupDir -Filter "yti-*.db" | Sort-Object LastWriteTime -Descending |
        Select-Object -Skip 14 | Remove-Item
}

& $Python -m backend.app.cli daily
exit $LASTEXITCODE
