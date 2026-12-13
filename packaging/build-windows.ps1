<#
.SYNOPSIS
  Builds the Windows installer (NSIS .exe) with the backend bundled.

.DESCRIPTION
  1. Creates packaging\cache\venv (Python 3.12 via the py launcher, or
     -Python) and installs the backend, PyInstaller and httpx.
  2. Builds the one-folder backend: packaging\dist\dtu02405-backend\.
  3. Stages Tesseract + eng/dan/osd tessdata into ...\dtu02405-backend\tesseract\
     (fetch-tesseract.ps1).
  4. Smoke-tests the frozen backend (`check` on a temporary data dir, `serve`
     + GET /health).
  5. npm ci and `npm run tauri build -- --config src-tauri/tauri.bundle.conf.json`.

  The installer ends up in app\src-tauri\target\release\bundle\nsis\.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
.EXAMPLE
  .\packaging\build-windows.ps1 -SkipTesseract -SkipInstaller   # backend only
#>
[CmdletBinding()]
param(
    [string]$Python = '',
    [switch]$SkipTesseract,
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'
$Packaging = $PSScriptRoot
$Root = Split-Path -Parent $Packaging
$Cache = Join-Path $Packaging 'cache'
$Dist = Join-Path $Packaging 'dist'
$BackendDir = Join-Path $Dist 'dtu02405-backend'
$BackendExe = Join-Path $BackendDir 'dtu02405-backend.exe'

function Invoke-Checked([scriptblock]$Block, [string]$What) {
    & $Block
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}

# 1. Build environment ---------------------------------------------------------
$venv = Join-Path $Cache 'venv'
$venvPy = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    New-Item -ItemType Directory -Force -Path $Cache | Out-Null
    if ($Python) { Invoke-Checked { & $Python -m venv $venv } 'venv' }
    else { Invoke-Checked { py -3.12 -m venv $venv } 'venv (py -3.12)' }
}
Invoke-Checked { & $venvPy -m pip install --upgrade pip } 'pip upgrade'
Invoke-Checked { & $venvPy -m pip install (Join-Path $Root 'backend') pyinstaller httpx } 'pip install'

# 2. Frozen backend ------------------------------------------------------------
Invoke-Checked {
    & $venvPy -m PyInstaller --noconfirm --clean `
        --distpath $Dist --workpath (Join-Path $Packaging 'build') `
        (Join-Path $Packaging 'dtu02405-backend.spec')
} 'PyInstaller'

# 3. Tesseract -----------------------------------------------------------------
if (-not $SkipTesseract) {
    & (Join-Path $Packaging 'fetch-tesseract.ps1') -Dest (Join-Path $BackendDir 'tesseract')
}

# 4. Smoke test ----------------------------------------------------------------
& (Join-Path $Packaging 'smoke-test.ps1') -BackendExe $BackendExe

# 5. Installer -----------------------------------------------------------------
if (-not $SkipInstaller) {
    Push-Location (Join-Path $Root 'app')
    try {
        Invoke-Checked { npm ci } 'npm ci'
        Invoke-Checked { npm run tauri build -- --config src-tauri/tauri.bundle.conf.json } 'tauri build'
    } finally {
        Pop-Location
    }
    $out = Join-Path $Root 'app\src-tauri\target\release\bundle\nsis'
    Get-ChildItem $out -Filter '*.exe' | ForEach-Object { Write-Host "installer: $($_.FullName)" }
}
