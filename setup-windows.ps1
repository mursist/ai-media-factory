$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker Desktop is required. Install it and start Docker first.' }
docker info --format '{{.ServerVersion}}' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop first.' }
function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return ([BitConverter]::ToString($bytes)).Replace('-','').ToLowerInvariant()
}
if (-not (Test-Path '.env')) {
    $admin = New-Secret
    $db = New-Secret
    $secure = Read-Host 'Groq API key (hidden, Enter to skip)' -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
    if ($key -and $key -notmatch '^gsk_[A-Za-z0-9_-]+$') { throw 'Unexpected Groq key format; no configuration written.' }
    $lines = @("POSTGRES_PASSWORD=$db","ADMIN_USER=admin","ADMIN_PASSWORD=$admin","WORKER_ENABLED=$([bool]$key)".ToLowerInvariant(),"LLM_API_KEY=$key","LLM_MODEL=openai/gpt-oss-20b","LLM_BASE_URL=https://api.groq.com/openai/v1","SEED_PORTFOLIO=true")
    [IO.File]::WriteAllLines((Join-Path $PSScriptRoot '.env'),$lines,(New-Object Text.UTF8Encoding($false)))
    Remove-Variable key,secure,lines
    Write-Host 'Local credentials created in .env. Keep this file private.'
    Write-Host "Dashboard login: admin / $admin"
} else {
    Write-Host 'Existing .env preserved; no credentials overwritten.'
}
if (-not (Test-Path 'media')) { New-Item -ItemType Directory 'media' | Out-Null }
docker compose up --build -d
if ($LASTEXITCODE -ne 0) { throw 'Docker compose failed. Review its output.' }
Write-Host 'Dashboard: http://localhost:8000 (initial startup may take a moment)'
Write-Host 'The text queue starts paused. No paid generation or publication is enabled.'
Start-Process 'http://localhost:8000'
