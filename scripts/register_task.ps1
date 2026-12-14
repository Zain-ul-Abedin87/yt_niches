# Registers a daily Task Scheduler job for the current user.
# Usage (PowerShell): .\scripts\register_task.ps1 -Time "09:15"
param([string]$Time = "09:15", [string]$TaskName = "YouTubeIntelligence-Daily")
$Root = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $Root "scripts\run_daily.ps1"
$Action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Script`"" -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
# StartWhenAvailable: if the laptop was asleep/off at $Time, run as soon as it's back.
# MultipleInstances IgnoreNew: never start a second copy while one is running.
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force
Write-Host "Registered '$TaskName' daily at $Time. Logs: $Root\logs\yti-YYYY-MM-DD.log"
