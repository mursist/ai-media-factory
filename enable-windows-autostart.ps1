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
