# 🤖 AI生成 (Claude Opus 5.6): 認識App の起動 (HTTP 8102 / HTTPS 8502)。-Local で PC 内のみに限定
param([switch]$Local, [string]$ModelProfile)
Set-Location $PSScriptRoot
$a = @('-X', 'utf8', '-m', 'bscouter')
if ($Local) { $a += '--host', '127.0.0.1' }
if ($ModelProfile) { $a += '--profile', $ModelProfile }
& .venv\Scripts\python.exe @a
