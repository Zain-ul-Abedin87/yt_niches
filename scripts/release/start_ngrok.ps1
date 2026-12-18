# Open the ONE protected tester endpoint (https, ngrok basic-auth) -> tester router 127.0.0.1:8100.
# Uses your ngrok.yml (authtoken) plus data\release\ngrok_testers.yml (tester names/passwords, git-ignored).
#   powershell -ExecutionPolicy Bypass -File scripts\release\start_ngrok.ps1
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$cfg = Join-Path $root "data\release\ngrok_testers.yml"
if (-not (Test-Path $cfg)) { throw "Missing $cfg - run scripts\release\make_ngrok_config.py first." }
if (Select-String -Path $cfg -Pattern "127\.0\.0\.1:8000|localhost:8000|url: 8000" -Quiet) { throw "Refusing: config points at the owner's port 8000." }
$ngrok = (Get-Command ngrok -ErrorAction SilentlyContinue).Source
if (-not $ngrok) { $ngrok = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages\Ngrok.Ngrok_Microsoft.Winget.Source_8wekyb3d8bbwe\ngrok.exe" }
$main = Join-Path $env:LOCALAPPDATA "ngrok\ngrok.yml"
$pidFile = Join-Path $root "data\release\pids.json"
$pids = @{}
if (Test-Path $pidFile) { (Get-Content $pidFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $pids[$_.Name] = $_.Value } }
if ($pids["ngrok"] -and (Get-Process -Id $pids["ngrok"] -ErrorAction SilentlyContinue)) { Write-Output "ngrok already running (pid $($pids['ngrok']))"; exit 0 }
$log = Join-Path $root "logs\release\ngrok.log"
$p = Start-Process -FilePath $ngrok -ArgumentList "start","testers","--config",$main,"--config",$cfg,"--log",$log,"--log-level","info" -WindowStyle Hidden -PassThru
$pids["ngrok"] = $p.Id; $pids | ConvertTo-Json | Set-Content -Encoding utf8 $pidFile
Start-Sleep -Seconds 6
try { $u = (Invoke-RestMethod http://127.0.0.1:4040/api/endpoints).endpoints | ForEach-Object { $_.url } } catch { $u = "(agent API not answering yet; see logs\release\ngrok.log)" }
Write-Output "ngrok started (pid $($p.Id)): $u"
$https = @($u) | Where-Object { "$_" -like "https://*" } | Select-Object -First 1
if ($https) {
    $py = Join-Path $root ".venv\Scripts\python.exe"
    $r = & $py (Join-Path $root "scripts\release\sync_hosts.py") $https
    if ($r -eq "CHANGED") {
        Write-Output "The ngrok address changed: restarting the tester copies so they accept it."
        $pids = @{}; (Get-Content $pidFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $pids[$_.Name] = $_.Value }
        foreach ($k in @($pids.Keys)) { if ($k -like "tester*") { Stop-Process -Id $pids[$k] -Force -Confirm:$false -ErrorAction SilentlyContinue; $pids.Remove($k) } }
        $pids | ConvertTo-Json | Set-Content -Encoding utf8 $pidFile
        Start-Sleep -Seconds 2
        & (Join-Path $PSScriptRoot "start_testers.ps1")
    }
    Write-Output "Tester address: $https  (send this to testers if it changed)"
}
