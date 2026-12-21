# 🤖 AI生成: Gemma 4 / Whisper / OpenLLM (Qwen3-VL, InternVL3) 会議録画テキスト化→動画再現→Gemma 4 12B 評価 比較パイプライン (社外秘データは外部送信しない)
param(
  [ValidateSet('models', 'extract', 'textify', 'rebuild', 'eval', 'report', 'all')]
  [string]$Action = 'all',
  [int]$ClipSec = 0,
  [int]$SegSec = 0,
  [string]$Only = '',
  [string]$Profiles = '',
  [string]$DataDir = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-EnvOrDefault([string]$Name, [string]$Default) {
  $v = [Environment]::GetEnvironmentVariable($Name)
  if ([string]::IsNullOrWhiteSpace($v)) { return $Default }
  return $v
}

$inv = [System.Globalization.CultureInfo]::InvariantCulture
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

# スリープ抑止 (Win32 SetThreadExecutionState)
$sleepTypeAdded = $false
try {
  Add-Type -Namespace 'ReconWin32' -Name 'Power' -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Auto, SetLastError = true)]
public static extern uint SetThreadExecutionState(uint esFlags);
'@ -ErrorAction Stop
  $sleepTypeAdded = $true
} catch {
  if ('ReconWin32.Power' -as [type]) { $sleepTypeAdded = $true }
}
$esContinuous = [System.Convert]::ToUInt32('80000000', 16)
$esKeepAwake  = [System.Convert]::ToUInt32('80000001', 16)

$srcDir        = Get-EnvOrDefault 'RECON_SRC_DIR' 'G:\マイドライブ\tmp\1218'
if ($ClipSec -le 0) { $ClipSec = [int](Get-EnvOrDefault 'RECON_CLIP_SEC' '60') }
if ($SegSec -le 0)  { $SegSec  = [int](Get-EnvOrDefault 'RECON_SEG_SEC' '20') }
if ([string]::IsNullOrWhiteSpace($DataDir)) { $DataDir = 'recon_data' }
$dataRoot      = if ([System.IO.Path]::IsPathRooted($DataDir)) { $DataDir } else { Join-Path $PSScriptRoot $DataDir }
$sharedRoot    = Join-Path $dataRoot '_shared'

$modelDir      = Get-EnvOrDefault 'GEMMA_MODEL_DIR' 'C:\Users\kyoya\projs\samples\2026\Gemma\gemma4\models'
$whisperFile   = Get-EnvOrDefault 'WHISPER_MODEL_FILE' 'ggml-large-v3-turbo.bin'
$whisperV3File = Get-EnvOrDefault 'WHISPER_V3_MODEL_FILE' 'ggml-large-v3.bin'
$whisperModel  = Join-Path $modelDir $whisperFile
$evalModel     = Join-Path $modelDir (Get-EnvOrDefault 'RECON_EVAL_MODEL_FILE' 'gemma-4-12B-it-Q4_0.gguf')
$evalMmproj    = Join-Path $modelDir (Get-EnvOrDefault 'RECON_EVAL_MMPROJ_FILE' 'mmproj-gemma-4-12B-it-Q8_0.gguf')
$evalSegsRaw   = Get-EnvOrDefault 'RECON_EVAL_SEGS' '0,2'
$evalSegs      = @($evalSegsRaw -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ -match '^\d+$' } | ForEach-Object { [int]$_ })
$ttsVoice      = Get-EnvOrDefault 'RECON_TTS_VOICE' 'Microsoft Haruka Desktop'

$ctxSize       = Get-EnvOrDefault 'GEMMA_CTX' '8192'
$repeatPenalty = Get-EnvOrDefault 'GEMMA_REPEAT_PENALTY' '1.08'
$repeatLastN   = Get-EnvOrDefault 'GEMMA_REPEAT_LAST_N' '64'

$ffmpegDir     = Join-Path (mise where 'conda:ffmpeg').Trim() 'Library\bin'
$ffmpeg        = Join-Path $ffmpegDir 'ffmpeg.exe'
$ffprobe       = Join-Path $ffmpegDir 'ffprobe.exe'
$llama         = Join-Path (mise where 'github:ggml-org/llama.cpp').Trim() 'llama-cli.exe'
$whisperDir    = (mise where 'github:ggml-org/whisper.cpp').Trim()
$whisperCli    = Join-Path $whisperDir 'whisper-cli.exe'
$nodeCmd       = Get-Command node -ErrorAction SilentlyContinue
$node          = if ($nodeCmd) { $nodeCmd.Source } else { Join-Path (mise where 'node').Trim() 'node.exe' }

$transcribePs1 = Join-Path $PSScriptRoot 'transcribe_gemma4.ps1'
$renderMjs     = Join-Path $PSScriptRoot 'recon_render.mjs'
$sceneSchema   = Join-Path $PSScriptRoot 'recon_scene.schema.json'
$visSchema     = Join-Path $PSScriptRoot 'recon_eval_visual.schema.json'
$audSchema     = Join-Path $PSScriptRoot 'recon_eval_audio.schema.json'

# ダウンロード対象モデル (OpenLLM GGUF)
$downloadList = @(
  @{ file = 'Qwen3VL-4B-Instruct-Q4_K_M.gguf';      url = 'https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/Qwen3VL-4B-Instruct-Q4_K_M.gguf'; minBytes = 1500000000 },
  @{ file = 'mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf'; url = 'https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf'; minBytes = 200000000 },
  @{ file = 'InternVL3-2B-Instruct-Q4_K_M.gguf';    url = 'https://huggingface.co/ggml-org/InternVL3-2B-Instruct-GGUF/resolve/main/InternVL3-2B-Instruct-Q4_K_M.gguf'; minBytes = 700000000 },
  @{ file = 'mmproj-InternVL3-2B-Instruct-Q8_0.gguf'; url = 'https://huggingface.co/ggml-org/InternVL3-2B-Instruct-GGUF/resolve/main/mmproj-InternVL3-2B-Instruct-Q8_0.gguf'; minBytes = 150000000 },
  @{ file = 'MiniCPM-V-4-Q4_K_M.gguf';              url = 'https://huggingface.co/openbmb/MiniCPM-V-4-gguf/resolve/main/ggml-model-Q4_K_M.gguf'; minBytes = 1500000000 },
  @{ file = 'mmproj-MiniCPM-V-4-f16.gguf';          url = 'https://huggingface.co/openbmb/MiniCPM-V-4-gguf/resolve/main/mmproj-model-f16.gguf'; minBytes = 500000000 },
  @{ file = 'Qwen3VL-8B-Instruct-Q4_K_M.gguf';      url = 'https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct-GGUF/resolve/main/Qwen3VL-8B-Instruct-Q4_K_M.gguf'; minBytes = 3500000000 },
  @{ file = 'mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf'; url = 'https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct-GGUF/resolve/main/mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf'; minBytes = 400000000 },
  @{ file = 'GLM-4.6V-Flash-Q4_K_M.gguf';           url = 'https://huggingface.co/ggml-org/GLM-4.6V-Flash-GGUF/resolve/main/GLM-4.6V-Flash-Q4_K_M.gguf'; minBytes = 4500000000 },
  @{ file = 'mmproj-GLM-4.6V-Flash-Q8_0.gguf';      url = 'https://huggingface.co/ggml-org/GLM-4.6V-Flash-GGUF/resolve/main/mmproj-GLM-4.6V-Flash-Q8_0.gguf'; minBytes = 600000000 }
)

