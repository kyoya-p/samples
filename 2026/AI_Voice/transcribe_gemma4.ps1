# 🤖 AI生成
# Gemma 4 ローカル音声文字起こし (無音区切り分割 + 公式英語プロンプト + DRY/repeat-penalty 反復抑止)
param(
  [string]$InputFile = '',
  [double]$StartSec = 0,
  [double]$DurationSec = 60,
  [string]$OutFile = '',
  [string]$WorkDir = '',
  [string]$MetricsJson = ''
)

$ErrorActionPreference = 'Stop'

function Get-EnvOrDefault([string]$Name, [string]$Default) {
  $val = [Environment]::GetEnvironmentVariable($Name)
  if ([string]::IsNullOrWhiteSpace($val)) { return $Default }
  return $val.Trim()
}

if ([string]::IsNullOrWhiteSpace($InputFile)) { $InputFile = Get-EnvOrDefault 'VIDEO_SRC' '' }
if ([string]::IsNullOrWhiteSpace($InputFile)) { throw 'InputFile / VIDEO_SRC is not specified.' }
if (-not (Test-Path -LiteralPath $InputFile)) { throw "InputFile not found: $InputFile" }

if ([string]::IsNullOrWhiteSpace($OutFile)) {
  $stem = [System.IO.Path]::GetFileNameWithoutExtension($InputFile)
  $endLabel = [int]($StartSec + $DurationSec)
  $startLabel = [int]$StartSec
  if ($startLabel -eq 0 -and $endLabel -eq 60) {
    $OutFile = Join-Path $PSScriptRoot ("{0}_1min.gemma4.txt" -f $stem)
  } else {
    $OutFile = Join-Path $PSScriptRoot ("{0}_{1}s-{2}s.gemma4.txt" -f $stem, $startLabel, $endLabel)
  }
}

if ([string]::IsNullOrWhiteSpace($WorkDir)) {
  $WorkDir = Join-Path $env:TEMP ("ai_voice_gemma4_{0}" -f ([guid]::NewGuid().ToString('N').Substring(0, 8)))
}
New-Item -ItemType Directory -Force -Path $WorkDir | Out-Null

# 環境変数からパラメータ読込 (未設定時は検証済み既定値)
$modelDir         = Get-EnvOrDefault 'GEMMA_MODEL_DIR' 'C:\Users\kyoya\projs\samples\2026\Gemma\gemma4\models'
$modelFile        = Get-EnvOrDefault 'GEMMA_MODEL_FILE' 'gemma-4-E4B-it-Q4_0.gguf'
$mmprojFile       = Get-EnvOrDefault 'GEMMA_MMPROJ_FILE' 'mmproj-gemma-4-E4B-it-Q8_0.gguf'
$ctxSize          = Get-EnvOrDefault 'GEMMA_CTX' '8192'
$temp             = Get-EnvOrDefault 'GEMMA_TEMP' '0'
$dryMultiplier    = Get-EnvOrDefault 'GEMMA_DRY_MULTIPLIER' '0.8'
$dryBase          = Get-EnvOrDefault 'GEMMA_DRY_BASE' '1.75'
$dryAllowedLen    = Get-EnvOrDefault 'GEMMA_DRY_ALLOWED_LENGTH' '2'
$dryPenaltyLastN  = Get-EnvOrDefault 'GEMMA_DRY_PENALTY_LAST_N' '512'
$repeatPenalty    = Get-EnvOrDefault 'GEMMA_REPEAT_PENALTY' '1.08'
$repeatLastN      = Get-EnvOrDefault 'GEMMA_REPEAT_LAST_N' '64'
$noiseDb          = [double](Get-EnvOrDefault 'SILENCE_DB' '-35')
$minSilence       = [double](Get-EnvOrDefault 'SILENCE_MIN_SEC' '0.6')
$padSec           = [double](Get-EnvOrDefault 'CHUNK_PAD_SEC' '0.20')
$mergeGapSec      = [double](Get-EnvOrDefault 'CHUNK_MERGE_GAP_SEC' '0.8')
$maxChunkSec      = [double](Get-EnvOrDefault 'MAX_CHUNK_SEC' '18')
$minSpeechSec     = [double](Get-EnvOrDefault 'MIN_SPEECH_SEC' '0.4')
$maxPredictMin    = [int](Get-EnvOrDefault 'N_PREDICT_MIN' '64')
$maxPredictPerSec = [int](Get-EnvOrDefault 'N_PREDICT_PER_SEC' '12')
$maxPredictCap    = [int](Get-EnvOrDefault 'N_PREDICT_CAP' '300')
$prompt           = Get-EnvOrDefault 'GEMMA_PROMPT' 'Transcribe the following speech segment in Japanese into Japanese text. Follow these specific instructions for formatting the answer: Only output the transcription, with no newlines. When transcribing numbers, write the digits.'

