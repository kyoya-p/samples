# 🤖 AI生成 (Claude Opus 5.6): 認識App の起動 (HTTP 8102 / HTTPS 8502)。-Local で PC 内のみに限定、-RequireAuth でトークン認証を使う
# 🤖 AI 修正 (2026-12-31): 無い指定を黙って無視していた (-RequireAuth を付けても認証なしで起動した) ため、CmdletBinding でエラーにする
[CmdletBinding()]
param([switch]$Local, [switch]$RequireAuth, [string]$ModelProfile)
Set-Location $PSScriptRoot
$a = @('-X', 'utf8', '-m', 'bscouter')
if ($Local) { $a += '--host', '127.0.0.1' }
if ($RequireAuth) { $a += '--require-auth' }
if ($ModelProfile) { $a += '--profile', $ModelProfile }
& .venv\Scripts\python.exe @a
