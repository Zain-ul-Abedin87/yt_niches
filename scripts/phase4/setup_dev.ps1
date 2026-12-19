# Phase 4 development environment on your PC: a separate worktree, a separate copy of your database and a separate
# port. Your own dashboard (port 8000, data\yti.db), the tester copies (8111-8113), the router (8100) and ngrok are
# not touched. This dev server is never put through ngrok and listens on 127.0.0.1 only.
#
# This script lives on claude/phase-4 only, so make the worktree first, from your normal project folder:
#   cd "D:\!Zain\yt_niches"
#   git fetch origin claude/phase-4
#   git worktree add --detach ..\yt_niches_phase4 origin/claude/phase-4
#   powershell -ExecutionPolicy Bypass -File ..\yt_niches_phase4\scripts\phase4\setup_dev.ps1
# (It also works when run from your main folder once that folder has the script.)
#
# Options:
#   -Port 8040            dev port (8000, 8100 and 8111-8113 are refused)
#   -FreshCopy            replace the dev database copy with a new copy of data\yti.db
#   -NoStart              set everything up but don't start the server
#
# What it does, in stages (it stops at the first FAIL):
#   1. git fetch origin claude/phase-4, then a worktree at ..\yt_niches_phase4 (your folder's branch is unchanged)
#   2. its own .venv with the project's requirements
#   3. copies data\yti.db read-only into ..\yt_niches_phase4\data\phase4-dev.db (online backup, integrity check)
#   4. migrates the COPY only (a backup of the copy goes to the worktree's data\backups)
#   5. starts the dev server in a new window: http://127.0.0.1:8040/today
# The dev server reads no .env file, so it has no YouTube or Anthropic key: nothing can use quota or AI credits.
param(
    [int]$Port = 8040,
    [switch]$FreshCopy,
    [switch]$NoStart
)
$ErrorActionPreference = "Stop"
function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "FAIL: $t" -ForegroundColor Red; exit 1 }
function Ok($t) { Write-Host "OK: $t" -ForegroundColor Green }
$Here = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
# Your main project folder is git's first ("main") worktree, wherever this script was started from.
$first = git -C $Here worktree list --porcelain | Where-Object { $_ -like "worktree *" } | Select-Object -First 1
if (-not $first) { Fail "git could not list the worktrees of $Here" }
$Root = ($first.Substring(9).Trim()) -replace "/", "\"
$Wt = Join-Path (Split-Path -Parent $Root) "yt_niches_phase4"
$Branch = "claude/phase-4"

if ($Port -in @(8000, 8100, 8111, 8112, 8113)) { Fail "port $Port belongs to your dashboard or the private beta. Pick another, e.g. 8040." }
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy -and -not $NoStart) { Fail "port $Port is already in use. Close that program or pass -Port 8041." }
$MainPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $MainPy)) { Fail "no .venv in $Root (expected $MainPy)" }
$Src = Join-Path $Root "data\yti.db"
if (-not (Test-Path $Src)) { Fail "your database was not found at $Src" }

Step "1. Worktree $Wt on $Branch"
Set-Location $Root
git fetch origin $Branch
if ($LASTEXITCODE -ne 0) { Fail "git fetch failed" }
if (-not (Test-Path $Wt)) {
    git worktree add --detach $Wt "origin/$Branch"
    if ($LASTEXITCODE -ne 0) { Fail "git worktree add failed" }
} else {
    git -C $Wt checkout --detach "origin/$Branch"
    if ($LASTEXITCODE -ne 0) { Fail "could not move the worktree to the newest $Branch (uncommitted changes there?)" }
}
$Commit = (git -C $Wt rev-parse --short HEAD).Trim()
Ok "worktree at $Commit; your own folder stays on $((git -C $Root rev-parse --abbrev-ref HEAD).Trim())"

Step "2. Python environment of the worktree"
$Py = Join-Path $Wt ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { & $MainPy -m venv (Join-Path $Wt ".venv"); if ($LASTEXITCODE -ne 0) { Fail "venv failed" } }
$ErrorActionPreference = "Continue"
& $Py -m pip install --disable-pip-version-check -q -r (Join-Path $Wt "requirements.txt") -r (Join-Path $Wt "requirements-dev.txt") -r (Join-Path $Wt "requirements-ai.txt")
$pipExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($pipExit -ne 0) { Fail "pip install failed" }
Ok "packages installed in $Wt\.venv"

Step "3. Isolated copy of your database (the original is only read)"
$Dev = Join-Path $Wt "data\phase4-dev.db"
$CopyArgs = @((Join-Path $Wt "scripts\phase4\copy_db.py"), $Src, $Dev)
if ($FreshCopy) { $CopyArgs += "--replace" }
& $Py @CopyArgs
if ($LASTEXITCODE -ne 0) { Fail "copy failed" }

Step "4. Migrate the COPY only"
$env:YTI_ENV_FILE = " "                    # blank = read no .env: no YouTube key, no Anthropic key
Remove-Item Env:YTI_YOUTUBE_API_KEY, Env:YTI_ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
if (Test-Path (Join-Path $Wt ".env")) { Fail "a .env file exists in $Wt; the dev copy must not have one. Move it out of the worktree." }
$env:YTI_DATABASE_URL = "sqlite:///" + ($Dev -replace "\\", "/")
$env:YTI_BACKUP_DIR = Join-Path $Wt "data\backups"
$env:YTI_AI_ASSISTANT_ENABLED = "false"
$env:YTI_AI_PROVIDER = "rules"
$env:YTI_OWN_ANALYTICS_ENABLED = "false"
$env:YTI_AUTO_PRUNE_BACKUPS = "false"
$env:YTI_ALLOWED_HOSTS = "127.0.0.1,localhost"
Remove-Item Env:YTI_TESTER_PASSWORD, Env:YTI_TESTER_HOSTS, Env:YTI_TESTER_CAN_SAVE, Env:YTI_TESTER_NAME -ErrorAction SilentlyContinue
Set-Location $Wt
$ErrorActionPreference = "Continue"
& $Py -m backend.app.cli init-db --apply
$migExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($migExit -ne 0) { Fail "migration of the copy failed" }
Ok "copy migrated: $Dev"

if ($NoStart) { Write-Host "Set up. Start later with: scripts\phase4\start_dev.ps1 -Port $Port"; exit 0 }
Step "5. Start the dev server on 127.0.0.1:$Port (new window)"
& (Join-Path $Wt "scripts\phase4\start_dev.ps1") -Port $Port
