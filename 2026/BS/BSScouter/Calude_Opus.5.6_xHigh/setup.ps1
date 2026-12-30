# 🤖 AI生成 (Claude Opus 5.6): 初回準備。-Llm qwen / paddle / all で Local LLM も取得 (通信はこの時だけ)
param([ValidateSet('none', 'qwen', 'paddle', 'all')][string]$Llm = 'none', [string[]]$Sets = @('BS72', '26RBS01', '26RSD03'))
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$env:UV_CACHE_DIR = "$PSScriptRoot\.cache\uv"
if (-not (Test-Path .venv)) {
    mise x uv@0.13.15 -- uv venv --python "$(mise where python@3.12.16)\python.exe" .venv
}
mise x uv@0.13.15 -- uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.venv\Scripts\python.exe -X utf8 tools\fetch_catalog.py @Sets
# 🤖 AI 追記 (2026-12-28): 全収録弾の No と公式カード名 (カタログ外のカードにも名称を表示するため)
.venv\Scripts\python.exe -X utf8 tools\fetch_catalog.py --names
$hf = 'https://huggingface.co'
$files = @()
if ($Llm -in 'qwen', 'all') {
    $files += , @('Qwen3.5-0.8B-Q8_0.gguf', "$hf/ggml-org/Qwen3.5-0.8B-GGUF/resolve/main/Qwen3.5-0.8B-Q8_0.gguf")
    $files += , @('mmproj-Qwen3.5-0.8B-Q8_0.gguf', "$hf/ggml-org/Qwen3.5-0.8B-GGUF/resolve/main/mmproj-Qwen3.5-0.8B-Q8_0.gguf")
}
if ($Llm -in 'paddle', 'all') {
    $files += , @('PaddleOCR-VL-1.8-BF16.gguf', "$hf/PaddlePaddle/PaddleOCR-VL-1.8-GGUF/resolve/main/PaddleOCR-VL-1.8-GGUF.gguf")
    $files += , @('mmproj-PaddleOCR-VL-1.8.gguf', "$hf/PaddlePaddle/PaddleOCR-VL-1.8-GGUF/resolve/main/PaddleOCR-VL-1.8-GGUF-mmproj.gguf")
}
New-Item -ItemType Directory -Force models | Out-Null
foreach ($f in $files) {
    if (Test-Path "models\$($f[0])") { continue }
    curl.exe -L --fail -C - -o "models\$($f[0]).part" $f[1]
    if ($LASTEXITCODE) { throw "取得失敗: $($f[0])" }
    Move-Item "models\$($f[0]).part" "models\$($f[0])"
}
