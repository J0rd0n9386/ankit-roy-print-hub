param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^https://[a-z0-9.-]+$')]
    [string]$PublicUrl
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtimeRoot = Join-Path $env:LOCALAPPDATA 'AnkitRoyPrintHubPreview'
$secretsPath = Join-Path $runtimeRoot 'secrets.dpapi'
$pythonExe = Join-Path $repoRoot '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Python environment is missing' }
New-Item -ItemType Directory -Path $runtimeRoot -Force | Out-Null

if (-not (Test-Path -LiteralPath $secretsPath)) {
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $secretBytes = New-Object byte[] 48
    $passwordBytes = New-Object byte[] 36
    $rng.GetBytes($secretBytes)
    $rng.GetBytes($passwordBytes)
    $rng.Dispose()
    $raw = [ordered]@{
        secret_key = [Convert]::ToBase64String($secretBytes)
        admin_mobile = ([string](Get-Random -Minimum 1000000000 -Maximum 1999999999))
        admin_password = [Convert]::ToBase64String($passwordBytes)
    } | ConvertTo-Json -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($raw)
    $encrypted = [Security.Cryptography.ProtectedData]::Protect(
        $bytes, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser
    )
    [IO.File]::WriteAllBytes($secretsPath, $encrypted)
}

$encrypted = [IO.File]::ReadAllBytes($secretsPath)
$plain = [Security.Cryptography.ProtectedData]::Unprotect(
    $encrypted, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser
)
$secrets = [Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json

$env:APP_ENV = 'production'
$env:APP_NAME = 'Ankit Roy Print Hub'
$env:BASE_URL = $PublicUrl.TrimEnd('/')
$env:PORT = '8123'
$env:DATABASE_PATH = Join-Path $runtimeRoot 'ankit_roy_print.db'
$env:UPLOAD_DIR = Join-Path $runtimeRoot 'uploads'
$env:SECRET_KEY = $secrets.secret_key
$env:ADMIN_MOBILE = $secrets.admin_mobile
$env:ADMIN_PASSWORD = $secrets.admin_password
$env:ADMIN_NAME = 'Ankit Roy'

$existing = Get-NetTCPConnection -LocalPort 8123 -State Listen -ErrorAction SilentlyContinue
if ($existing) { throw 'Port 8123 is already in use; inspect the running process before starting another server' }

$process = Start-Process -FilePath $pythonExe -ArgumentList 'run_server.py' `
    -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $runtimeRoot 'server.stdout.log') `
    -RedirectStandardError (Join-Path $runtimeRoot 'server.stderr.log')
Write-Output "Server PID: $($process.Id)"
Write-Output "Runtime: $runtimeRoot"
