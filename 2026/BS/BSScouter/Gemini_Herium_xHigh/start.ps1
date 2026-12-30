param(
    [int]$HttpPort = 8103,
    [int]$HttpsPort = 8503,
    [string]$Model = "hybrid",
    [string]$PowerMode = "balanced"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$env:BSCS_HTTP_PORT = "$HttpPort"
$env:BSCS_HTTPS_PORT = "$HttpsPort"
$env:BSCS_ACTIVE_MODEL = $Model
$env:BSCS_POWER_MODE = $PowerMode
$env:OMP_NUM_THREADS = "4"

$PyExe = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) {
    Write-Host "[BSCardScouter] Creating Python 3.12 virtualenv via uv..."
    $BasePy = (mise where python@3.12.16) + "\python.exe"
    mise x uv@0.13.15 -- uv sync --python "$BasePy"
}

Write-Host "[BSCardScouter] Starting HTTP:$HttpPort / HTTPS:$HttpsPort (model=$Model, power=$PowerMode)..."
& $PyExe run.py