# 9 プロファイル定義
$allProfiles = [ordered]@{
  gemma4_e4b = [pscustomobject]@{
    id = 'gemma4_e4b'; asr = 'gemma4_e4b'; vlm = 'gemma4_e4b'
    asr_model = 'gemma-4-E4B-it-Q4_0.gguf'; asr_mmproj = 'mmproj-gemma-4-E4B-it-Q8_0.gguf'
    vlm_model = 'gemma-4-E4B-it-Q4_0.gguf'; vlm_mmproj = 'mmproj-gemma-4-E4B-it-Q8_0.gguf'
    asr_label = 'Gemma 4 E4B'; vlm_label = 'Gemma 4 E4B'
  }
  gemma4_e2b = [pscustomobject]@{
    id = 'gemma4_e2b'; asr = 'gemma4_e2b'; vlm = 'gemma4_e2b'
    asr_model = 'gemma-4-E2B-it-Q4_0.gguf'; asr_mmproj = 'mmproj-gemma-4-E2B-it-Q8_0.gguf'
    vlm_model = 'gemma-4-E2B-it-Q4_0.gguf'; vlm_mmproj = 'mmproj-gemma-4-E2B-it-Q8_0.gguf'
    asr_label = 'Gemma 4 E2B'; vlm_label = 'Gemma 4 E2B'
  }
  whisper_gemma4 = [pscustomobject]@{
    id = 'whisper_gemma4'; asr = 'whisper_turbo'; vlm = 'gemma4_e4b'
    asr_model = $whisperFile; asr_mmproj = ''
    vlm_model = 'gemma-4-E4B-it-Q4_0.gguf'; vlm_mmproj = 'mmproj-gemma-4-E4B-it-Q8_0.gguf'
    asr_label = 'Whisper turbo'; vlm_label = 'Gemma 4 E4B'
  }
  whisper_qwen3vl = [pscustomobject]@{
    id = 'whisper_qwen3vl'; asr = 'whisper_turbo'; vlm = 'qwen3vl_4b'
    asr_model = $whisperFile; asr_mmproj = ''
    vlm_model = 'Qwen3VL-4B-Instruct-Q4_K_M.gguf'; vlm_mmproj = 'mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf'
    asr_label = 'Whisper turbo'; vlm_label = 'Qwen3-VL-4B'
  }
  whisper_internvl3 = [pscustomobject]@{
    id = 'whisper_internvl3'; asr = 'whisper_turbo'; vlm = 'internvl3_2b'
    asr_model = $whisperFile; asr_mmproj = ''
    vlm_model = 'InternVL3-2B-Instruct-Q4_K_M.gguf'; vlm_mmproj = 'mmproj-InternVL3-2B-Instruct-Q8_0.gguf'
    asr_label = 'Whisper turbo'; vlm_label = 'InternVL3-2B'
  }
  whisperv3_qwen3vl = [pscustomobject]@{
    id = 'whisperv3_qwen3vl'; asr = 'whisper_v3'; vlm = 'qwen3vl_4b'
    asr_model = $whisperV3File; asr_mmproj = ''
    vlm_model = 'Qwen3VL-4B-Instruct-Q4_K_M.gguf'; vlm_mmproj = 'mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf'
    asr_label = 'Whisper large-v3'; vlm_label = 'Qwen3-VL-4B'
  }
  whisper_minicpmv4 = [pscustomobject]@{
    id = 'whisper_minicpmv4'; asr = 'whisper_turbo'; vlm = 'minicpmv4'
    asr_model = $whisperFile; asr_mmproj = ''
    vlm_model = 'MiniCPM-V-4-Q4_K_M.gguf'; vlm_mmproj = 'mmproj-MiniCPM-V-4-f16.gguf'
    asr_label = 'Whisper turbo'; vlm_label = 'MiniCPM-V-4'
  }
  whisper_qwen3vl8b = [pscustomobject]@{
    id = 'whisper_qwen3vl8b'; asr = 'whisper_turbo'; vlm = 'qwen3vl_8b'
    asr_model = $whisperFile; asr_mmproj = ''
    vlm_model = 'Qwen3VL-8B-Instruct-Q4_K_M.gguf'; vlm_mmproj = 'mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf'
    asr_label = 'Whisper turbo'; vlm_label = 'Qwen3-VL-8B'
  }
  whisper_glm46v = [pscustomobject]@{
    id = 'whisper_glm46v'; asr = 'whisper_turbo'; vlm = 'glm46v_flash'
    asr_model = $whisperFile; asr_mmproj = ''
    vlm_model = 'GLM-4.6V-Flash-Q4_K_M.gguf'; vlm_mmproj = 'mmproj-GLM-4.6V-Flash-Q8_0.gguf'
    asr_label = 'Whisper turbo'; vlm_label = 'GLM-4.6V-Flash'
  }
}

