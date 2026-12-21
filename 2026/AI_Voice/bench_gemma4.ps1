# 🤖 AI生成
# Gemma 4 音声文字起こし 対策前後ベンチマーク (公開動画 5分×10本、完全ローカル・再現可能・途中再開対応)
param(
  [ValidateSet('fetch', 'cut', 'run', 'report', 'all')]
  [string]$Action = 'all'
)

$ErrorActionPreference = 'Stop'

function Get-EnvOrDefault([string]$Name, [string]$Default) {
  $val = [Environment]::GetEnvironmentVariable($Name)
  if ([string]::IsNullOrWhiteSpace($val)) { return $Default }
  return $val.Trim()
}

$videoUrl    = Get-EnvOrDefault 'BENCH_VIDEO_URL' 'https://archive.org/download/20100312-final-lecture-prof-ichikawa/20100312_final_lecture_prof_ichikawa.mp4'
$videoId     = Get-EnvOrDefault 'BENCH_VIDEO_ID' '20100312-final-lecture-prof-ichikawa'
$clipStart0  = [int](Get-EnvOrDefault 'BENCH_CLIP_START' '300')
$clipSec     = [int](Get-EnvOrDefault 'BENCH_CLIP_SEC' '300')
$clipCount   = [int](Get-EnvOrDefault 'BENCH_CLIP_COUNT' '10')
$modelDir    = Get-EnvOrDefault 'GEMMA_MODEL_DIR' 'C:\Users\kyoya\projs\samples\2026\Gemma\gemma4\models'
$modelFile   = Get-EnvOrDefault 'GEMMA_MODEL_FILE' 'gemma-4-E4B-it-Q4_0.gguf'
$mmprojFile  = Get-EnvOrDefault 'GEMMA_MMPROJ_FILE' 'mmproj-gemma-4-E4B-it-Q8_0.gguf'
$whisperFile = Get-EnvOrDefault 'BENCH_WHISPER_FILE' 'ggml-large-v3-turbo.bin'
$ctxSize     = Get-EnvOrDefault 'GEMMA_CTX' '8192'

$benchRoot  = Join-Path $PSScriptRoot 'bench_data'
$sourceMp4  = Join-Path $benchRoot 'source.mp4'
$clipsDir   = Join-Path $benchRoot 'clips'
$resultsDir = Join-Path $benchRoot 'results'
$manifest   = Join-Path $clipsDir 'manifest.json'
$reportMd   = Join-Path $PSScriptRoot 'bench_report.md'
$reportCsv  = Join-Path $PSScriptRoot 'bench_results.csv'
$transcribe = Join-Path $PSScriptRoot 'transcribe_gemma4.ps1'

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Resolve-FfmpegBin {
  $dir = Join-Path (mise where 'conda:ffmpeg').Trim() 'Library\bin'
  [pscustomobject]@{
    ffmpeg  = Join-Path $dir 'ffmpeg.exe'
    ffprobe = Join-Path $dir 'ffprobe.exe'
  }
}

function Resolve-LlamaExe {
  Join-Path (mise where 'github:ggml-org/llama.cpp').Trim() 'llama-cli.exe'
}

function Resolve-WhisperExe {
  Join-Path (mise where 'github:ggml-org/whisper.cpp').Trim() 'whisper-cli.exe'
}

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
        $i += $count * $k
      } else {
        $i++
      }
    }
  }
  if ($norm -match '(.)\1{5,}') { $repHits++ }
  $promptPatterns = @('Transcribe', 'speech segment', 'formatting', 'Only output', 'no newlines', 'write the digits', '文字起こし', '文字おこし', '出力してください')
  $echo = $false
  foreach ($p in $promptPatterns) {
    if ($Text -match [regex]::Escape($p)) { $echo = $true; break }
  }
  [pscustomobject]@{
    char_len    = $Text.Trim().Length
    rep_hits    = $repHits
    prompt_echo = $echo
  }
}

