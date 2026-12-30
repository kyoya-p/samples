# 🤖[AI 生成 (Claude)]
# run_server.ps1 で起動したサーバと子プロセス (llama-server) を止める
$pidFile = Join-Path $PSScriptRoot 'data\server.pid'
if (-not (Test-Path $pidFile)) {
    Write-Output '起動中のサーバはありません'
    return
}
$id = [int](Get-Content $pidFile -Raw)
$process = Get-CimInstance Win32_Process -Filter "ProcessId = $id"
if ($process -and $process.CommandLine -match 'bsscouter') {
    taskkill /PID $id /T /F
}
Remove-Item $pidFile