$profilesRaw = if (-not [string]::IsNullOrWhiteSpace($Profiles)) { $Profiles } else { Get-EnvOrDefault 'RECON_PROFILES' 'gemma4_e4b,gemma4_e2b,whisper_gemma4,whisper_qwen3vl,whisper_internvl3,whisperv3_qwen3vl,whisper_minicpmv4,whisper_qwen3vl8b,whisper_glm46v' }
$activeProfileIds = @($profilesRaw -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
foreach ($pidName in $activeProfileIds) {
  if (-not $allProfiles.Contains($pidName)) { throw "Unknown profile: $pidName" }
}
$activeProfiles = @($activeProfileIds | ForEach-Object { $allProfiles[$_] })

$numSegs = [int][Math]::Floor($ClipSec / $SegSec)
if ($numSegs -lt 1) { throw "ClipSec ($ClipSec) must be >= SegSec ($SegSec)" }
New-Item -ItemType Directory -Force -Path $dataRoot | Out-Null
New-Item -ItemType Directory -Force -Path $sharedRoot | Out-Null

function Write-Utf8([string]$Path, [string]$Text) {
  $parent = Split-Path -Parent $Path
  if (-not [string]::IsNullOrWhiteSpace($parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
  [System.IO.File]::WriteAllText($Path, $Text, $utf8NoBom)
}

function Read-Utf8([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path)) { return '' }
  return [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
}

function Read-DoubleFile([string]$Path) {
  $t = (Read-Utf8 $Path).Trim()
  $val = 0.0
  if ([double]::TryParse($t, [System.Globalization.NumberStyles]::Float, $inv, [ref]$val)) { return $val }
  return 0.0
}

function Write-Log([string]$Dir, [string]$Msg) {
  New-Item -ItemType Directory -Force -Path $Dir | Out-Null
  $ts = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
  [System.IO.File]::AppendAllText((Join-Path $Dir 'work.log'), "[$ts] $Msg`n", $utf8NoBom)
}

function Extract-AssistantBody([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path)) { return '' }
  $raw = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
  $lines = $raw -split "`r?`n"
  $idx = -1
  for ($i = 0; $i -lt $lines.Length; $i++) {
    if ($lines[$i] -match '^Assistant:\s*$') { $idx = $i; break }
  }
  $body = if ($idx -ge 0) {
    if ($idx + 1 -lt $lines.Length) { ($lines[($idx + 1)..($lines.Length - 1)] -join "`n") } else { '' }
  } else {
    $raw
  }
  $body = [regex]::Replace($body, '(?s)<think>.*?</think>', '')
  $body = [regex]::Replace($body, '(?s)<think>.*$', '')
  $body = [regex]::Replace($body, '(?s)<\|thought\|>.*?</\|thought\|>', '')
  return $body.Trim()
}

function Parse-JsonBody([string]$Text) {
  if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
  $s = $Text.IndexOf('{')
  $e = $Text.LastIndexOf('}')
  if ($s -lt 0 -or $e -le $s) { return $null }
  try { return ($Text.Substring($s, $e - $s + 1) | ConvertFrom-Json) } catch { return $null }
}

function Invoke-Ffmpeg([string[]]$FfmpegArgs, [string]$LogFile = '') {
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  if (-not [string]::IsNullOrWhiteSpace($LogFile)) {
    & $ffmpeg @FfmpegArgs *>> $LogFile
  } else {
    & $ffmpeg @FfmpegArgs 2>&1 | Out-Null
  }
  $ec = $LASTEXITCODE
  $ErrorActionPreference = $prevEap
  return $ec
}

function Get-MediaDuration([string]$Path) {
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $out = & $ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 $Path 2>&1 | Out-String
  $ErrorActionPreference = $prevEap
  $val = 0.0
  if ([double]::TryParse($out.Trim(), [System.Globalization.NumberStyles]::Float, $inv, [ref]$val)) { return $val }
  return 0.0
}

function Get-ImageSize([string]$Path) {
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $out = & $ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0:s=x $Path 2>&1 | Out-String
  $ErrorActionPreference = $prevEap
  return $out.Trim()
}

function Invoke-Llama(
  [string]$Model,
  [string]$Mmproj,
  [string]$Image,
  [string]$Audio,
  [string]$PromptFile,
  [string]$SchemaFile,
  [int]$NPredict,
  [string]$OutFile,
  [string]$LogFile
) {
  $argsList = @('-m', $Model)
  if (-not [string]::IsNullOrWhiteSpace($Mmproj)) { $argsList += @('--mmproj', $Mmproj) }
  if (-not [string]::IsNullOrWhiteSpace($Image))  { $argsList += @('--image', $Image, '--image-max-tokens', '768') }
  if (-not [string]::IsNullOrWhiteSpace($Audio))  { $argsList += @('--audio', $Audio) }
  $argsList += @(
    '-f', $PromptFile,
    '-c', $ctxSize,
    '-n', "$NPredict",
    '-rea', 'off',
    '-st',
    '--simple-io',
    '--no-warmup',
    '--temp', '0',
    '--repeat-penalty', $repeatPenalty,
    '--repeat-last-n', $repeatLastN
  )
  if (-not [string]::IsNullOrWhiteSpace($SchemaFile)) { $argsList += @('-jf', $SchemaFile) }
  $argsList += @('-o', $OutFile)

  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  & $llama @argsList *>> $LogFile
  $ec = $LASTEXITCODE
  $ErrorActionPreference = $prevEap
  return $ec
}

function Format-MmSs([int]$Sec) {
  return ('{0:D2}:{1:D2}' -f [int][Math]::Floor($Sec / 60), ($Sec % 60))
}

function Get-SourceVideos {
  $files = @(Get-ChildItem -LiteralPath $srcDir -Filter '*.webm' -File | Sort-Object Name)
  if (-not [string]::IsNullOrWhiteSpace($Only)) {
    $targets = @($Only -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
    $files = @($files | Where-Object { $targets -contains $_.BaseName -or $targets -contains $_.Name })
  }
  return ,$files
}

function Get-Timing([string]$Dir) {
  $p = Join-Path $Dir 'timing.json'
  if (Test-Path -LiteralPath $p) {
    $obj = Read-Utf8 $p | ConvertFrom-Json
    return [pscustomobject]@{
      sec_asr        = [double]$obj.sec_asr
      sec_vlm        = [double]$obj.sec_vlm
      sec_textify    = [double]$obj.sec_textify
      sec_rebuild    = [double]$obj.sec_rebuild
      sec_eval_vis   = [double]$obj.sec_eval_vis
      sec_eval_aud   = [double]$obj.sec_eval_aud
      sec_eval       = [double]$obj.sec_eval
      scene_fallback = [int]$obj.scene_fallback
    }
  }
  return [pscustomobject]@{
    sec_asr = 0.0; sec_vlm = 0.0; sec_textify = 0.0; sec_rebuild = 0.0
    sec_eval_vis = 0.0; sec_eval_aud = 0.0; sec_eval = 0.0; scene_fallback = 0
  }
}

function Save-Timing([string]$Dir, $Timing) {
  $Timing.sec_textify = [Math]::Round($Timing.sec_asr + $Timing.sec_vlm, 1)
  $Timing.sec_eval    = [Math]::Round($Timing.sec_eval_vis + $Timing.sec_eval_aud, 1)
  Write-Utf8 (Join-Path $Dir 'timing.json') ($Timing | ConvertTo-Json -Depth 4)
}

function Assert-BaseTools {
  $required = @($ffmpeg, $ffprobe, $llama, $whisperCli, $node, $whisperModel, $evalModel, $evalMmproj, $transcribePs1, $renderMjs, $sceneSchema, $visSchema, $audSchema)
  foreach ($prof in $activeProfiles) {
    foreach ($fn in @($prof.asr_model, $prof.asr_mmproj, $prof.vlm_model, $prof.vlm_mmproj)) {
      if (-not [string]::IsNullOrWhiteSpace($fn)) { $required += (Join-Path $modelDir $fn) }
    }
  }
  foreach ($p in ($required | Select-Object -Unique)) {
    if (-not (Test-Path -LiteralPath $p)) { throw "Required file not found: $p" }
  }
}

function Invoke-Models {
  New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
  $needed = @{}
  foreach ($prof in $activeProfiles) {
    foreach ($fn in @($prof.asr_model, $prof.asr_mmproj, $prof.vlm_model, $prof.vlm_mmproj)) {
      if (-not [string]::IsNullOrWhiteSpace($fn)) { $needed[$fn] = $true }
    }
  }
  foreach ($m in $downloadList) {
    if (-not $needed.ContainsKey($m.file)) { continue }
    $dest = Join-Path $modelDir $m.file
    if ((Test-Path -LiteralPath $dest) -and ((Get-Item -LiteralPath $dest).Length -ge $m.minBytes)) {
      $mb = [Math]::Round((Get-Item -LiteralPath $dest).Length / 1MB, 1)
      Write-Host "[models] OK (cached): $($m.file) (${mb} MB)"
      continue
    }
    Write-Host "[models] Downloading: $($m.file)"
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & curl.exe -L --fail -C - --retry 3 --retry-delay 5 -o $dest $m.url
    $ec = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($ec -ne 0) { throw "Download failed for $($m.file) (exit=$ec)" }
    $len = (Get-Item -LiteralPath $dest).Length
    if ($len -lt $m.minBytes) { throw "Downloaded file too small for $($m.file): $len bytes" }
    Write-Host ("[models] Saved: {0} ({1:N1} MB)" -f $m.file, ($len / 1MB))
  }
}

function Invoke-Extract($File) {
  $stem = $File.BaseName
  $sDir = Join-Path $sharedRoot $stem
  New-Item -ItemType Directory -Force -Path $sDir | Out-Null
  $log = Join-Path $sDir 'work.log'
  Write-Host "[extract] $stem"

  $origMp4 = Join-Path $sDir 'orig.mp4'
  if (-not (Test-Path -LiteralPath $origMp4)) {
    $ec = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-t', "$ClipSec", '-i', $File.FullName, '-r', '10', '-g', '10', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', $origMp4) $log
    if ($ec -ne 0) { throw "ffmpeg orig.mp4 failed for $stem (exit=$ec)" }
  }

  for ($k = 0; $k -lt $numSegs; $k++) {
    $segDir = Join-Path $sDir ("seg_{0:D2}" -f $k)
    New-Item -ItemType Directory -Force -Path $segDir | Out-Null
    $kf = Join-Path $segDir 'orig_kf.jpg'
    if (-not (Test-Path -LiteralPath $kf)) {
      $t = $k * $SegSec + [Math]::Floor($SegSec / 2)
      $ec = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-ss', "$t", '-i', $origMp4, '-vframes', '1', '-q:v', '2', $kf) $log
      if ($ec -ne 0) { throw "ffmpeg keyframe failed for $stem seg_$k (exit=$ec)" }
    }
    $aWav = Join-Path $sDir ("audio_{0:D2}.wav" -f $k)
    if (-not (Test-Path -LiteralPath $aWav)) {
      $aStart = $k * $SegSec
      $audDur = [Math]::Min(28, $SegSec)
      $ec = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-ss', "$aStart", '-t', "$audDur", '-i', $origMp4, '-vn', '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', $aWav) $log
      if ($ec -ne 0) { throw "ffmpeg audio chunk failed for $stem audio_$k (exit=$ec)" }
    }
  }
}

function Ensure-AsrCache($File, $Profile) {
  $stem = $File.BaseName
  $sDir = Join-Path $sharedRoot $stem
  $asrDir = Join-Path $sDir ("asr_{0}" -f $Profile.asr)
  New-Item -ItemType Directory -Force -Path $asrDir | Out-Null
  $log = Join-Path $asrDir 'work.log'
  $secFile = Join-Path $asrDir 'sec_asr.txt'
  $accSec = Read-DoubleFile $secFile

  for ($k = 0; $k -lt $numSegs; $k++) {
    $segAsrDir = Join-Path $asrDir ("seg_{0:D2}" -f $k)
    New-Item -ItemType Directory -Force -Path $segAsrDir | Out-Null
    $trFile = Join-Path $segAsrDir 'transcript.txt'
    if (Test-Path -LiteralPath $trFile) { continue }

    $start = $k * $SegSec
    $end = $start + $SegSec
    $aWav = Join-Path $sDir ("audio_{0:D2}.wav" -f $k)
    Write-Host "  [asr:$($Profile.asr)] $stem seg_$k ($start-$end s)"
    $sw = [Diagnostics.Stopwatch]::StartNew()

    if ($Profile.asr -like 'whisper_*') {
      $prefix = Join-Path $segAsrDir 'whisper_out'
      $wModel = Join-Path $modelDir $Profile.asr_model
      $prevEap = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      & $whisperCli -m $wModel -l ja -nt -np -otxt -of $prefix -f $aWav *>> $log
      $ec = $LASTEXITCODE
      $ErrorActionPreference = $prevEap
      $rawTxt = if ($ec -eq 0 -and (Test-Path -LiteralPath "$prefix.txt")) { (Read-Utf8 "$prefix.txt").Trim() } else { '' }
      if ($ec -ne 0) { Write-Log $asrDir "WARN seg_$k whisper exit=$ec" }
      # 無音時の定型ハルシネーション除去
      if ($rawTxt -match '^ご視聴ありがとうございました[。．.!！\s]*$') { $rawTxt = '' }
      Write-Utf8 $trFile $rawTxt
    } else {
      $prevM = [Environment]::GetEnvironmentVariable('GEMMA_MODEL_FILE')
      $prevMm = [Environment]::GetEnvironmentVariable('GEMMA_MMPROJ_FILE')
      try {
        [Environment]::SetEnvironmentVariable('GEMMA_MODEL_FILE', $Profile.asr_model)
        [Environment]::SetEnvironmentVariable('GEMMA_MMPROJ_FILE', $Profile.asr_mmproj)
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $audDur = [Math]::Min(28, $SegSec)
        & powershell -NoProfile -ExecutionPolicy Bypass -File $transcribePs1 -InputFile $File.FullName -StartSec $start -DurationSec $audDur -OutFile $trFile *>> $log
        $ec = $LASTEXITCODE
        $ErrorActionPreference = $prevEap
        if ($ec -ne 0 -or -not (Test-Path -LiteralPath $trFile)) {
          Write-Log $asrDir "WARN seg_$k gemma asr exit=$ec; writing empty"
          Write-Utf8 $trFile ''
        }
      } finally {
        [Environment]::SetEnvironmentVariable('GEMMA_MODEL_FILE', $prevM)
        [Environment]::SetEnvironmentVariable('GEMMA_MMPROJ_FILE', $prevMm)
      }
    }
    $sw.Stop()
    $accSec += $sw.Elapsed.TotalSeconds
    Write-Utf8 $secFile ([Math]::Round($accSec, 1).ToString($inv))
  }
}

function Ensure-VlmCache($File, $Profile) {
  $stem = $File.BaseName
  $sDir = Join-Path $sharedRoot $stem
  $vlmDir = Join-Path $sDir ("vlm_{0}" -f $Profile.vlm)
  New-Item -ItemType Directory -Force -Path $vlmDir | Out-Null
  $log = Join-Path $vlmDir 'work.log'
  $secFile = Join-Path $vlmDir 'sec_vlm.txt'
  $accSec = Read-DoubleFile $secFile

  $descPromptText = @(
    'この画像はオンライン会議アプリの画面キャプチャです。画面を見ていない人がこの説明文だけで画面を再現できるよう、日本語で正確に記述してください。'
    '次の見出しごとに箇条書きで書いてください:'
    '1) アプリと表示モード（ギャラリー表示/画面共有表示など）'
    '2) 上部の表示（経過時間などの文字）'
    '3) 参加者タイル（並び順に、表示名・アイコンの文字・発言中の強調枠の有無）'
    '4) 共有資料（タイトル・本文の全文・ロゴ・ページ番号。無ければ「なし」）'
    '5) 字幕パネル（有無と、直近5件までの発言者名と文）'
    '画像に無い情報は書かないこと。'
  ) -join "`n"
  $descPromptFile = Join-Path $vlmDir 'prompt_desc.txt'
  Write-Utf8 $descPromptFile $descPromptText

  $vModel = Join-Path $modelDir $Profile.vlm_model
  $vMmproj = Join-Path $modelDir $Profile.vlm_mmproj

  for ($k = 0; $k -lt $numSegs; $k++) {
    $segVlmDir = Join-Path $vlmDir ("seg_{0:D2}" -f $k)
    New-Item -ItemType Directory -Force -Path $segVlmDir | Out-Null
    $descFile = Join-Path $segVlmDir 'desc.txt'
    $descOut = Join-Path $segVlmDir 'desc.out'
    if (Test-Path -LiteralPath $descFile) { continue }

    $kf = Join-Path (Join-Path $sDir ("seg_{0:D2}" -f $k)) 'orig_kf.jpg'
    Write-Host "  [vlm:$($Profile.vlm)] $stem seg_$k desc"
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $ec = Invoke-Llama -Model $vModel -Mmproj $vMmproj -Image $kf -Audio '' -PromptFile $descPromptFile -SchemaFile '' -NPredict 500 -OutFile $descOut -LogFile $log
    if ($ec -ne 0) {
      Write-Log $vlmDir "WARN seg_$k vlm llama exit=$ec"
      Write-Utf8 $descFile ''
    } else {
      Write-Utf8 $descFile (Extract-AssistantBody $descOut)
    }
    $sw.Stop()
    $accSec += $sw.Elapsed.TotalSeconds
    Write-Utf8 $secFile ([Math]::Round($accSec, 1).ToString($inv))
  }
}

function Invoke-Textify($File, $Profile) {
  $stem = $File.BaseName
  Write-Host "[textify:$($Profile.id)] $stem"
  Ensure-AsrCache $File $Profile
  Ensure-VlmCache $File $Profile

  $sDir = Join-Path $sharedRoot $stem
  $asrDir = Join-Path $sDir ("asr_{0}" -f $Profile.asr)
  $vlmDir = Join-Path $sDir ("vlm_{0}" -f $Profile.vlm)
  $pDir = Join-Path (Join-Path $dataRoot $Profile.id) $stem
  New-Item -ItemType Directory -Force -Path $pDir | Out-Null

  $mdLines = @(
    "<!-- 🤖 AI生成 ($($Profile.vlm_label) / $($Profile.asr_label)) -->"
    "# $stem ($($Profile.id))"
    ''
  )

  for ($k = 0; $k -lt $numSegs; $k++) {
    $segP = Join-Path $pDir ("seg_{0:D2}" -f $k)
    New-Item -ItemType Directory -Force -Path $segP | Out-Null
    $trBody = (Read-Utf8 (Join-Path (Join-Path $asrDir ("seg_{0:D2}" -f $k)) 'transcript.txt')).Trim()
    $descBody = (Read-Utf8 (Join-Path (Join-Path $vlmDir ("seg_{0:D2}" -f $k)) 'desc.txt')).Trim()
    Write-Utf8 (Join-Path $segP 'transcript.txt') $trBody
    Write-Utf8 (Join-Path $segP 'desc.txt') $descBody

    $start = $k * $SegSec
    $end = $start + $SegSec
    $mdLines += "## seg $k ($(Format-MmSs $start)–$(Format-MmSs $end))"
    $mdLines += ''
    $mdLines += '### 画面'
    $mdLines += $(if ($descBody) { $descBody } else { '(なし)' })
    $mdLines += ''
    $mdLines += '### 音声'
    $mdLines += $(if ($trBody) { $trBody } else { '(無音/なし)' })
    $mdLines += ''
  }

  Write-Utf8 (Join-Path $pDir 'textify.md') ($mdLines -join "`n")

  $timing = Get-Timing $pDir
  $timing.sec_asr = Read-DoubleFile (Join-Path $asrDir 'sec_asr.txt')
  $timing.sec_vlm = Read-DoubleFile (Join-Path $vlmDir 'sec_vlm.txt')
  Save-Timing $pDir $timing
}

function Synthesize-TtsFit([string]$Text, [string]$SegDir, [int]$TargetSec, [string]$LogFile) {
  $rawWav = Join-Path $SegDir 'tts_raw.wav'
  $fitWav = Join-Path $SegDir 'tts_fit.wav'
  if (Test-Path -LiteralPath $fitWav) { return }

  if ([string]::IsNullOrWhiteSpace($Text)) {
    $ec = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', "$TargetSec", '-c:a', 'pcm_s16le', $fitWav) $LogFile
    if ($ec -ne 0) { throw "ffmpeg silence failed in $SegDir" }
    return
  }

  Add-Type -AssemblyName System.Speech
  $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
  try {
    try { $synth.SelectVoice($ttsVoice) } catch {
      Write-Log (Split-Path -Parent $SegDir) "WARN voice '$ttsVoice' select failed; using default"
    }
    $synth.SetOutputToWaveFile($rawWav)
    $synth.Speak($Text)
  } finally {
    $synth.Dispose()
  }

  $dur = Get-MediaDuration $rawWav
  $filters = @()
  if ($dur -gt $TargetSec -and $TargetSec -gt 0) {
    $ratio = [Math]::Min(3.0, $dur / $TargetSec)
    $rem = $ratio
    while ($rem -gt 2.0) {
      $filters += 'atempo=2.000'
      $rem = $rem / 2.0
    }
    $filters += ('atempo={0}' -f $rem.ToString('0.000', $inv))
  }
  $filters += "apad,atrim=0:$TargetSec"
  $ec = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-i', $rawWav, '-af', ($filters -join ','), '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', $fitWav) $LogFile
  if ($ec -ne 0) { throw "ffmpeg tts fit failed in $SegDir (exit=$ec)" }
}

function Invoke-Rebuild($File, $Profile) {
  $stem = $File.BaseName
  $pDir = Join-Path (Join-Path $dataRoot $Profile.id) $stem
  New-Item -ItemType Directory -Force -Path $pDir | Out-Null
  $log = Join-Path $pDir 'work.log'
  $timing = Get-Timing $pDir
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $fallbackCount = 0
  $vModel = Join-Path $modelDir $Profile.vlm_model

  Write-Host "[rebuild:$($Profile.id)] $stem"
  for ($k = 0; $k -lt $numSegs; $k++) {
    $segDir = Join-Path $pDir ("seg_{0:D2}" -f $k)
    New-Item -ItemType Directory -Force -Path $segDir | Out-Null
    $descText = (Read-Utf8 (Join-Path $segDir 'desc.txt')).Trim()
    $trText = (Read-Utf8 (Join-Path $segDir 'transcript.txt')).Trim()
    $sceneFile = Join-Path $segDir 'scene.json'
    $sceneOut = Join-Path $segDir 'scene.out'
    $scenePromptFile = Join-Path $segDir 'prompt_scene.txt'

    if (-not (Test-Path -LiteralPath $sceneFile)) {
      Write-Host "  [rebuild:$($Profile.id)] $stem seg_$k scene.json"
      $promptText = @(
        '以下の「画面説明」と「音声書き起こし」だけを根拠に、画面を描画するための JSON を出力してください。'
        '説明に無い要素は空文字・空配列・false にしてください。JSON のみ出力してください。'
        'view は共有資料（タイトルまたは本文）がある場合は必ず "screenshare"、無い場合のみ "gallery" にしてください。'
        ''
        '## 画面説明'
        $(if ($descText) { $descText } else { '(なし)' })
        ''
        '## 音声書き起こし'
        $(if ($trText) { $trText } else { '(なし)' })
      ) -join "`n"
      Write-Utf8 $scenePromptFile $promptText

      $parsed = $null
      for ($try = 1; $try -le 2; $try++) {
        $schemaArg = if ($try -eq 1) { $sceneSchema } else { '' }
        $ec = Invoke-Llama -Model $vModel -Mmproj '' -Image '' -Audio '' -PromptFile $scenePromptFile -SchemaFile $schemaArg -NPredict 750 -OutFile $sceneOut -LogFile $log
        if ($ec -eq 0) {
          $parsed = Parse-JsonBody (Extract-AssistantBody $sceneOut)
          if ($null -ne $parsed) { break }
        }
        Write-Log $pDir "WARN seg_$k scene.json try=$try ec=$ec schema=$([bool]$schemaArg)"
      }

      if ($null -eq $parsed) {
        $fallbackCount++
        $parsed = [pscustomobject]@{
          view = 'gallery'; clock = ''; participants = @()
          slide = [pscustomobject]@{ title = ''; lines = @(); logo = ''; page = '' }
          captions_panel = $false; captions = @()
        }
        Write-Log $pDir "WARN seg_$k using fallback scene.json"
      }
      Write-Utf8 $sceneFile ($parsed | ConvertTo-Json -Depth 6)
    }

    $png = Join-Path $segDir 'recon.png'
    if (-not (Test-Path -LiteralPath $png)) {
      Write-Host "  [rebuild:$($Profile.id)] $stem seg_$k render"
      $prevEap = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      & $node $renderMjs $segDir *>> $log
      $ec = $LASTEXITCODE
      $ErrorActionPreference = $prevEap
      if ($ec -ne 0 -or -not (Test-Path -LiteralPath $png)) { throw "recon_render.mjs failed for $($Profile.id)/$stem seg_$k (exit=$ec)" }
      if ((Get-ImageSize $png) -ne '1624x842') {
        $tmpPng = Join-Path $segDir 'recon_fix.png'
        $ec2 = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-i', $png, '-vf', 'scale=1624:842:force_original_aspect_ratio=decrease,pad=1624:842:(ow-iw)/2:(oh-ih)/2:color=white', $tmpPng) $log
        if ($ec2 -eq 0 -and (Test-Path -LiteralPath $tmpPng)) { Move-Item -Force $tmpPng $png }
      }
    }

    Synthesize-TtsFit -Text $trText -SegDir $segDir -TargetSec $SegSec -LogFile $log
  }

  $reconMp4 = Join-Path $pDir 'recon.mp4'
  if (-not (Test-Path -LiteralPath $reconMp4)) {
    Write-Host "  [rebuild:$($Profile.id)] $stem mux recon.mp4"
    $imgList = Join-Path $pDir 'img_list.txt'
    $audList = Join-Path $pDir 'aud_list.txt'
    $iLines = @()
    $aLines = @()
    for ($k = 0; $k -lt $numSegs; $k++) {
      $segDir = Join-Path $pDir ("seg_{0:D2}" -f $k)
      $pImg = (Join-Path $segDir 'recon.png').Replace('\', '/')
      $pAud = (Join-Path $segDir 'tts_fit.wav').Replace('\', '/')
      $iLines += "file '$pImg'"
      $iLines += "duration $SegSec"
      $aLines += "file '$pAud'"
    }
    $lastImg = (Join-Path (Join-Path $pDir ("seg_{0:D2}" -f ($numSegs - 1))) 'recon.png').Replace('\', '/')
    $iLines += "file '$lastImg'"
    Write-Utf8 $imgList ($iLines -join "`n")
    Write-Utf8 $audList ($aLines -join "`n")

    $ec = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', $imgList, '-f', 'concat', '-safe', '0', '-i', $audList, '-vf', 'fps=10,format=yuv420p', '-c:v', 'libx264', '-c:a', 'aac', '-t', "$ClipSec", '-shortest', $reconMp4) $log
    if ($ec -ne 0) { throw "ffmpeg mux failed for $($Profile.id)/$stem (exit=$ec)" }
  }

  $sw.Stop()
  $timing.sec_rebuild = [Math]::Round($timing.sec_rebuild + $sw.Elapsed.TotalSeconds, 1)
  $timing.scene_fallback = $fallbackCount
  Save-Timing $pDir $timing
}

function Ensure-AudioEvalCache($File, $Profile) {
  $stem = $File.BaseName
  $sDir = Join-Path $sharedRoot $stem
  $asrDir = Join-Path $sDir ("asr_{0}" -f $Profile.asr)
  $log = Join-Path $asrDir 'work.log'
  $secFile = Join-Path $asrDir 'sec_eval_audio.txt'
  $accSec = Read-DoubleFile $secFile

  for ($k = 0; $k -lt $numSegs; $k++) {
    $eaFile = Join-Path $asrDir ("eval_audio_{0:D2}.json" -f $k)
    if (Test-Path -LiteralPath $eaFile) { continue }

    $aWav = Join-Path $sDir ("audio_{0:D2}.wav" -f $k)
    $eaOut = Join-Path $asrDir ("eval_audio_{0:D2}.out" -f $k)
    $eaPrompt = Join-Path $asrDir ("prompt_eval_aud_{0:D2}.txt" -f $k)
    $trText = (Read-Utf8 (Join-Path (Join-Path $asrDir ("seg_{0:D2}" -f $k)) 'transcript.txt')).Trim()
    $scriptText = if ($trText) { $trText } else { '(無音)' }

    $aPromptText = @(
      '音声は元の会議音声です。以下は再現動画で読み上げた台本です。'
      '台本が元音声の発話内容をどれだけ再現しているか 0〜10 の整数で厳格に採点してください: content=意味・内容の一致、coverage=発話の網羅度、overall=総合。reason は日本語 1 文。JSON のみ出力してください。'
      ''
      '## 台本'
      $scriptText
    ) -join "`n"
    Write-Utf8 $eaPrompt $aPromptText
    Write-Host "  [eval-audio:$($Profile.asr)] $stem seg_$k (12B)"

    $sw = [Diagnostics.Stopwatch]::StartNew()
    $parsed = $null
    for ($try = 1; $try -le 2; $try++) {
      $ec = Invoke-Llama -Model $evalModel -Mmproj $evalMmproj -Image '' -Audio $aWav -PromptFile $eaPrompt -SchemaFile $audSchema -NPredict 300 -OutFile $eaOut -LogFile $log
      if ($ec -eq 0) {
        $parsed = Parse-JsonBody (Extract-AssistantBody $eaOut)
        if ($null -ne $parsed) { break }
      }
      Write-Log $asrDir "WARN audio_$k eval_audio try=$try ec=$ec"
    }
    if ($null -ne $parsed) {
      Write-Utf8 $eaFile ($parsed | ConvertTo-Json -Depth 4)
    }
    $sw.Stop()
    $accSec += $sw.Elapsed.TotalSeconds
    Write-Utf8 $secFile ([Math]::Round($accSec, 1).ToString($inv))
  }
}

function Invoke-Eval($File, $Profile) {
  $stem = $File.BaseName
  $sDir = Join-Path $sharedRoot $stem
  $asrDir = Join-Path $sDir ("asr_{0}" -f $Profile.asr)
  $pDir = Join-Path (Join-Path $dataRoot $Profile.id) $stem
  New-Item -ItemType Directory -Force -Path $pDir | Out-Null
  $log = Join-Path $pDir 'work.log'
  $timing = Get-Timing $pDir

  Write-Host "[eval:$($Profile.id)] $stem"
  Ensure-AudioEvalCache $File $Profile

  $sw = [Diagnostics.Stopwatch]::StartNew()
  $visPromptText = '1枚の画像の上段（赤い境界線より上）が「元の会議画面」、下段（赤い境界線より下）が「テキストのみから再現した画面」です。下段が上段をどれだけ再現しているか 0〜10 の整数で厳格に採点してください。上段に共有スライドがあるのに下段に無い場合（またはその逆）は layout と text を 4 以下にしてください。layout=表示モードと領域配置の一致、text=共有資料と字幕の文字内容の一致、people=参加者の人数・名前の一致、overall=総合。reason は日本語 1 文。JSON のみ出力してください。'
  $visPromptFile = Join-Path $pDir 'prompt_eval_vis.txt'
  Write-Utf8 $visPromptFile $visPromptText

  $targetSegs = @($evalSegs | Where-Object { $_ -ge 0 -and $_ -lt $numSegs })
  if ($targetSegs.Count -eq 0) { $targetSegs = @(0) }

  $visScores = @()
  foreach ($k in $targetSegs) {
    $segP = Join-Path $pDir ("seg_{0:D2}" -f $k)
    $kf = Join-Path (Join-Path $sDir ("seg_{0:D2}" -f $k)) 'orig_kf.jpg'
    $reconPng = Join-Path $segP 'recon.png'
    $pair = Join-Path $segP 'pair.jpg'
    $evFile = Join-Path $segP 'eval_visual.json'
    $evOut = Join-Path $segP 'eval_visual.out'

    if (-not (Test-Path -LiteralPath $pair)) {
      $ec = Invoke-Ffmpeg @('-hide_banner', '-loglevel', 'error', '-y', '-i', $kf, '-i', $reconPng, '-filter_complex', '[0:v]scale=1024:531[top];[1:v]scale=1024:531[bot];color=c=#e60012:s=1024x18:d=1[bar];[top][bar][bot]vstack=inputs=3', '-vframes', '1', '-q:v', '2', $pair) $log
      if ($ec -ne 0) { throw "ffmpeg pair.jpg failed for $($Profile.id)/$stem seg_$k (exit=$ec)" }
    }

    if (-not (Test-Path -LiteralPath $evFile)) {
      Write-Host "  [eval-vis:$($Profile.id)] $stem seg_$k (12B)"
      $parsed = $null
      for ($try = 1; $try -le 2; $try++) {
        $ec = Invoke-Llama -Model $evalModel -Mmproj $evalMmproj -Image $pair -Audio '' -PromptFile $visPromptFile -SchemaFile $visSchema -NPredict 300 -OutFile $evOut -LogFile $log
        if ($ec -eq 0) {
          $parsed = Parse-JsonBody (Extract-AssistantBody $evOut)
          if ($null -ne $parsed) { break }
        }
        Write-Log $pDir "WARN seg_$k eval_visual try=$try ec=$ec"
      }
      if ($null -ne $parsed) {
        Write-Utf8 $evFile ($parsed | ConvertTo-Json -Depth 4)
      }
    }
    if (Test-Path -LiteralPath $evFile) { $visScores += (Read-Utf8 $evFile | ConvertFrom-Json) }
  }

  $audScores = @()
  for ($k = 0; $k -lt $numSegs; $k++) {
    $eaFile = Join-Path $asrDir ("eval_audio_{0:D2}.json" -f $k)
    if (Test-Path -LiteralPath $eaFile) { $audScores += (Read-Utf8 $eaFile | ConvertFrom-Json) }
  }

  $ssims = @()
  for ($k = 0; $k -lt $numSegs; $k++) {
    $segP = Join-Path $pDir ("seg_{0:D2}" -f $k)
    $ssimFile = Join-Path $segP 'ssim.txt'
    if (-not (Test-Path -LiteralPath $ssimFile)) {
      $kf = Join-Path (Join-Path $sDir ("seg_{0:D2}" -f $k)) 'orig_kf.jpg'
      $rp = Join-Path $segP 'recon.png'
      $prevEap = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      $out = & $ffmpeg -hide_banner -i $kf -i $rp -lavfi '[0:v]scale=812:421,format=gray[a];[1:v]scale=812:421,format=gray[b];[a][b]ssim' -f null - 2>&1 | Out-String
      $ErrorActionPreference = $prevEap
      if ($out -match 'All:([0-9]+(?:\.[0-9]+)?)') { Write-Utf8 $ssimFile $Matches[1] }
      else { Write-Log $pDir "WARN seg_$k ssim parse failed"; Write-Utf8 $ssimFile '0' }
    }
    $sv = 0.0
    if ([double]::TryParse((Read-Utf8 $ssimFile).Trim(), [System.Globalization.NumberStyles]::Float, $inv, [ref]$sv)) { $ssims += $sv }
  }

  $sw.Stop()
  $timing.sec_eval_vis = [Math]::Round($timing.sec_eval_vis + $sw.Elapsed.TotalSeconds, 1)
  $timing.sec_eval_aud = Read-DoubleFile (Join-Path $asrDir 'sec_eval_audio.txt')
  Save-Timing $pDir $timing

  $mean = {
    param($arr)
    if ($null -eq $arr -or @($arr).Count -eq 0) { return $null }
    return [double]((@($arr) | Measure-Object -Average).Average)
  }

  $vOverall = & $mean @($visScores | ForEach-Object { [double]$_.overall })
  $vLayout  = & $mean @($visScores | ForEach-Object { [double]$_.layout })
  $vText    = & $mean @($visScores | ForEach-Object { [double]$_.text })
  $vPeople  = & $mean @($visScores | ForEach-Object { [double]$_.people })
  $aOverall = & $mean @($audScores | ForEach-Object { [double]$_.overall })
  $aContent = & $mean @($audScores | ForEach-Object { [double]$_.content })
  $aCov     = & $mean @($audScores | ForEach-Object { [double]$_.coverage })
  $sMean    = & $mean $ssims

  $V = if ($null -ne $vOverall) { [Math]::Round($vOverall * 10.0, 1) } else { 0.0 }
  $A = if ($null -ne $aOverall) { [Math]::Round($aOverall * 10.0, 1) } else { 0.0 }
  $S = if ($null -ne $sMean)    { [Math]::Round($sMean * 100.0, 1) } else { 0.0 }
  $total = [Math]::Round(0.4 * $V + 0.4 * $A + 0.2 * $S, 1)
  $grade = if ($total -ge 80) { 'A (高評価)' } elseif ($total -ge 60) { 'B' } else { 'C' }

  $score = [pscustomobject]@{
    profile        = $Profile.id
    file           = $stem
    asr            = $Profile.asr_label
    vlm_llm        = $Profile.vlm_label
    V              = $V
    A              = $A
    S              = $S
    total          = $total
    grade          = $grade
    v_layout       = if ($null -ne $vLayout)  { [Math]::Round($vLayout, 2) } else { $null }
    v_text         = if ($null -ne $vText)    { [Math]::Round($vText, 2) } else { $null }
    v_people       = if ($null -ne $vPeople)  { [Math]::Round($vPeople, 2) } else { $null }
    a_content      = if ($null -ne $aContent) { [Math]::Round($aContent, 2) } else { $null }
    a_coverage     = if ($null -ne $aCov)     { [Math]::Round($aCov, 2) } else { $null }
    n_visual       = $visScores.Count
    n_audio        = $audScores.Count
    scene_fallback = $timing.scene_fallback
    sec_textify    = $timing.sec_textify
    sec_rebuild    = $timing.sec_rebuild
    sec_eval       = $timing.sec_eval
  }
  Write-Utf8 (Join-Path $pDir 'score.json') ($score | ConvertTo-Json -Depth 4)
  Write-Host ("  [score:{0}] {1}: V={2} A={3} S={4} total={5} grade={6}" -f $Profile.id, $stem, $V, $A, $S, $total, $grade)
}

function Invoke-Report {
  $files = Get-SourceVideos
  $rows = @()
  foreach ($p in $activeProfiles) {
    foreach ($f in $files) {
      $sp = Join-Path (Join-Path (Join-Path $dataRoot $p.id) $f.BaseName) 'score.json'
      if (Test-Path -LiteralPath $sp) { $rows += (Read-Utf8 $sp | ConvertFrom-Json) }
    }
  }
  if ($rows.Count -eq 0) { Write-Warning 'No score.json found for report.'; return }

  $isDefault = ($DataDir -eq 'recon_data' -or [string]::IsNullOrWhiteSpace($DataDir))
  $csvPath = if ($isDefault) { Join-Path $PSScriptRoot 'recon_results.csv' } else { Join-Path $dataRoot 'recon_results.csv' }
  $mdPath  = if ($isDefault) { Join-Path $PSScriptRoot 'recon_report.md' } else { Join-Path $dataRoot 'recon_report.md' }

  $csvLines = @('profile,file,asr,vlm_llm,V,A,S,total,grade,v_layout,v_text,v_people,a_content,a_coverage,n_visual,n_audio,scene_fallback,sec_textify,sec_rebuild,sec_eval')
  foreach ($r in $rows) {
    $csvLines += ('{0},{1},{2},{3},{4},{5},{6},{7},{8},{9},{10},{11},{12},{13},{14},{15},{16},{17},{18},{19}' -f
      $r.profile, $r.file, $r.asr, $r.vlm_llm, $r.V, $r.A, $r.S, $r.total, $r.grade,
      $r.v_layout, $r.v_text, $r.v_people, $r.a_content, $r.a_coverage,
      $r.n_visual, $r.n_audio, $r.scene_fallback, $r.sec_textify, $r.sec_rebuild, $r.sec_eval)
  }
  Write-Utf8 $csvPath ($csvLines -join "`n")

  $avgOf = {
    param($vals)
    $clean = @($vals | Where-Object { $null -ne $_ })
    if ($clean.Count -eq 0) { return 0.0 }
    return [double](($clean | Measure-Object -Average).Average)
  }

  $summaries = @()
  foreach ($p in $activeProfiles) {
    $pr = @($rows | Where-Object { $_.profile -eq $p.id })
    if ($pr.Count -eq 0) { continue }
    $avgV     = [Math]::Round((& $avgOf @($pr | ForEach-Object { [double]$_.V })), 1)
    $avgA     = [Math]::Round((& $avgOf @($pr | ForEach-Object { [double]$_.A })), 1)
    $avgS     = [Math]::Round((& $avgOf @($pr | ForEach-Object { [double]$_.S })), 1)
    $avgTot   = [Math]::Round((& $avgOf @($pr | ForEach-Object { [double]$_.total })), 1)
    $grade    = if ($avgTot -ge 80) { 'A (高評価)' } elseif ($avgTot -ge 60) { 'B' } else { 'C' }
    $avgLay   = [Math]::Round((& $avgOf @($pr | ForEach-Object { $_.v_layout })), 2)
    $avgTxt   = [Math]::Round((& $avgOf @($pr | ForEach-Object { $_.v_text })), 2)
    $avgPpl   = [Math]::Round((& $avgOf @($pr | ForEach-Object { $_.v_people })), 2)
    $avgCon   = [Math]::Round((& $avgOf @($pr | ForEach-Object { $_.a_content })), 2)
    $avgCov   = [Math]::Round((& $avgOf @($pr | ForEach-Object { $_.a_coverage })), 2)
    $sumFb    = [int]((@($pr | ForEach-Object { [int]$_.scene_fallback }) | Measure-Object -Sum).Sum)
    $avgSec   = [Math]::Round((& $avgOf @($pr | ForEach-Object { [double]$_.sec_textify + [double]$_.sec_rebuild + [double]$_.sec_eval })), 1)
    $summaries += [pscustomobject]@{
      id = $p.id; asr = $p.asr_label; vlm = $p.vlm_label; n = $pr.Count
      V = $avgV; A = $avgA; S = $avgS; total = $avgTot; grade = $grade
      layout = $avgLay; text = $avgTxt; people = $avgPpl; content = $avgCon; coverage = $avgCov
      fallback = $sumFb; avg_sec = $avgSec
    }
  }
  $summaries = @($summaries | Sort-Object -Property total -Descending)

  $md = @(
    '<!-- 🤖 AI生成: recon_pipeline.ps1 report による自動生成 -->'
    ''
    '# 会議録画 テキスト化→動画再現 OpenLLM 比較レポート'
    ''
    ("- 対象: ``G:\マイドライブ\tmp\1218\*.webm`` × $($files.Count) ファイル（各先頭 $ClipSec 秒、${SegSec}秒セグメント×${numSegs}本）")
    ("- 視覚評価: 上下比較画像 ``1024x1080``（上=元画面、赤線、下=再現画面）、対象セグメント ``$evalSegsRaw``")
    '- 動画再現: 各モデルのテキスト出力のみから `scene.json` 生成 → Node HTML + ヘッドレス Chrome (`1624x842`) + `Microsoft Haruka Desktop` TTS + ffmpeg'
    '- 共通評価モデル: `gemma-4-12B-it-Q4_0.gguf` (+ `mmproj-gemma-4-12B-it-Q8_0.gguf`) + ffmpeg SSIM'
    '- スコア式: `総合 = 0.4 * 視覚V + 0.4 * 音声A + 0.2 * SSIM S`（判定: `>=80` A (高評価) / `60-79.9` B / `<60` C）'
    '- 再現コマンド: `mise run recon-all`'
    '- 機密保護: 社外送信なし（すべてローカル実行）。本レポートにはスコア・判定・処理時間のみを記載。'
    ''
    '## 1. モデル構成一覧'
    ''
    '| Profile | 音声認識 (ASR) | 画面記述・シーン生成 (VLM/LLM) | 評価モデル |'
    '|---|---|---|---|'
  )
  foreach ($p in $activeProfiles) {
    $md += "| ``$($p.id)`` | $($p.asr_label) | $($p.vlm_label) | Gemma 4 12B + SSIM |"
  }

  $md += @(
    ''
    '## 2. モデル別 総合比較サマリー（総合スコア降順）'
    ''
    '| モデル構成 | 音声ASR | 画面・再現LLM | 視覚 V | 音声 A | SSIM S | 総合スコア | 判定 | layout | text | people | content | coverage | fallback数 | 平均処理秒/本 |'
    '|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|'
  )
  foreach ($s in $summaries) {
    $md += "| ``$($s.id)`` | $($s.asr) | $($s.vlm) | $($s.V) | $($s.A) | $($s.S) | **$($s.total)** | $($s.grade) | $($s.layout) | $($s.text) | $($s.people) | $($s.content) | $($s.coverage) | $($s.fallback) | $($s.avg_sec) |"
  }

  $md += @(
    ''
    '## 3. ファイル×モデル 総合スコア一覧'
    ''
  )
  $hdr = '| ファイル | ' + (($activeProfiles | ForEach-Object { "``$($_.id)``" }) -join ' | ') + ' |'
  $sep = '|---|' + (($activeProfiles | ForEach-Object { '---:' }) -join '|') + '|'
  $md += $hdr
  $md += $sep
  foreach ($f in $files) {
    $cells = @()
    foreach ($p in $activeProfiles) {
      $hit = @($rows | Where-Object { $_.profile -eq $p.id -and $_.file -eq $f.BaseName })
      $cells += $(if ($hit.Count -gt 0) { "$($hit[0].total)" } else { '-' })
    }
    $md += "| $($f.BaseName) | " + ($cells -join ' | ') + ' |'
  }
  $avgCells = @()
  foreach ($p in $activeProfiles) {
    $hit = @($summaries | Where-Object { $_.id -eq $p.id })
    $avgCells += $(if ($hit.Count -gt 0) { "**$($hit[0].total)**" } else { '-' })
  }
  $md += '| **平均** | ' + ($avgCells -join ' | ') + ' |'

  Write-Utf8 $mdPath ($md -join "`n")
  Write-Host "REPORT SAVED: $mdPath ($($rows.Count) rows)"
}

# メイン実行
try {
  if ($sleepTypeAdded) { [void][ReconWin32.Power]::SetThreadExecutionState($esKeepAwake) }
  $actions = if ($Action -eq 'all') { @('models', 'extract', 'textify', 'rebuild', 'eval', 'report') } else { @($Action) }
  if ($actions -contains 'models') { Invoke-Models }
  $needTools = @($actions | Where-Object { $_ -ne 'models' -and $_ -ne 'report' })
  if ($needTools.Count -gt 0) { Assert-BaseTools }
  $files = Get-SourceVideos
  if ($files.Count -eq 0 -and $needTools.Count -gt 0) { throw "No matching .webm files in $srcDir (Only='$Only')" }

  foreach ($act in $actions) {
    switch ($act) {
      'models'  { }
      'extract' { foreach ($f in $files) { Invoke-Extract $f } }
      'textify' { foreach ($f in $files) { foreach ($p in $activeProfiles) { Invoke-Textify $f $p } } }
      'rebuild' { foreach ($f in $files) { foreach ($p in $activeProfiles) { Invoke-Rebuild $f $p } } }
      'eval'    { foreach ($f in $files) { foreach ($p in $activeProfiles) { Invoke-Eval $f $p } } }
      'report'  { Invoke-Report }
    }
  }
} finally {
  if ($sleepTypeAdded) { [void][ReconWin32.Power]::SetThreadExecutionState($esContinuous) }
}
