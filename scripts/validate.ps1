# One validation run, in stages, with PASS / FAIL / NOT YET on every line.
#
#   .\scripts\validate.ps1                    read-only: setup, tests, your data on a temp copy, every page
#   .\scripts\validate.ps1 -SkipTests         the same without pytest (faster)
#   .\scripts\validate.ps1 -Migrate           + back up, then migrate your database
#   .\scripts\validate.ps1 -LiveCheck         + Day 2 live check (uses quota; never restarts Day 1)
#   .\scripts\validate.ps1 -DailyRun          + one manual daily run (uses quota, writes your database)
#
# Without a switch nothing writes your database, your backups or .env, and nothing calls YouTube.
# This script never opens .env and has no way to restart the live check.
# The full report is saved under logs\ (not in git); its path is printed at the end. Paste that file back.
param(
    [switch]$SkipTests,
    [switch]$Migrate,
    [switch]$LiveCheck,
    [string]$Query = "",
    [switch]$DailyRun
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Virtualenv not found at $Python. See README setup." }

$env:PYTHONIOENCODING = "utf-8"
$PyArgs = @((Join-Path $Root "scripts\validate.py"))
if ($SkipTests) { $PyArgs += "--skip-tests" }
if ($Migrate) { $PyArgs += "--migrate" }
if ($LiveCheck) { $PyArgs += "--live-check" }
if ($LiveCheck -and $Query) { $PyArgs += @("--query", $Query) }
if ($DailyRun) { $PyArgs += "--daily-run" }

# Python runs under "Continue": the app logs to stderr, and Windows PowerShell 5.1 turns stderr lines
# into errors under "Stop". The result is judged by the exit code (0 = no FAIL line).
$ErrorActionPreference = "Continue"
& $Python @PyArgs
$Exit = $LASTEXITCODE
$ErrorActionPreference = "Stop"

$Latest = Get-ChildItem (Join-Path $Root "logs") -Filter "validation-*.txt" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($Latest) {
    try {
        Get-Content -Raw -Encoding UTF8 $Latest.FullName | Set-Clipboard
        Write-Host ""
        Write-Host "The report is on your clipboard (also saved at $($Latest.FullName)). Credentials in it are redacted."
    } catch {
        Write-Host "Couldn't copy to the clipboard; open $($Latest.FullName) and copy it from there."
    }
}
exit $Exit
