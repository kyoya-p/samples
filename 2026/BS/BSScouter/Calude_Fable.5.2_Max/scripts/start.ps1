# 🤖 AI 作成 (Claude Fable 5.2): 認識サーバの起動 (HTTP 127.0.0.1:8105 / HTTPS 0.0.0.0:8505)。止めるときは Ctrl+C か .\scripts\stop.ps1
#   .\scripts\start.ps1                  既定のモデル仕様 (hybrid)
#   .\scripts\start.ps1 --spec classic   モデル仕様を指定
#   .\scripts\start.ps1 --open           確認 UI をブラウザで開く
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw '.venv がありません。先に .\scripts\setup.ps1 を実行してください' }
& $py -m bscs serve @args
exit $LASTEXITCODE