function Get-BigramF1([string]$A, [string]$B) {
  $na = ($A -replace '[\s\u3000、。,.!?！？]+', '')
  $nb = ($B -replace '[\s\u3000、。,.!?！？]+', '')
  if ($na.Length -lt 2 -or $nb.Length -lt 2) { return 0.0 }
  $sa = New-Object 'System.Collections.Generic.HashSet[string]'
  $sb = New-Object 'System.Collections.Generic.HashSet[string]'
  for ($i = 0; $i -lt $na.Length - 1; $i++) { [void]$sa.Add($na.Substring($i, 2)) }
  for ($i = 0; $i -lt $nb.Length - 1; $i++) { [void]$sb.Add($nb.Substring($i, 2)) }
  $inter = 0
  foreach ($x in $sa) { if ($sb.Contains($x)) { $inter++ } }
  if (($sa.Count + $sb.Count) -eq 0) { return 0.0 }
  return [Math]::Round(2.0 * $inter / ($sa.Count + $sb.Count), 3)
}

function Set-SleepPrevent([bool]$Enable) {
  if (-not ('Win32.SleepUtil' -as [type])) {
    Add-Type -Namespace Win32 -Name SleepUtil -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Auto, SetLastError = true)]
public static extern uint SetThreadExecutionState(uint esFlags);
'@
  }
  $ES_CONTINUOUS = [System.Convert]::ToUInt32('80000000', 16)
  $ES_SYSTEM_REQUIRED = [uint32]1
  if ($Enable) {
    [void][Win32.SleepUtil]::SetThreadExecutionState($ES_CONTINUOUS -bor $ES_SYSTEM_REQUIRED)
  } else {
    [void][Win32.SleepUtil]::SetThreadExecutionState($ES_CONTINUOUS)
  }
}

function Invoke-Fetch {
  New-Item -ItemType Directory -Force -Path $benchRoot | Out-Null
  if (Test-Path -LiteralPath $sourceMp4) {
    $sz = (Get-Item -LiteralPath $sourceMp4).Length
    Write-Host ("FETCH SKIP (exists): {0} ({1:N0} bytes)" -f $sourceMp4, $sz)
    return
  }
  $part = "$sourceMp4.part"
  Write-Host ("FETCH: {0} -> {1}" -f $videoUrl, $sourceMp4)
  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  & curl.exe -L --fail --create-dirs -C - -o $part $videoUrl
  $ec = $LASTEXITCODE
  $ErrorActionPreference = $prevEap
  if ($ec -ne 0) { throw "curl.exe download failed (exit=$ec)" }
  Move-Item -Force -LiteralPath $part -Destination $sourceMp4
  Write-Host ("FETCH DONE: {0} ({1:N0} bytes)" -f $sourceMp4, (Get-Item -LiteralPath $sourceMp4).Length)
}

function Invoke-Cut {
  if (-not (Test-Path -LiteralPath $sourceMp4)) { throw "Source video not found: $sourceMp4. Run fetch first." }
  $bins = Resolve-FfmpegBin
  New-Item -ItemType Directory -Force -Path $clipsDir | Out-Null
  $items = @()
  for ($i = 1; $i -le $clipCount; $i++) {
    $id = ("clip_{0:D2}" -f $i)
    $start = $clipStart0 + ($i - 1) * $clipSec
    $end = $start + $clipSec
    $dst = Join-Path $clipsDir ("{0}.mp4" -f $id)
    if (-not (Test-Path -LiteralPath $dst)) {
      $prevEap = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      & $bins.ffmpeg -hide_banner -loglevel error -y -ss $start -i $sourceMp4 -t $clipSec -c copy -avoid_negative_ts make_zero $dst
      $ec = $LASTEXITCODE
      $ErrorActionPreference = $prevEap
      if ($ec -ne 0) { throw "ffmpeg cut failed for $id (exit=$ec)" }
    }
    $probe = & $bins.ffprobe -v error -show_entries format=duration:stream=codec_type,codec_name -of json $dst 2>&1 | Out-String
    $pj = $probe | ConvertFrom-Json
    $dur = [Math]::Round([double]$pj.format.duration, 2)
    $audioStream = $pj.streams | Where-Object { $_.codec_type -eq 'audio' } | Select-Object -First 1
    if (-not $audioStream) { throw "No audio stream in $id" }
    $items += [pscustomobject]@{
      id          = $id
      path        = $dst
      start_s     = $start
      end_s       = $end
      duration_s  = $dur
      audio_codec = $audioStream.codec_name
      size_bytes  = (Get-Item -LiteralPath $dst).Length
    }
    Write-Host ("CUT {0}: {1}s-{2}s -> dur={3}s audio={4} size={5:N0}" -f $id, $start, $end, $dur, $audioStream.codec_name, (Get-Item -LiteralPath $dst).Length)
  }
  [System.IO.File]::WriteAllText($manifest, ($items | ConvertTo-Json -Depth 4), $utf8NoBom)
  Write-Host ("MANIFEST SAVED: {0} ({1} clips)" -f $manifest, $items.Count)
}

