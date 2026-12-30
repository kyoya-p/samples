# 🤖 AI 作成 (Claude Fable 5.2): 初回の準備 (Python 環境・モデル・カタログ・索引・サンプル)。取得済みのものは取り直さない
#   .\scripts\setup.ps1                 既定 (ハイブリッド仕様まで)
#   .\scripts\setup.ps1 -Llm            Local LLM のモデル (約 1.6 GB) も取得
#   .\scripts\setup.ps1 -RefreshCatalog カタログを公式カードリストから取り直す
param(
    [switch]$Llm,
    [switch]$RefreshCatalog,
    [string]$PythonVersion = '3.12.16',
    [string]$UvVersion = '0.13.15'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Invoke-Step([string]$Title, [scriptblock]$Body) {
    Write-Host "== $Title"
    & $Body
    if ($LASTEXITCODE -ne 0) { throw "$Title が失敗しました (終了コード $LASTEXITCODE)" }
}

$python = Join-Path (mise where "python@$PythonVersion") 'python.exe'
Invoke-Step 'Python 環境 (.venv)' { mise x "uv@$UvVersion" -- uv sync --python $python }
$py = Join-Path $root '.venv\Scripts\python.exe'

Invoke-Step '埋め込みモデル' { & $py tools\fetch_models.py }
if ($Llm) { Invoke-Step 'Local LLM のモデル' { & $py tools\fetch_models.py --llm --no-embed } }

if ($RefreshCatalog -or -not (Test-Path (Join-Path $root 'data\catalog\cards.json'))) {
    Invoke-Step 'カタログ (公式カードリストから取得)' { & $py tools\build_catalog.py }
    Invoke-Step '照合用の索引' { & $py -m bscs index }
} elseif (-not (Get-ChildItem (Join-Path $root 'data\catalog\index') -Filter '*.npz' -ErrorAction SilentlyContinue)) {
    Invoke-Step '照合用の索引' { & $py -m bscs index }
} else {
    Write-Host '== カタログと索引: 既存のものを使用'
}

if (-not ((Test-Path (Join-Path $root 'samples\sample_still.jpg')) -and (Test-Path (Join-Path $root 'samples\sample_video.mp4')))) {
    Invoke-Step '検証用サンプル' { & $py tools\fetch_samples.py }
} else {
    Write-Host '== 検証用サンプル: 既存のものを使用'
}
Write-Host '準備が終わりました。起動: .\scripts\start.ps1'
