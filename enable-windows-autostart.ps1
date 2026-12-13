$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.env')) { throw 'Run setup-windows.ps1 first.' }
$script=Join-Path $PSScriptRoot 'start-windows.ps1'
$action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File "'+$script+'"') -WorkingDirectory $PSScriptRoot
$user=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$trigger=New-ScheduledTaskTrigger -AtLogOn -User $user
$settings=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'AI Media Factory - User startup' -Action $action -Trigger $trigger -Settings $settings -User $user -RunLevel Limited -Force | Out-Null
Write-Host 'User-session startup registered. Enable Docker Desktop start at sign-in separately.'
Write-Host 'No automatic Windows login is configured. Remove the task in Task Scheduler if desired.'

$backup = Join-Path $PSScriptRoot 'backup-windows.ps1'
$backupAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File "'+$backup+'"') -WorkingDirectory $PSScriptRoot
$backupTrigger = New-ScheduledTaskTrigger -Daily -At '03:00'
$backupSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName 'AI Media Factory - Daily DB backup' -Action $backupAction -Trigger $backupTrigger -Settings $backupSettings -User $user -RunLevel Limited -Force | Out-Null
Write-Host 'Daily database backup task scheduled for 03:00. Requires the Windows user session and Docker.'
