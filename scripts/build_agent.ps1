$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    $Py = "python"
}

Write-Host "Running PyInstaller for Ankit Roy Print Agent..."
& $Py -m PyInstaller --noconfirm --clean "AnkitRoyPrintAgent.spec"

$DistExe = Join-Path $Root "dist\Ankit Roy Print Agent.exe"
if (-not (Test-Path $DistExe)) {
    throw "Build failed: $DistExe not found"
}

$StageDir = Join-Path $Root "dist\Ankit_Roy_Print_Agent"
if (Test-Path $StageDir) { Remove-Item -Recurse -Force $StageDir }
New-Item -ItemType Directory -Path $StageDir | Out-Null

Copy-Item $DistExe (Join-Path $StageDir "Ankit Roy Print Agent.exe")
Copy-Item (Join-Path $Root "THIRD_PARTY_NOTICES.md") (Join-Path $StageDir "THIRD_PARTY_NOTICES.md")
Copy-Item (Join-Path $Root "agent\assets\SUMATRAPDF_LICENSE.txt") (Join-Path $StageDir "SUMATRAPDF_LICENSE.txt")

$ZipPath = Join-Path $Root "dist\Ankit_Roy_Print_Agent.zip"
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
Compress-Archive -Path "$StageDir\*" -DestinationPath $ZipPath

$ExeHash = (Get-FileHash $DistExe -Algorithm SHA256).Hash.ToLower()
$ZipHash = (Get-FileHash $ZipPath -Algorithm SHA256).Hash.ToLower()
Write-Host "Built EXE: $DistExe (SHA256: $ExeHash)"
Write-Host "Built ZIP: $ZipPath (SHA256: $ZipHash)"
