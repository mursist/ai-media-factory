$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.env')) { throw 'Run setup-windows.ps1 first.' }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker Desktop is required.' }
$ready = $false
for ($i=0; $i -lt 60; $i++) {
    docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $ready = $true; break }
    Start-Sleep -Seconds 5
}
if (-not $ready) { throw 'Docker is not ready. Start Docker Desktop.' }
docker compose up -d
if ($LASTEXITCODE -ne 0) { throw 'Compose startup failed.' }
docker compose ps
Write-Host 'Dashboard: http://localhost:8000'
Write-Host 'Existing database and pause settings preserved. No publishing or credit spending enabled.'

if (Test-Path '.venv\Scripts\python.exe') { & "$PSScriptRoot\start-host-bridge.ps1" }
