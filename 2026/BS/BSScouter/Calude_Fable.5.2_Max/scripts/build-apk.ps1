# 🤖 AI 作成 (Claude Fable 5.2): Android カメラ App (デバッグ版 APK) のビルド。出力: dist\BSCardScouterCamera-debug.apk
#   Android SDK の場所は環境変数 ANDROID_HOME (未設定なら %LOCALAPPDATA%\Android\Sdk)
param(
    [string]$Java = 'java@temurin-21.0.13.1+2.0.LTS',
    [string]$Gradle = 'gradle@9.6.1'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not $env:ANDROID_HOME) { $env:ANDROID_HOME = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
if (-not (Test-Path (Join-Path $env:ANDROID_HOME 'platforms'))) { throw "Android SDK が見つかりません: $env:ANDROID_HOME" }
# --no-daemon: ビルドのあとに Gradle のプロセスを残さない
mise x $Java $Gradle -- gradle -p (Join-Path $root 'android') --no-daemon --console=plain :app:assembleDebug
if ($LASTEXITCODE -ne 0) { throw "ビルドが失敗しました (終了コード $LASTEXITCODE)" }
$apk = Join-Path $root 'android\app\build\outputs\apk\debug\app-debug.apk'
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force $dist | Out-Null
Copy-Item $apk (Join-Path $dist 'BSCardScouterCamera-debug.apk') -Force
Write-Host ("APK: {0} ({1:N0} バイト)" -f (Join-Path $dist 'BSCardScouterCamera-debug.apk'), (Get-Item $apk).Length)
