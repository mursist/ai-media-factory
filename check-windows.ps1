$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot
foreach ($name in @('git','docker','python','node','npm','higgsfield')) {
    $exists = $null -ne (Get-Command $name -ErrorAction SilentlyContinue)
    Write-Host "$name : $(if ($exists) {'FOUND'} else {'MISSING'})"
}
if (-not (Test-Path '.env')) { Write-Host 'Configuration missing: run setup-windows.ps1'; exit 1 }
Write-Host 'Configuration file exists (values not displayed).'
docker compose ps
try {
    $h = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 5
    Write-Host "App: $($h.status)"
} catch { Write-Host 'App not ready; check Docker services.' }
Write-Host 'External account authorization and paid-provider tests must be verified separately.'
