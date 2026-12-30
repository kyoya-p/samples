# 🤖 AI 作成 (Claude Fable 5.2): 試験の実行。サーバを使う試験は 8105 / 8505 で試験用サーバを起動し、終わりに止める
#   .\scripts\test.ps1            すべて (単体 + エンジン + サーバ結合 + ブラウザ結合 + Android の JVM 試験)
#   .\scripts\test.ps1 -Quick     単体試験だけ (モデルやサーバを使わない)
param([switch]$Quick)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw '.venv がありません。先に .\scripts\setup.ps1 を実行してください' }
if ($Quick) { & $py -m pytest -m 'not slow' @args } else { & $py -m pytest -s @args }
exit $LASTEXITCODE