$model  = Join-Path $modelDir $modelFile
$mmproj = Join-Path $modelDir $mmprojFile
if (-not (Test-Path -LiteralPath $model))  { throw "Model not found: $model" }
if (-not (Test-Path -LiteralPath $mmproj)) { throw "MMProj not found: $mmproj" }

# mise 管理の実行ファイル実体パスを解決 (.cmd shim による % 再展開を回避)
$ffmpeg = Join-Path (mise where 'conda:ffmpeg').Trim() 'Library\bin\ffmpeg.exe'
$llama  = Join-Path (mise where 'github:ggml-org/llama.cpp').Trim() 'llama-cli.exe'
if (-not (Test-Path -LiteralPath $ffmpeg)) { throw "ffmpeg.exe not found: $ffmpeg" }
if (-not (Test-Path -LiteralPath $llama))  { throw "llama-cli.exe not found: $llama" }

function Extract-AssistantBody([string]$Path) {
  if (-not (Test-Path -LiteralPath $Path)) { return '' }
  $raw = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
  $lines = $raw -split "`r?`n"
  $idx = -1
  for ($i = 0; $i -lt $lines.Length; $i++) {
    if ($lines[$i] -match '^Assistant:\s*$') { $idx = $i; break }
  }
  if ($idx -ge 0) {
    if ($idx + 1 -lt $lines.Length) {
      return ($lines[($idx + 1)..($lines.Length - 1)] -join "`n").Trim()
    }
    return ''
  }
  return $raw.Trim()
}

function Test-TranscriptQuality([AllowEmptyString()][string]$Text) {
  if ($null -eq $Text) { $Text = '' }
  $norm = ($Text -replace '[\s\u3000、。,.!?！？]+', '')
  $repHits = 0
  $repSamples = @()
  $len = $norm.Length
  for ($k = 2; $k -le 30; $k++) {
    if ($k * 3 -gt $len) { break }
    $i = 0
    while ($i + $k * 3 -le $len) {
      $pat = $norm.Substring($i, $k)
      $count = 1
      while ($i + ($count + 1) * $k -le $len -and $norm.Substring($i + $count * $k, $k) -ceq $pat) {
        $count++
      }
      if ($count -ge 3) {
        $repHits++
        if ($repSamples.Count -lt 5) { $repSamples += ("'{0}'x{1}" -f $pat, $count) }
        $i += $count * $k
      } else {
        $i++
      }
    }
  }
  if ($norm -match '(.)\1{5,}') {
    $repHits++
    if ($repSamples.Count -lt 5) { $repSamples += ("char'{0}'" -f $Matches[1]) }
  }
  $promptPatterns = @('Transcribe', 'speech segment', 'formatting', 'Only output', 'no newlines', 'write the digits', '文字起こし', '文字おこし', '出力してください')
  $echoMatches = @()
  foreach ($p in $promptPatterns) {
    if ($Text -match [regex]::Escape($p)) { $echoMatches += $p }
  }
  [pscustomobject]@{
    char_len    = $Text.Trim().Length
    rep_hits    = $repHits
    rep_sample  = ($repSamples -join ', ')
    prompt_echo = ($echoMatches.Count -gt 0)
    echo_detail = ($echoMatches -join ', ')
  }
}

function Get-Silences([string]$WavPath, [double]$Db, [double]$MinDur, [double]$LimitEnd = -1) {
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $out = & $ffmpeg -hide_banner -i $WavPath -af ("silencedetect=noise={0}dB:d={1}" -f $Db, $MinDur) -f null - 2>&1 | Out-String
  $ErrorActionPreference = $prevEap
  $dur = 0.0
  if ($out -match 'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)') {
    $dur = ([double]$Matches[1]) * 3600 + ([double]$Matches[2]) * 60 + ([double]$Matches[3])
  }
  $silences = @()
  $curStart = $null
  foreach ($line in ($out -split "`r?`n")) {
    if ($line -match 'silence_start:\s*([0-9]+(?:\.[0-9]+)?)') {
      $curStart = [double]$Matches[1]
    } elseif ($line -match 'silence_end:\s*([0-9]+(?:\.[0-9]+)?)' -and $null -ne $curStart) {
      $silences += [pscustomobject]@{ start = $curStart; end = [double]$Matches[1] }
      $curStart = $null
    }
  }
  if ($null -ne $curStart) {
    $endVal = if ($LimitEnd -gt 0) { $LimitEnd } else { $dur }
    $silences += [pscustomobject]@{ start = $curStart; end = $endVal }
  }
  [pscustomobject]@{ duration = $dur; silences = $silences }
}

