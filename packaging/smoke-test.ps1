<#
.SYNOPSIS
  Smoke test for the frozen backend: `check` on an empty data dir, then
  `serve` on a spare port and GET /health within a time limit.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string]$BackendExe,
    [int]$Port = 8799,
    [int]$TimeoutSeconds = 20
)

$ErrorActionPreference = 'Stop'
if (-not (Test-Path $BackendExe)) { throw "backend not found: $BackendExe" }

$data = Join-Path ([IO.Path]::GetTempPath()) ("dtu02405-smoke-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $data | Out-Null
try {
    # Note: --data-dir is a global option and goes before the subcommand.
    & $BackendExe --data-dir $data check
    if ($LASTEXITCODE -ne 0) { throw "backend check failed (exit $LASTEXITCODE)" }

    $sw = [Diagnostics.Stopwatch]::StartNew()
    $proc = Start-Process -FilePath $BackendExe -PassThru -NoNewWindow `
        -ArgumentList '--data-dir', $data, 'serve', '--port', "$Port"
    try {
        $ok = $false
        while ($sw.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
            try {
                $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
                if ($r.status -eq 'ok') { $ok = $true; break }
            } catch { Start-Sleep -Milliseconds 200 }
            if ($proc.HasExited) { throw "backend serve exited early with $($proc.ExitCode)" }
        }
        if (-not $ok) { throw "backend did not answer /health within $TimeoutSeconds s" }
        Write-Host ("backend answered /health after {0:N1} s" -f $sw.Elapsed.TotalSeconds)
    } finally {
        if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
    }

    $tess = Join-Path (Split-Path -Parent $BackendExe) 'tesseract\tesseract.exe'
    if (Test-Path $tess) {
        & $tess --version | Select-Object -First 1
        if ($LASTEXITCODE -ne 0) { throw 'bundled tesseract does not run' }
    } else {
        Write-Warning "no bundled Tesseract at $tess (OCR will be unavailable)"
    }
} finally {
    Remove-Item -Recurse -Force $data -ErrorAction SilentlyContinue
}
