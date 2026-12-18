# Start the tester copies and the tester router in the background (all on 127.0.0.1 only).
# Does NOT open any internet access: run start_ngrok.ps1 for that. Never touches the owner's port 8000.
#   powershell -ExecutionPolicy Bypass -File scripts\release\start_testers.ps1
param([string]$Testers = "tester1,tester2,tester3")
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
$logs = Join-Path $root "logs\release"; New-Item -ItemType Directory -Force $logs | Out-Null
$pidFile = Join-Path $root "data\release\pids.json"
$pids = @{}
if (Test-Path $pidFile) { (Get-Content $pidFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $pids[$_.Name] = $_.Value } }
function Test-Alive($id) { $id -and (Get-Process -Id $id -ErrorAction SilentlyContinue) }
foreach ($t in $Testers.Split(",")) {
    $t = $t.Trim(); if (-not $t) { continue }
    if (Test-Alive $pids[$t]) { Write-Output "$t already running (pid $($pids[$t]))"; continue }
    $p = Start-Process -FilePath $py -ArgumentList "-m","backend.app.cli","tester-serve",$t -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logs "$t.out.log") -RedirectStandardError (Join-Path $logs "$t.err.log")
    $pids[$t] = $p.Id; Write-Output "$t started (pid $($p.Id))"
}
if (-not (Test-Alive $pids["router"])) {
    $p = Start-Process -FilePath $py -ArgumentList "scripts\tester_router.py","--testers",$Testers -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logs "router.out.log") -RedirectStandardError (Join-Path $logs "router.err.log")
    $pids["router"] = $p.Id; Write-Output "router started (pid $($p.Id)) on 127.0.0.1:8100"
} else { Write-Output "router already running (pid $($pids['router']))" }
$pids | ConvertTo-Json | Set-Content -Encoding utf8 $pidFile