function Invoke-Before([pscustomobject]$Clip, [string]$ClipOutDir) {
  $jsonPath = Join-Path $ClipOutDir 'before.json'
  $txtPath  = Join-Path $ClipOutDir 'before.txt'
  if ((Test-Path -LiteralPath $jsonPath) -and (Test-Path -LiteralPath $txtPath)) {
    $j = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($j.exit -eq 0) {
      Write-Host ("  BEFORE SKIP (done): {0}" -f $Clip.id)
      return
    }
  }
  $bins = Resolve-FfmpegBin
  $llama = Resolve-LlamaExe
  $model = Join-Path $modelDir $modelFile
  $mmproj = Join-Path $modelDir $mmprojFile
  $promptJa = 'この音声を一字一句そのまま文字おこししてください。文字おこし結果のみを出力してください。'

  $tmp = Join-Path $env:TEMP ("ai_voice_bench_before_{0}_{1}" -f $Clip.id, ([guid]::NewGuid().ToString('N').Substring(0, 6)))
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  $log = Join-Path $tmp 'llama-cli.log'
  try {
    & $bins.ffmpeg -hide_banner -loglevel error -y -i $Clip.path -t $clipSec -vn -ar 16000 -ac 1 -c:a pcm_s16le -f segment -segment_time 28 (Join-Path $tmp 'c%03d.wav')
    if ($LASTEXITCODE -ne 0) { throw "before ffmpeg segment failed for $($Clip.id)" }
    $chunks = Get-ChildItem -LiteralPath $tmp -Filter 'c*.wav' | Sort-Object Name
    $texts = @()
    $totalSec = 0.0
    $totalRep = 0
    $repChunks = 0
    $echoChunks = 0
    foreach ($c in $chunks) {
      $out = $c.FullName -replace '\.wav$', '.out'
      $sw = [Diagnostics.Stopwatch]::StartNew()
      $prevEap = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'
      & $llama -m $model --mmproj $mmproj -c $ctxSize -n 300 --temp 0 -rea off -st --simple-io --audio $c.FullName -p $promptJa -o $out *>> $log
      $ec = $LASTEXITCODE
      $ErrorActionPreference = $prevEap
      $sw.Stop()
      if ($ec -ne 0) { throw "before llama-cli failed for $($Clip.id)/$($c.Name) (exit=$ec)" }
      $body = Extract-AssistantBody $out
      $q = Test-TranscriptQuality $body
      $totalSec += $sw.Elapsed.TotalSeconds
      $totalRep += $q.rep_hits
      if ($q.rep_hits -gt 0) { $repChunks++ }
      if ($q.prompt_echo) { $echoChunks++ }
      if ($body -ne '') { $texts += $body }
    }
    $content = ($texts -join "`n") + "`n"
    [System.IO.File]::WriteAllText($txtPath, $content, $utf8NoBom)
    $metrics = [pscustomobject]@{
      chunks      = $chunks.Count
      total_s     = [Math]::Round($totalSec, 1)
      char_len    = $content.Trim().Length
      total_rep   = $totalRep
      rep_chunks  = $repChunks
      echo_chunks = $echoChunks
      out_file    = $txtPath
      exit        = 0
    }
    [System.IO.File]::WriteAllText($jsonPath, ($metrics | ConvertTo-Json -Depth 3), $utf8NoBom)
    Write-Host ("  BEFORE DONE {0}: chunks={1} {2:N1}s len={3} rep={4} (ch={5}) echo_ch={6}" -f $Clip.id, $metrics.chunks, $metrics.total_s, $metrics.char_len, $metrics.total_rep, $metrics.rep_chunks, $metrics.echo_chunks)
  } finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmp
  }
}

