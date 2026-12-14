# Daily run: collect tracked channels, observe discovered ones, run due discovery searches, build reports. Called by Windows Task Scheduler (see register_task.ps1).
# Exit codes: 0 = succeeded (or nothing needed with -IfNeeded), 2 = partial (quota stop or some
# channels failed), 3 = another run was in progress, other = failure.
# -IfNeeded: skip everything, backup included, when today's run already succeeded, one is in
# progress, or 3 ran today (see register_task.ps1).
param([switch]$IfNeeded)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Virtualenv not found at $Python. See README setup." }

if ($IfNeeded) {
    $ErrorActionPreference = "Continue"
    & $Python -m backend.app.cli daily --check
    $CheckExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($CheckExit -eq 3) { exit 0 }
    if ($CheckExit -ne 0) { throw "Could not check today's runs (exit $CheckExit)." }
}

# Back up the database first (SQLite online backup, safe while the dashboard is open),
# keep the 14 newest, and apply the 30-day API-data rule to every backup file.
# Python runs under "Continue": the app writes its INFO log lines to stderr, and Windows
# PowerShell 5.1 turns each stderr line into a terminating error under "Stop" whenever
# output is redirected (for example `run_daily.ps1 *> run.log`). Success is judged by the
# exit code alone.
$ErrorActionPreference = "Continue"
& $Python -m backend.app.cli backup
$BackupExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($BackupExit -ne 0 -and $BackupExit -ne 2) { throw "Backup failed (exit $BackupExit); daily run not started." }
if ($BackupExit -eq 2) { Write-Warning "A backup file could not be cleaned; see the output above." }

$ErrorActionPreference = "Continue"
if ($IfNeeded) { & $Python -m backend.app.cli daily --if-needed } else { & $Python -m backend.app.cli daily }
$DailyExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($DailyExit -eq 0 -and $BackupExit -eq 2) { exit 2 }
exit $DailyExit
