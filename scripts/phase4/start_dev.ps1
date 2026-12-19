# Start the Phase 4 dev server from the worktree (..\yt_niches_phase4) on 127.0.0.1 only, with the dev database copy,
# no .env, no API keys and AI off. Never put this port through ngrok. Close its window to stop it.
param([int]$Port = 8040)
$ErrorActionPreference = "Stop"
if ($Port -in @(8000, 8100, 8111, 8112, 8113)) { Write-Host "FAIL: port $Port is your dashboard or the private beta." -ForegroundColor Red; exit 1 }
$Wt = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Py = Join-Path $Wt ".venv\Scripts\python.exe"
$Dev = Join-Path $Wt "data\phase4-dev.db"
if (Test-Path (Join-Path $Wt ".env")) { Write-Host "FAIL: a .env file exists in $Wt; move it out first." -ForegroundColor Red; exit 1 }
if (-not (Test-Path $Dev)) { Write-Host "FAIL: no dev copy at $Dev. Run setup_dev.ps1 first." -ForegroundColor Red; exit 1 }
$Url = "sqlite:///" + ($Dev -replace "\\", "/")
$Cmd = @"
`$env:YTI_ENV_FILE=' '; Remove-Item Env:YTI_YOUTUBE_API_KEY, Env:YTI_ANTHROPIC_API_KEY -ErrorAction SilentlyContinue; `$env:YTI_DATABASE_URL='$Url'; `$env:YTI_BACKUP_DIR='$Wt\data\backups';
`$env:YTI_AI_ASSISTANT_ENABLED='false'; `$env:YTI_AI_PROVIDER='rules'; `$env:YTI_OWN_ANALYTICS_ENABLED='false';
`$env:YTI_AUTO_PRUNE_BACKUPS='false'; `$env:YTI_ALLOWED_HOSTS='127.0.0.1,localhost';
Set-Location '$Wt'; `$Host.UI.RawUI.WindowTitle='yt_niches Phase 4 DEV :$Port';
& '$Py' -m backend.app.cli serve --host 127.0.0.1 --port $Port
"@
Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $Cmd
Start-Sleep -Seconds 4
try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/today" -TimeoutSec 15
    Write-Host "OK: dev server answers ($($r.StatusCode)). Open http://127.0.0.1:$Port/today" -ForegroundColor Green
} catch {
    Write-Host "The server is still starting or failed; look at its window. Then open http://127.0.0.1:$Port/today"
}
Write-Host "Your dashboard on port 8000 and the private beta were not touched."