function Invoke-After([pscustomobject]$Clip, [string]$ClipOutDir) {
  $jsonPath = Join-Path $ClipOutDir 'after.json'
  $txtPath  = Join-Path $ClipOutDir 'after.txt'
  if ((Test-Path -LiteralPath $jsonPath) -and (Test-Path -LiteralPath $txtPath)) {
    $j = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($j.exit -eq 0) {
      Write-Host ("  AFTER SKIP (done): {0}" -f $Clip.id)
      return
    }
  }
  & powershell -NoProfile -ExecutionPolicy Bypass -File $transcribe -InputFile $Clip.path -StartSec 0 -DurationSec $clipSec -OutFile $txtPath -MetricsJson $jsonPath
  if ($LASTEXITCODE -ne 0) { throw "after transcribe_gemma4.ps1 failed for $($Clip.id) (exit=$LASTEXITCODE)" }
  $j = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
  Write-Host ("  AFTER DONE {0}: chunks={1} {2:N1}s len={3} rep={4} (ch={5}) echo_ch={6}" -f $Clip.id, $j.chunks, $j.total_s, $j.char_len, $j.total_rep, $j.rep_chunks, $j.echo_chunks)
}

function Invoke-Whisper([pscustomobject]$Clip, [string]$ClipOutDir) {
  $jsonPath = Join-Path $ClipOutDir 'whisper.json'
  $txtPath  = Join-Path $ClipOutDir 'whisper.txt'
  if ((Test-Path -LiteralPath $jsonPath) -and (Test-Path -LiteralPath $txtPath)) {
    $j = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($j.exit -eq 0) {
      Write-Host ("  WHISPER SKIP (done): {0}" -f $Clip.id)
      return
    }
  }
  $bins = Resolve-FfmpegBin
  $whisper = Resolve-WhisperExe
  $wmodel = Join-Path $modelDir $whisperFile
  $tmp = Join-Path $env:TEMP ("ai_voice_bench_w_{0}_{1}" -f $Clip.id, ([guid]::NewGuid().ToString('N').Substring(0, 6)))
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  try {
    $wav = Join-Path $tmp 'in.wav'
    $prefix = Join-Path $tmp 'out'
    & $bins.ffmpeg -hide_banner -loglevel error -y -i $Clip.path -t $clipSec -vn -ar 16000 -ac 1 -c:a pcm_s16le $wav
    if ($LASTEXITCODE -ne 0) { throw "whisper ffmpeg extract failed for $($Clip.id)" }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $whisper -m $wmodel -l ja -nt -np -otxt -of $prefix -f $wav 2>$null | Out-Null
    $ec = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    $sw.Stop()
    if ($ec -ne 0) { throw "whisper-cli failed for $($Clip.id) (exit=$ec)" }
    $wtxt = "$prefix.txt"
    $content = ([System.IO.File]::ReadAllText($wtxt, [System.Text.Encoding]::UTF8)).Trim() + "`n"
    [System.IO.File]::WriteAllText($txtPath, $content, $utf8NoBom)
    $metrics = [pscustomobject]@{
      total_s  = [Math]::Round($sw.Elapsed.TotalSeconds, 1)
      char_len = $content.Trim().Length
      out_file = $txtPath
      exit     = 0
    }
    [System.IO.File]::WriteAllText($jsonPath, ($metrics | ConvertTo-Json -Depth 3), $utf8NoBom)
    Write-Host ("  WHISPER DONE {0}: {1:N1}s len={2}" -f $Clip.id, $metrics.total_s, $metrics.char_len)
  } finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $tmp
  }
}

