<#
.SYNOPSIS
  Downloads a pinned Tesseract for Windows plus eng/dan/osd language data and
  stages it next to the PyInstaller backend build.

.DESCRIPTION
  Bundling contract (the backend's OCR code relies on it):

      <backend exe dir>\tesseract\tesseract.exe   (+ its DLLs)
      <backend exe dir>\tesseract\tessdata\{eng,dan,osd}.traineddata

  Tesseract comes from the UB-Mannheim Windows build (an NSIS installer, run
  silently into a temporary folder, never into Program Files). Language data
  comes from tesseract-ocr/tessdata_fast at a fixed tag. Downloads are cached
  in packaging\cache\ and their SHA-256 is printed; set the *_SHA256 values
  below to enforce them.

  Tesseract and the traineddata files are Apache-2.0 licensed; the licence
  files are copied into the staged folder.

.PARAMETER Dest
  The tesseract folder to create (default:
  packaging\dist\dtu02405-backend\tesseract).
#>
[CmdletBinding()]
param(
    [string]$Dest = (Join-Path $PSScriptRoot 'dist\dtu02405-backend\tesseract')
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is very slow with the progress bar

# ---- Pinned versions -------------------------------------------------------
$TesseractVersion = '5.4.0.20240606'
$TesseractUrl     = "https://github.com/UB-Mannheim/tesseract/releases/download/v$TesseractVersion/tesseract-ocr-w64-setup-$TesseractVersion.exe"
$TesseractSha256  = ''   # fill in to enforce; the build prints the actual hash
$TessdataRepo     = 'tessdata_fast'
$TessdataTag      = '4.1.0'
$Languages        = @('eng', 'dan', 'osd')
$TessdataSha256   = @{ eng = ''; dan = ''; osd = '' }
# ----------------------------------------------------------------------------

$Cache = Join-Path $PSScriptRoot 'cache'
New-Item -ItemType Directory -Force -Path $Cache | Out-Null

function Get-Pinned([string]$Url, [string]$OutFile, [string]$Sha256) {
    if (-not (Test-Path $OutFile)) {
        Write-Host "download $Url"
        Invoke-WebRequest -Uri $Url -OutFile "$OutFile.part" -UseBasicParsing
        Move-Item -Force "$OutFile.part" $OutFile
    }
    $actual = (Get-FileHash -Algorithm SHA256 $OutFile).Hash.ToLowerInvariant()
    Write-Host "sha256 $actual  $(Split-Path -Leaf $OutFile)"
    if ($Sha256 -and $actual -ne $Sha256.ToLowerInvariant()) {
        Remove-Item -Force $OutFile
        throw "SHA-256 mismatch for $OutFile (expected $Sha256)"
    }
}

# 1. Tesseract binaries --------------------------------------------------------
$setup = Join-Path $Cache "tesseract-ocr-w64-setup-$TesseractVersion.exe"
Get-Pinned $TesseractUrl $setup $TesseractSha256

$installDir = Join-Path $Cache "tesseract-$TesseractVersion"
if (-not (Test-Path (Join-Path $installDir 'tesseract.exe'))) {
    # NSIS silent install; /D= must be the last argument and must not be quoted.
    Write-Host "silent install to $installDir"
    $p = Start-Process -FilePath $setup -ArgumentList '/S', "/D=$installDir" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Tesseract installer exited with $($p.ExitCode)" }
    if (-not (Test-Path (Join-Path $installDir 'tesseract.exe'))) {
        throw "tesseract.exe not found in $installDir after install"
    }
}

if (Test-Path $Dest) { Remove-Item -Recurse -Force $Dest }
New-Item -ItemType Directory -Force -Path (Join-Path $Dest 'tessdata') | Out-Null

# Only the OCR engine and its runtime DLLs; the training tools are not needed.
Copy-Item (Join-Path $installDir 'tesseract.exe') $Dest
Get-ChildItem -Path $installDir -Filter '*.dll' | Copy-Item -Destination $Dest
foreach ($doc in @('LICENSE', 'LICENSE.txt', 'COPYING', 'AUTHORS')) {
    $src = Join-Path $installDir $doc
    if (Test-Path $src) { Copy-Item $src (Join-Path $Dest "TESSERACT-$doc") }
}
# Tesseract's own configs (e.g. tessdata\configs\hocr, txt) are tiny; keep them.
foreach ($sub in @('configs', 'tessconfigs')) {
    $src = Join-Path $installDir "tessdata\$sub"
    if (Test-Path $src) { Copy-Item -Recurse $src (Join-Path $Dest "tessdata\$sub") }
}

# 2. Language data -------------------------------------------------------------
foreach ($lang in $Languages) {
    $file = Join-Path $Cache "$TessdataRepo-$TessdataTag-$lang.traineddata"
    $url = "https://github.com/tesseract-ocr/$TessdataRepo/raw/$TessdataTag/$lang.traineddata"
    Get-Pinned $url $file $TessdataSha256[$lang]
    Copy-Item $file (Join-Path $Dest "tessdata\$lang.traineddata")
}
$tdLicense = Join-Path $Cache "$TessdataRepo-$TessdataTag-LICENSE"
Get-Pinned "https://github.com/tesseract-ocr/$TessdataRepo/raw/$TessdataTag/LICENSE" $tdLicense ''
Copy-Item $tdLicense (Join-Path $Dest 'tessdata\LICENSE')

@"
Tesseract OCR $TesseractVersion (UB-Mannheim Windows build)
  $TesseractUrl
Language data: tesseract-ocr/$TessdataRepo @ $TessdataTag ($($Languages -join ', '))
Both are licensed under the Apache License 2.0.
"@ | Set-Content -Encoding UTF8 (Join-Path $Dest 'VERSIONS.txt')

# 3. Smoke test ------------------------------------------------------------------
$exe = Join-Path $Dest 'tesseract.exe'
& $exe --version
if ($LASTEXITCODE -ne 0) { throw 'tesseract --version failed' }
$langs = & $exe --tessdata-dir (Join-Path $Dest 'tessdata') --list-langs
$langs
foreach ($lang in $Languages) {
    if ($langs -notcontains $lang) { throw "language $lang missing from staged tessdata" }
}
Write-Host "Tesseract staged in $Dest"
