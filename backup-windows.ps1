$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (!(Test-Path 'backups')) { New-Item -ItemType Directory 'backups' | Out-Null }
$stamp=Get-Date -Format 'yyyyMMdd-HHmmss'
$target=Join-Path $PSScriptRoot "backups/media-$stamp.sql"
if (Test-Path $target) { throw 'Backup target already exists.' }
docker compose exec -T db pg_dump -U media -d media -f /tmp/media-backup-$stamp.sql
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed' }
docker compose cp "db:/tmp/media-backup-$stamp.sql" $target
if ($LASTEXITCODE -ne 0) { throw 'Backup copy failed' }
docker compose exec -T db rm "/tmp/media-backup-$stamp.sql"
Write-Host "Database backup saved privately: $target"

if (!(Test-Path $target) -or (Get-Item $target).Length -lt 100) { throw 'Backup verification failed' }
# Keep old backups; no automatic deletion of user data. Warn if disk space is low.
if ((Get-Item $PSScriptRoot).PSDrive.Free -lt 20GB) { Write-Warning 'Low disk space; move verified old backups to protected storage.' }
