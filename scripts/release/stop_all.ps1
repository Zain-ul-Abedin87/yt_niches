# EMERGENCY STOP: close internet access first (ngrok), then the router and the tester copies.
# Stops only the processes these release scripts started (pids in data\release\pids.json). Port 8000 is untouched.
#   powershell -ExecutionPolicy Bypass -File scripts\release\stop_all.ps1            # everything
#   powershell -ExecutionPolicy Bypass -File scripts\release\stop_all.ps1 -NgrokOnly # just cut external access
param([switch]$NgrokOnly)
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$pidFile = Join-Path $root "data\release\pids.json"
if (-not (Test-Path $pidFile)) { Write-Output "Nothing recorded as running."; exit 0 }
$pids = @{}
(Get-Content $pidFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $pids[$_.Name] = $_.Value }
$order = @("ngrok") + ($(if ($NgrokOnly) { @() } else { @("router") + ($pids.Keys | Where-Object { $_ -notin "ngrok","router" }) }))
foreach ($k in $order) {
    $id = $pids[$k]
    if ($id -and (Get-Process -Id $id -ErrorAction SilentlyContinue)) {
        Stop-Process -Id $id -Force -Confirm:$false; Write-Output "stopped $k (pid $id)"
    } else { Write-Output "$k not running" }
    $pids.Remove($k)
}
$pids | ConvertTo-Json | Set-Content -Encoding utf8 $pidFile
