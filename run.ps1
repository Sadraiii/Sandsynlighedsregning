<#
One-click start for the DTU 02405 study app on Windows.

  run.bat                      set up what is missing, start the backend and open the app in the browser
  run.bat -Desktop             start the Tauri desktop window instead (needs Rust; first build is slow)
  run.bat -Sources D:\pdfs     import from another folder on the first run
  run.bat -Reimport            import the sources folder again (new files only; duplicates are skipped)

First run (needs internet): creates backend\.venv, installs Python and npm packages, imports the course
files, downloads the semantic search model and builds the search index. Later runs only start the app
and work fully offline.
#>
[CmdletBinding()]
param(
    [string]$Sources = (Join-Path $env:USERPROFILE "Documents\DTU-02405\sources"),
    [switch]$Desktop,
    [switch]$Reimport
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Backend = Join-Path $Root "backend"
$AppDir = Join-Path $Root "app"
$Venv = Join-Path $Backend ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$Port = 8765
$UiUrl = "http://127.0.0.1:5173"

function Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Warn($msg) { Write-Host "    $msg" -ForegroundColor Yellow }
function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }

function Hash-Of($path) { (Get-FileHash -Algorithm SHA256 $path).Hash }

function Wait-Url($url, $seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 $url | Out-Null; return $true } catch { Start-Sleep -Milliseconds 500 }
    }
    return $false
}

function Dtu { & $Py -m dtu02405 @args }

# --- 1. Python environment -------------------------------------------------------------
if (-not (Test-Path $Py)) {
    Step "Creating the Python environment (backend\.venv)"
    $base = Get-Command py -ErrorAction SilentlyContinue
    if ($base) { & py -3 -m venv $Venv } else {
        if (-not (Get-Command python -ErrorAction SilentlyContinue)) { Fail "Python 3.11+ is not installed. Get it from https://www.python.org/downloads/ (tick 'Add to PATH')." }
        & python -m venv $Venv
    }
    if (-not (Test-Path $Py)) { Fail "could not create backend\.venv" }
}
$pyHashFile = Join-Path $Venv ".deps-hash"
$pyHash = Hash-Of (Join-Path $Backend "pyproject.toml")
if (-not (Test-Path $pyHashFile) -or (Get-Content $pyHashFile) -ne $pyHash) {
    Step "Installing Python packages"
    & $Py -m pip install --disable-pip-version-check -q --upgrade pip
    & $Py -m pip install --disable-pip-version-check -q -e "$Backend[dev]"
    if ($LASTEXITCODE -ne 0) { Fail "pip install failed (are you online?)" }
    Set-Content $pyHashFile $pyHash
}

# --- 2. Front-end packages -------------------------------------------------------------
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Fail "Node.js is not installed. Get the LTS version from https://nodejs.org/" }
$nodeHashFile = Join-Path $AppDir "node_modules\.deps-hash"
$nodeHash = Hash-Of (Join-Path $AppDir "package-lock.json")
if (-not (Test-Path $nodeHashFile) -or (Get-Content $nodeHashFile) -ne $nodeHash) {
    Step "Installing npm packages"
    Push-Location $AppDir
    & npm ci --no-audit --no-fund
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Fail "npm ci failed (are you online?)" }
    Set-Content $nodeHashFile $nodeHash
}

# --- 3. Library: import, search model, index -------------------------------------------
$dataDir = if ($env:DTU02405_DATA) { $env:DTU02405_DATA } else { Join-Path $env:APPDATA "dtu02405" }
$db = Join-Path $dataDir "library.sqlite3"
if ($Reimport -or -not (Test-Path $db)) {
    if (Test-Path $Sources) {
        Step "Importing course files from $Sources (classifies and indexes too)"
        Dtu import $Sources
        if ($LASTEXITCODE -ne 0) { Warn "import reported problems; see the Import page in the app" }
    } else {
        Warn "No course files at $Sources. Import them later from the Import page, or run: run.bat -Sources <folder>"
    }
}

Dtu model status *> $null
if ($LASTEXITCODE -ne 0) {
    Step "Downloading the semantic search model (once, ~470 MB)"
    Dtu model fetch
    if ($LASTEXITCODE -ne 0) { Warn "model download failed; search still works with the built-in fallback. Run again when online." }
}
if (Test-Path $db) {
    Step "Updating the search index"
    Dtu index | Select-Object -Last 1
}

# --- 4. Start ----------------------------------------------------------------------------
if ($Desktop) {
    Step "Starting the desktop app (it starts the backend itself)"
    $env:DTU02405_PYTHON = $Py
    Push-Location $AppDir
    & npm run tauri dev
    Pop-Location
    exit $LASTEXITCODE
}

if (Wait-Url "http://127.0.0.1:$Port/health" 1) {
    Step "Backend already running on port $Port"
} else {
    Step "Starting the backend on port $Port (separate window; close it to stop)"
    Start-Process -FilePath $Py -ArgumentList "-m", "dtu02405", "serve", "--port", "$Port" -WorkingDirectory $Backend -WindowStyle Minimized
    if (-not (Wait-Url "http://127.0.0.1:$Port/health" 60)) { Fail "backend did not start; run '$Py -m dtu02405 serve' to see the error" }
}

if (-not (Wait-Url $UiUrl 1)) {
    Step "Starting the user interface (separate window; close it to stop)"
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort" -WorkingDirectory $AppDir -WindowStyle Minimized
    if (-not (Wait-Url $UiUrl 60)) { Fail "the UI did not start; run 'npm run dev' in the app folder to see the error" }
}

Step "Opening $UiUrl"
Start-Process $UiUrl
Write-Host ""
Write-Host "Ready. Readiness check before the exam: $UiUrl/#/readiness" -ForegroundColor Green
Start-Sleep -Seconds 3
