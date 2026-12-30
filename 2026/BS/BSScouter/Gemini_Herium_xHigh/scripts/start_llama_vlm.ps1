param(
    [Parameter(Mandatory=$true)][string]$ModelPath,
    [Parameter(Mandatory=$true)][string]$MmprojPath,
    [int]$Port = 8180,
    [int]$Threads = 6
)

$ErrorActionPreference = "Stop"
$LlamaDir = mise where github:ggml-org/llama.cpp@b13171
$Exe = Join-Path $LlamaDir "llama-server.exe"

if (-not (Test-Path $Exe)) {
    throw "llama-server.exe not found at $Exe"
}

Write-Host "[BSCardScouter] Starting Local VLM (llama-server) on http://127.0.0.1:$Port ..."
Write-Host "  Model : $ModelPath"
Write-Host "  Mmproj: $MmprojPath"
Write-Host "  Note  : CPU mode (Ryzen 5 5500). Expect several seconds per card."

& $Exe `
    -m "$ModelPath" `
    --mmproj "$MmprojPath" `
    --host 127.0.0.1 `
    --port $Port `
    -t $Threads `
    -c 2048 `
    --no-webui
