# Start BSCardScouter HTTP (8104) + HTTPS (8504) server
$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

if (-not $env:BS_HTTP_PORT) { $env:BS_HTTP_PORT = "8104" }
if (-not $env:BS_HTTPS_PORT) { $env:BS_HTTPS_PORT = "8504" }

$PyExe = Join-Path $RootDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) {
    throw "Virtual environment not found at $PyExe. Run uv venv + uv pip install first."
}

& $PyExe -m server.main