function Split-LongSegment([string]$WindowWav, [double]$SegStart, [double]$SegEnd) {
  $len = $SegEnd - $SegStart
  if ($len -le $maxChunkSec) {
    return ,@([pscustomobject]@{ start = $SegStart; end = $SegEnd })
  }
  $subWav = Join-Path $WorkDir ("sub_{0}.wav" -f ([guid]::NewGuid().ToString('N').Substring(0, 6)))
  try {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $ffmpeg -hide_banner -loglevel error -y -i $WindowWav -ss $SegStart -to $SegEnd -c copy $subWav 2>$null
    $ErrorActionPreference = $prevEap
    $info = Get-Silences -WavPath $subWav -Db $noiseDb -MinDur 0.25 -LimitEnd $len
    $best = $null
    $bestScore = -1.0
    $mid = $len / 2.0
    foreach ($s in $info.silences) {
      $sMid = ($s.start + $s.end) / 2.0
      if ($sMid -lt 1.0 -or $sMid -gt ($len - 1.0)) { continue }
      $score = ($s.end - $s.start) * 2.0 - ([Math]::Abs($sMid - $mid) / [Math]::Max(1.0, $len))
      if ($score -gt $bestScore) { $bestScore = $score; $best = $s }
    }
    if ($null -ne $best) {
      $splitPt = $SegStart + (($best.start + $best.end) / 2.0)
      $leftEnd = [Math]::Min($splitPt, $SegStart + $best.start + 0.15)
      $rightStart = [Math]::Max($splitPt, $SegStart + $best.end - 0.15)
      if ($leftEnd -le $SegStart + 0.5 -or $rightStart -ge $SegEnd - 0.5) {
        $leftEnd = $SegStart + $mid; $rightStart = $SegStart + $mid
      }
    } else {
      $leftEnd = $SegStart + $mid; $rightStart = $SegStart + $mid
    }
  } finally {
    Remove-Item -Force -ErrorAction SilentlyContinue $subWav
  }
  $res = @()
  $res += Split-LongSegment -WindowWav $WindowWav -SegStart $SegStart -SegEnd $leftEnd
  $res += Split-LongSegment -WindowWav $WindowWav -SegStart $rightStart -SegEnd $SegEnd
  return ,$res
}

# 1. 対象区間を順デコード抽出 (webm シーク誤差回避)
$windowWav = Join-Path $WorkDir 'window.wav'
$endSec = $StartSec + $DurationSec
$af = "atrim=start=${StartSec}:end=${endSec},asetpts=PTS-STARTPTS"
& $ffmpeg -hide_banner -loglevel error -y -i $InputFile -t $endSec -vn -af $af -ar 16000 -ac 1 -c:a pcm_s16le $windowWav
if ($LASTEXITCODE -ne 0) { throw "ffmpeg window extraction failed (exit=$LASTEXITCODE)" }

# 2. 無音区切り分割
$info = Get-Silences -WavPath $windowWav -Db $noiseDb -MinDur $minSilence
$dur = $info.duration
if ($dur -le 0.0) { throw 'Extracted audio duration is 0.' }

$rawSpeech = @()
$cursor = 0.0
foreach ($s in ($info.silences | Sort-Object start)) {
  if ($s.start -gt $cursor) { $rawSpeech += [pscustomobject]@{ start = $cursor; end = [Math]::Min($s.start, $dur) } }
  if ($s.end -gt $cursor) { $cursor = $s.end }
}
if ($cursor -lt $dur) { $rawSpeech += [pscustomobject]@{ start = $cursor; end = $dur } }

$padded = @()
foreach ($seg in $rawSpeech) {
  if (($seg.end - $seg.start) -lt $minSpeechSec) { continue }
  $padded += [pscustomobject]@{ start = [Math]::Max(0.0, $seg.start - $padSec); end = [Math]::Min($dur, $seg.end + $padSec) }
}

$merged = @()
foreach ($seg in $padded) {
  if ($merged.Count -eq 0) {
    $merged += [pscustomobject]@{ start = $seg.start; end = $seg.end }
  } else {
    $last = $merged[$merged.Count - 1]
    if (($seg.start - $last.end) -le $mergeGapSec -and ($seg.end - $last.start) -le $maxChunkSec) {
      $last.end = $seg.end
    } else {
      $merged += [pscustomobject]@{ start = $seg.start; end = $seg.end }
    }
  }
}

$finalSegs = @()
foreach ($seg in $merged) {
  foreach ($x in (Split-LongSegment -WindowWav $windowWav -SegStart $seg.start -SegEnd $seg.end)) {
    if (($x.end - $x.start) -ge $minSpeechSec) { $finalSegs += $x }
  }
}

