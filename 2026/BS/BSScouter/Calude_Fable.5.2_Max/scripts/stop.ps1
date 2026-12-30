# 🤖 AI 作成 (Claude Fable 5.2): 認識サーバの停止 (PC 本体からの停止要求。ほかのプロセスには触れない)
param([int]$Port = 8105)
$ErrorActionPreference = 'Stop'
try {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$Port/api/shutdown" -ContentType 'application/json' -Body '{}' -TimeoutSec 5 | Out-Null
    Write-Host "停止を要求しました (ポート $Port)"
} catch {
    Write-Host "ポート $Port で認識サーバは動いていません ($($_.Exception.Message))"
    exit 1
}
