# Health check: is each piece running and answering? Sends no password (expects 401 = protected and alive).
#   powershell -ExecutionPolicy Bypass -File scripts\release\health.ps1
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$pidFile = Join-Path $root "data\release\pids.json"
$pids = @{}
if (Test-Path $pidFile) { (Get-Content $pidFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $pids[$_.Name] = $_.Value } }
function Code($url) { $h = @{}; if ($url -like "https://*") { $h["ngrok-skip-browser-warning"] = "1" }; try { (Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 10 -Headers $h).StatusCode } catch { if ($_.Exception.Response) { [int]$_.Exception.Response.StatusCode } else { "down" } } }
foreach ($k in $pids.Keys | Sort-Object) {
    $alive = [bool](Get-Process -Id $pids[$k] -ErrorAction SilentlyContinue)
    Write-Output ("{0,-8} pid {1,-6} {2}" -f $k, $pids[$k], $(if ($alive) { "running" } else { "NOT RUNNING" }))
}
Get-ChildItem (Join-Path $root "data\testers\tester*.json") | ForEach-Object {
    $c = Get-Content $_.FullName -Raw | ConvertFrom-Json
    Write-Output ("{0,-8} 127.0.0.1:{1}  {2} (up; loopback only)" -f $c.name, $c.port, (Code "http://127.0.0.1:$($c.port)/"))
}
Write-Output ("router   127.0.0.1:8100  {0} (401 = up)" -f (Code "http://127.0.0.1:8100/"))
Write-Output ("owner    127.0.0.1:8000  {0} (local only, never tunnelled)" -f (Code "http://127.0.0.1:8000/"))
try {
    $eps = (Invoke-RestMethod http://127.0.0.1:4040/api/endpoints -TimeoutSec 5).endpoints
    foreach ($e in $eps) { Write-Output ("ngrok    {0} -> {1}  public: {2} (401 = protected)" -f $e.url, $e.upstream.url, (Code $e.url)) }
} catch { Write-Output "ngrok    not running (no external access)" }
