# Run in a normal PowerShell session as the Windows account that will run the factory.
param([switch]$AutoStart)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$os = Get-CimInstance Win32_OperatingSystem
$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB,1)
$drive = (Get-Item $PSScriptRoot).PSDrive
Write-Host "Windows build: $($os.BuildNumber) | RAM: $ram GB | Free on project drive: $([math]::Round($drive.Free / 1GB,1)) GB"
if ($drive.Free -lt 40GB) { throw 'At least 40 GB of free project disk space is recommended. Free space before setup.' }
if ($ram -lt 16) { Write-Warning 'Less than 16 GB RAM; review resource limits.' }
foreach ($name in @('git','docker','py','node','npm.cmd')) {
    if (-not (Get-Command $name -ErrorAction SilentlyContinue)) { throw "Missing prerequisite: $name. Install prerequisites, close PowerShell, open it again." }
}
# Docker must have been started once by the owner to finish initial setup.
docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Open Docker Desktop, complete initial setup and wait for the engine, then rerun.' }

py -3.12 --version
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 required for host integrations.' }
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create Python virtual environment.' }
}
& '.\.venv\Scripts\python.exe' -m pip install -r tools/requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Python integration dependency installation failed.' }

if (-not (Get-Command higgsfield -ErrorAction SilentlyContinue)) {
    npm.cmd install -g @higgsfield/cli
    if ($LASTEXITCODE -ne 0) { throw 'Higgsfield CLI installation failed.' }
}
& "$PSScriptRoot\setup-windows.ps1"
& "$PSScriptRoot\start-host-bridge.ps1"
# The current project owns this named shortcut only. No unrelated desktop files changed.
$desktop = [Environment]::GetFolderPath('Desktop')
$shortcut = Join-Path $desktop 'AI Media Factory.url'
if (-not (Test-Path $shortcut)) {
    [IO.File]::WriteAllText($shortcut,"[InternetShortcut]`r`nURL=http://127.0.0.1:8000/`r`n")
}
if ($AutoStart) { & "$PSScriptRoot\enable-windows-autostart.ps1" }
& "$PSScriptRoot\check-windows.ps1"
Write-Host 'Local installation finished. For first-time Higgsfield authorization run higgsfield auth login.'
Write-Host 'The text queue starts paused on a fresh database. Paid generation and external posting remain separate.'
