# Daily run: collect tracked channels, observe discovered ones, run due discovery searches, build reports. Called by Windows Task Scheduler (see register_task.ps1).
# Exit codes: 0 = succeeded, 2 = partial (quota stop or some channels failed), other = failure.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Virtualenv not found at $Python. See README setup." }

# Back up the database first (SQLite online backup, safe while the dashboard is open),
# keep the 14 newest, and apply the 30-day API-data rule to every backup file.
& $Python -m backend.app.cli backup
$BackupExit = $LASTEXITCODE
if ($BackupExit -ne 0 -and $BackupExit -ne 2) { throw "Backup failed (exit $BackupExit); daily run not started." }
if ($BackupExit -eq 2) { Write-Warning "A backup file could not be cleaned; see the output above." }

& $Python -m backend.app.cli daily
$DailyExit = $LASTEXITCODE
if ($DailyExit -eq 0 -and $BackupExit -eq 2) { exit 2 }
exit $DailyExit