function Invoke-Report {
  if (-not (Test-Path -LiteralPath $manifest)) { throw "Manifest not found: $manifest" }
  $clips = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
  if ($clips -isnot [System.Array]) { $clips = @($clips) }

  $rows = @()
  foreach ($c in $clips) {
    $dir = Join-Path $resultsDir $c.id
    $bj = Join-Path $dir 'before.json'; $bt = Join-Path $dir 'before.txt'
    $aj = Join-Path $dir 'after.json';  $at = Join-Path $dir 'after.txt'
    $wj = Join-Path $dir 'whisper.json'; $wt = Join-Path $dir 'whisper.txt'
    if (-not ((Test-Path $bj) -and (Test-Path $aj) -and (Test-Path $wj))) { continue }

    $b = Get-Content -LiteralPath $bj -Raw -Encoding UTF8 | ConvertFrom-Json
    $a = Get-Content -LiteralPath $aj -Raw -Encoding UTF8 | ConvertFrom-Json
    $w = Get-Content -LiteralPath $wj -Raw -Encoding UTF8 | ConvertFrom-Json
    $bText = [System.IO.File]::ReadAllText($bt, [System.Text.Encoding]::UTF8)
    $aText = [System.IO.File]::ReadAllText($at, [System.Text.Encoding]::UTF8)
    $wText = [System.IO.File]::ReadAllText($wt, [System.Text.Encoding]::UTF8)

    $bF1 = Get-BigramF1 $bText $wText
    $aF1 = Get-BigramF1 $aText $wText

    $rows += [pscustomobject]@{
      clip            = $c.id
      range_s         = ("{0}-{1}" -f $c.start_s, $c.end_s)
      dur_s           = $c.duration_s
      before_s        = $b.total_s
      after_s         = $a.total_s
      whisper_s       = $w.total_s
      before_chunks   = $b.chunks
      after_chunks    = $a.chunks
      before_rep      = $b.total_rep
      before_rep_ch   = $b.rep_chunks
      after_rep       = $a.total_rep
      after_rep_ch    = $a.rep_chunks
      before_echo_ch  = $b.echo_chunks
      after_echo_ch   = $a.echo_chunks
      before_len      = $b.char_len
      after_len       = $a.char_len
      whisper_len     = $w.char_len
      before_f1       = $bF1
      after_f1        = $aF1
    }
  }

  if ($rows.Count -eq 0) {
    Write-Host 'REPORT: no completed clips yet.'
    return
  }

  # CSV 出力
  $csvLines = @('clip,range_s,dur_s,before_s,after_s,whisper_s,before_chunks,after_chunks,before_rep,before_rep_ch,after_rep,after_rep_ch,before_echo_ch,after_echo_ch,before_len,after_len,whisper_len,before_f1,after_f1')
  foreach ($r in $rows) {
    $csvLines += ("{0},{1},{2},{3},{4},{5},{6},{7},{8},{9},{10},{11},{12},{13},{14},{15},{16},{17:N3},{18:N3}" -f $r.clip, $r.range_s, $r.dur_s, $r.before_s, $r.after_s, $r.whisper_s, $r.before_chunks, $r.after_chunks, $r.before_rep, $r.before_rep_ch, $r.after_rep, $r.after_rep_ch, $r.before_echo_ch, $r.after_echo_ch, $r.before_len, $r.after_len, $r.whisper_len, $r.before_f1, $r.after_f1)
  }
  [System.IO.File]::WriteAllText($reportCsv, (($csvLines -join "`n") + "`n"), $utf8NoBom)

  # 合計 / 平均
  $n = $rows.Count
  $sumBeforeS    = [Math]::Round(($rows | Measure-Object before_s -Sum).Sum, 1)
  $sumAfterS     = [Math]::Round(($rows | Measure-Object after_s -Sum).Sum, 1)
  $sumWhisperS   = [Math]::Round(($rows | Measure-Object whisper_s -Sum).Sum, 1)
  $sumBeforeCh   = ($rows | Measure-Object before_chunks -Sum).Sum
  $sumAfterCh    = ($rows | Measure-Object after_chunks -Sum).Sum
  $sumBeforeRep  = ($rows | Measure-Object before_rep -Sum).Sum
  $sumBeforeRepC = ($rows | Measure-Object before_rep_ch -Sum).Sum
  $sumAfterRep   = ($rows | Measure-Object after_rep -Sum).Sum
  $sumAfterRepC  = ($rows | Measure-Object after_rep_ch -Sum).Sum
  $sumBeforeEcho = ($rows | Measure-Object before_echo_ch -Sum).Sum
  $sumAfterEcho  = ($rows | Measure-Object after_echo_ch -Sum).Sum
  $avgBeforeF1   = [Math]::Round(($rows | Measure-Object before_f1 -Average).Average, 3)
  $avgAfterF1    = [Math]::Round(($rows | Measure-Object after_f1 -Average).Average, 3)
  $avgBeforeLen  = [Math]::Round(($rows | Measure-Object before_len -Average).Average, 0)
  $avgAfterLen   = [Math]::Round(($rows | Measure-Object after_len -Average).Average, 0)
  $avgWhisperLen = [Math]::Round(($rows | Measure-Object whisper_len -Average).Average, 0)

  $md = @()
  $md += '<!-- 🤖 AI生成: bench_gemma4.ps1 report による自動生成 -->'
  $md += ''
  $md += '# Gemma 4 E4B 音声文字起こし 対策前後ベンチマーク比較'
  $md += ''
  $md += "- 検証動画: Internet Archive ``$videoId`` (CC BY-NC-SA 4.0)"
  $md += "- URL: $videoUrl"
  $md += "- 切り出し: ${clipStart0}s から ${clipSec}s 刻み × $n 本完了 / $clipCount 本"
  $md += "- モデル: ``$modelFile`` + ``$mmprojFile`` (``llama-cli`` b13171, 参照: ``whisper-cli`` ``$whisperFile``)"
  $md += "- 対策前 (``before``): 28s 固定分割 + 日本語プロンプト + ``--temp 0 -n 300`` (DRY/RP なし)"
  $md += "- 対策後 (``after``): ``transcribe_gemma4.ps1`` (無音分割 -35dB/0.6s 上限18s + 動的 ``-n`` + 公式英語プロンプト + ``--temp 0 --dry-multiplier 0.8 --dry-base 1.75 --dry-allowed-length 2 --dry-penalty-last-n 512 --repeat-penalty 1.08 --repeat-last-n 64``)"
  $md += '- 再現コマンド: `mise run bench-all` (個別: `bench-fetch` / `bench-cut` / `bench-run` / `bench-report`)'
  $md += ''
  $md += '## 全体サマリー'
  $md += ''
  $md += '| 指標 | 対策前 (before) | 対策後 (after) | 参照 (whisper) |'
  $md += '|---|---:|---:|---:|'
  $md += ("| 合計チャンク数 | {0} | {1} | - |" -f $sumBeforeCh, $sumAfterCh)
  $md += ("| 反復回数 (合計) | {0} | {1} | - |" -f $sumBeforeRep, $sumAfterRep)
  $md += ("| 反復チャンク数 | {0} | {1} | - |" -f $sumBeforeRepC, $sumAfterRepC)
  $md += ("| プロンプト混入チャンク数 | {0} | {1} | - |" -f $sumBeforeEcho, $sumAfterEcho)
  $md += ("| 平均 Bigram F1 | {0:F3} | {1:F3} | 1.000 |" -f $avgBeforeF1, $avgAfterF1)
  $md += ("| 平均出力文字数 | {0} | {1} | {2} |" -f $avgBeforeLen, $avgAfterLen, $avgWhisperLen)
  $md += ("| 合計処理時間 (s) | {0:F1} | {1:F1} | {2:F1} |" -f $sumBeforeS, $sumAfterS, $sumWhisperS)
  $md += ''
  $md += '## クリップ別詳細'
  $md += ''
  $md += '| clip | 区間(s) | ch(前) | ch(後) | 反復(前) | 反復(後) | 反復ch(前) | 反復ch(後) | 混入ch(前) | 混入ch(後) | F1(前) | F1(後) | 文字数(前) | 文字数(後) | 文字数(W) | 秒(前) | 秒(後) | 秒(W) |'
  $md += '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|'
  foreach ($r in $rows) {
    $md += ("| {0} | {1} | {2} | {3} | {4} | {5} | {6} | {7} | {8} | {9} | {10:F3} | {11:F3} | {12} | {13} | {14} | {15:F1} | {16:F1} | {17:F1} |" -f $r.clip, $r.range_s, $r.before_chunks, $r.after_chunks, $r.before_rep, $r.after_rep, $r.before_rep_ch, $r.after_rep_ch, $r.before_echo_ch, $r.after_echo_ch, $r.before_f1, $r.after_f1, $r.before_len, $r.after_len, $r.whisper_len, $r.before_s, $r.after_s, $r.whisper_s)
  }
  $md += ("| **合計/平均** | {0}本 | {1} | {2} | {3} | {4} | {5} | {6} | {7} | {8} | {9:F3} | {10:F3} | {11} | {12} | {13} | {14:F1} | {15:F1} | {16:F1} |" -f $n, $sumBeforeCh, $sumAfterCh, $sumBeforeRep, $sumAfterRep, $sumBeforeRepC, $sumAfterRepC, $sumBeforeEcho, $sumAfterEcho, $avgBeforeF1, $avgAfterF1, $avgBeforeLen, $avgAfterLen, $avgWhisperLen, $sumBeforeS, $sumAfterS, $sumWhisperS)
  $md += ''
  [System.IO.File]::WriteAllText($reportMd, ($md -join "`n"), $utf8NoBom)
  Write-Host ("REPORT SAVED: {0} ({1} clips) | before_rep={2}->{3} echo={4}->{5} avg_f1={6:N3}->{7:N3}" -f $reportMd, $n, $sumBeforeRep, $sumAfterRep, $sumBeforeEcho, $sumAfterEcho, $avgBeforeF1, $avgAfterF1)
}

