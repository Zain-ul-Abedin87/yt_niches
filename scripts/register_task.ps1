# Registers the daily Task Scheduler job for the current user.
# Usage (PowerShell): .\scripts\register_task.ps1 -Time "09:15" -RetryTimes "13:30","19:00"
# Every trigger runs run_daily.ps1 -IfNeeded: the first one does the day's run; a later one
# runs only if today's run hasn't succeeded yet (PC off, network down, quota used up), and
# exits at once otherwise. At most 3 runs a day. YouTube's quota day starts at midnight
# Pacific time, which is 13:00 (12:00 in US summer time) in Pakistan, so the 13:30 try gets
# fresh quota. Pass -RetryTimes @() for a single daily run.
param([string]$Time = "09:15", [string[]]$RetryTimes = @("13:30", "19:00"),
      [string]$TaskName = "YouTubeIntelligence-Daily")
$Root = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $Root "scripts\run_daily.ps1"
$Action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Script`" -IfNeeded" -WorkingDirectory $Root
$Triggers = @(New-ScheduledTaskTrigger -Daily -At $Time)
foreach ($t in $RetryTimes) { $Triggers += New-ScheduledTaskTrigger -Daily -At $t }
# StartWhenAvailable: if the laptop was asleep/off at a trigger time, run as soon as it's back.
# MultipleInstances IgnoreNew: never start a second copy while one is running (the app also
# refuses a second run itself, so a manual `cli daily` can't overlap the scheduled one).
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Triggers -Settings $Settings -Force
Write-Host "Registered '$TaskName' at $Time (later tries if needed: $($RetryTimes -join ', ')). Logs: $Root\logs\yti-YYYY-MM-DD.log"