# 3. 逐次文字起こし & 品質検査
$log = Join-Path $WorkDir 'llama-cli.log'
$texts = @()
$totalRep = 0
$totalEcho = 0
$repChunks = 0
$totalSec = 0.0
$idx = 0

foreach ($seg in $finalSegs) {
  $segDur = $seg.end - $seg.start
  $wav = Join-Path $WorkDir ("s{0:D3}.wav" -f $idx)
  $out = Join-Path $WorkDir ("s{0:D3}.out" -f $idx)
  $sStr = $seg.start.ToString('0.000', [System.Globalization.CultureInfo]::InvariantCulture)
  $eStr = $seg.end.ToString('0.000', [System.Globalization.CultureInfo]::InvariantCulture)
  & $ffmpeg -hide_banner -loglevel error -y -i $windowWav -ss $sStr -to $eStr -c:a pcm_s16le $wav
  if ($LASTEXITCODE -ne 0) { throw "ffmpeg segment slice failed for s$idx (exit=$LASTEXITCODE)" }

  $nPred = [Math]::Min($maxPredictCap, [Math]::Max($maxPredictMin, [int][Math]::Ceiling($segDur * $maxPredictPerSec)))
  $cliArgs = @(
    '-m', $model,
    '--mmproj', $mmproj,
    '-c', $ctxSize,
    '-n', "$nPred",
    '-rea', 'off',
    '-st',
    '--simple-io',
    '--temp', $temp,
    '--dry-multiplier', $dryMultiplier,
    '--dry-base', $dryBase,
    '--dry-allowed-length', $dryAllowedLen,
    '--dry-penalty-last-n', $dryPenaltyLastN,
    '--repeat-penalty', $repeatPenalty,
    '--repeat-last-n', $repeatLastN,
    '--audio', $wav,
    '-p', $prompt,
    '-o', $out
  )
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  & $llama @cliArgs *>> $log
  $ec = $LASTEXITCODE
  $ErrorActionPreference = $prevEap
  $sw.Stop()
  if ($ec -ne 0) { throw "llama-cli failed for s$idx (exit=$ec). See $log" }

  $body = Extract-AssistantBody $out
  $q = Test-TranscriptQuality $body
  $elapsed = [Math]::Round($sw.Elapsed.TotalSeconds, 1)
  $totalSec += $elapsed
  $totalRep += $q.rep_hits
  if ($q.rep_hits -gt 0) { $repChunks++ }
  if ($q.prompt_echo) { $totalEcho++ }
  Write-Host ("[s{0:D3}] {1:N2}s-{2:N2}s ({3:N2}s, n={4}) -> {5:N1}s len={6} rep={7} echo={8}" -f $idx, ($StartSec + $seg.start), ($StartSec + $seg.end), $segDur, $nPred, $elapsed, $q.char_len, $q.rep_hits, $q.prompt_echo)
  if ($q.rep_hits -gt 0) { Write-Warning ("Repetition detected in s{0:D3}: {1}" -f $idx, $q.rep_sample) }
  if ($q.prompt_echo) { Write-Warning ("Prompt echo detected in s{0:D3}: {1}" -f $idx, $q.echo_detail) }
  if ($body -ne '') { $texts += $body }
  $idx++
}

# 4. UTF-8 (BOM なし) 保存 (recording-to-md 規約により生文字起こし出力には AI マークを付けない)
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$outParent = Split-Path -Parent $OutFile
if (-not [string]::IsNullOrWhiteSpace($outParent)) { New-Item -ItemType Directory -Force -Path $outParent | Out-Null }
$content = ($texts -join "`n") + "`n"
[System.IO.File]::WriteAllText($OutFile, $content, $utf8NoBom)

# 中間ファイル掃除
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $WorkDir

if (-not [string]::IsNullOrWhiteSpace($MetricsJson)) {
  $mParent = Split-Path -Parent $MetricsJson
  if (-not [string]::IsNullOrWhiteSpace($mParent)) { New-Item -ItemType Directory -Force -Path $mParent | Out-Null }
  $metrics = [pscustomobject]@{
    chunks      = $finalSegs.Count
    total_s     = [Math]::Round($totalSec, 1)
    char_len    = $content.Trim().Length
    total_rep   = $totalRep
    rep_chunks  = $repChunks
    echo_chunks = $totalEcho
    out_file    = $OutFile
    exit        = 0
  }
  [System.IO.File]::WriteAllText($MetricsJson, ($metrics | ConvertTo-Json -Depth 3), $utf8NoBom)
}

Write-Host ("SAVED: {0} | chunks={1} total_s={2:N1} total_rep={3} rep_chunks={4} echo_chunks={5}" -f $OutFile, $finalSegs.Count, $totalSec, $totalRep, $repChunks, $totalEcho)