function Invoke-Run {
  if (-not (Test-Path -LiteralPath $manifest)) { throw "Manifest not found: $manifest. Run cut first." }
  $clips = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
  if ($clips -isnot [System.Array]) { $clips = @($clips) }
  New-Item -ItemType Directory -Force -Path $resultsDir | Out-Null

  Set-SleepPrevent $true
  try {
    foreach ($c in $clips) {
      Write-Host ("=== RUN {0} ({1}s-{2}s) ===" -f $c.id, $c.start_s, $c.end_s)
      $clipOutDir = Join-Path $resultsDir $c.id
      New-Item -ItemType Directory -Force -Path $clipOutDir | Out-Null
      Invoke-Before -Clip $c -ClipOutDir $clipOutDir
      Invoke-After  -Clip $c -ClipOutDir $clipOutDir
      Invoke-Whisper -Clip $c -ClipOutDir $clipOutDir
      Invoke-Report
    }
  } finally {
    Set-SleepPrevent $false
  }
}

switch ($Action) {
  'fetch'  { Invoke-Fetch }
  'cut'    { Invoke-Cut }
  'run'    { Invoke-Run }
  'report' { Invoke-Report }
  'all'    { Invoke-Fetch; Invoke-Cut; Invoke-Run; Invoke-Report }
}
