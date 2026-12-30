# 🤖[AI 生成 (Claude)]
# 認識サーバを起動する。引数はそのまま渡る (例: .\run_server.ps1 --engine match)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    mise x uv@0.13.15 -- uv sync --project $PSScriptRoot --python 3.12
}
$env:PYTHONPATH = Join-Path $PSScriptRoot 'server'
$env:PYTHONUTF8 = '1'
& $python -m bsscouter @args
