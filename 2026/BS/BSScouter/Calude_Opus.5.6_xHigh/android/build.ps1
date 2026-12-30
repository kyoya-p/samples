# 🤖 AI生成 (Claude Opus 5.6): APK のビルドと単体テスト。キャッシュは作業ディレクトリ内だけに作る
param([Parameter(ValueFromRemainingArguments)][string[]]$Tasks = @('assembleDebug', 'testDebugUnitTest'))
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$env:GRADLE_USER_HOME = "$root\.cache\gradle"
$env:ANDROID_USER_HOME = "$root\.cache\android"
if (-not $env:ANDROID_HOME) { $env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk" }
New-Item -ItemType Directory -Force $env:ANDROID_USER_HOME | Out-Null
mise x java@temurin-21.0.13.1+2.0.LTS gradle@9.6.1 -- gradle -p $PSScriptRoot --console=plain @Tasks
exit $LASTEXITCODE
