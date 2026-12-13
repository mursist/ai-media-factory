$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Run install-desktop.ps1 first.' }
if (-not (Test-Path '.env')) { throw 'Missing .env' }
if (-not (Test-Path 'logs')) { New-Item -ItemType Directory 'logs' | Out-Null }
# Python takes a process lock; multiple calls cannot run two paid bridges.
Start-Process -FilePath $py -ArgumentList ('"'+(Join-Path $PSScriptRoot 'tools\host_bridge.py')+'"') -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
Write-Host 'Host bridge started (generation and YouTube submission disabled unless explicitly enabled in .env).'
