# One-command live check against the real YouTube Data API.
#
#   .\scripts\live_check.ps1                      # Day 1 now; again 20+ hours later, on a later local day, for Day 2
#   .\scripts\live_check.ps1 -Query "bug out bag" # test discovery with this search (default: your first saved query)
#   .\scripts\live_check.ps1 -Restart             # start a new two-day check
#   .\scripts\live_check.ps1 -NoSeed              # after Day 1 passes, don't add your channels to your own database
#
# It reads your API key the way the app does (YTI_YOUTUBE_API_KEY in .env or the environment)
# and works in its own database under data\live_check\, never in yours. The summary it prints
# has no key and no titles, and is copied to the clipboard so you can paste it back.
param(
    [string]$Query = "",
    [switch]$Restart,
    [switch]$NoSeed
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Virtualenv not found at $Python. See README setup." }

# UTF-8 output, so names in other languages don't break the console.
$env:PYTHONIOENCODING = "utf-8"
$CliArgs = @("-m", "backend.app.cli", "live-check")
if ($Query) { $CliArgs += @("--query", $Query) }
if ($Restart) { $CliArgs += "--restart" }
if ($NoSeed) { $CliArgs += "--no-seed" }

# Python runs under "Continue": the app logs to stderr, and Windows PowerShell 5.1 turns
# stderr lines into errors under "Stop". Success is judged by the exit code.
New-Item -ItemType Directory -Force (Join-Path $Root "data\live_check") | Out-Null
$ErrLog = Join-Path $Root "data\live_check\last_run_log.txt"
$ErrorActionPreference = "Continue"
& $Python @CliArgs 2> $ErrLog
$Exit = $LASTEXITCODE
$ErrorActionPreference = "Stop"

$Summary = Get-ChildItem (Join-Path $Root "data\live_check") -Filter "day*_summary.txt" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($Summary -and ($Exit -eq 0 -or $Exit -eq 2)) {
    try {
        Get-Content -Raw -Encoding UTF8 $Summary.FullName | Set-Clipboard
        Write-Host ""
        Write-Host "The summary above is on your clipboard (also saved at $($Summary.FullName))."
        Write-Host "It has no API key and no titles, so it is safe to paste back."
    } catch {
        Write-Host "Couldn't copy to the clipboard; open $($Summary.FullName) and copy it from there."
    }
}
switch ($Exit) {
    0 { Write-Host "Result: every check passed." }
    2 { Write-Host "Result: some checks failed (see the [FAIL] lines)." }
    4 { Write-Host "Nothing was run now (see the message above)." }
    default {
        Write-Host "Result: the check could not run (exit $Exit). Last lines of $ErrLog :"
        Get-Content $ErrLog -Tail 15 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $_" }
        Write-Host "Check those lines for anything private before pasting them."
    }
}
exit $Exit
