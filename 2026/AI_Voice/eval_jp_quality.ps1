# 🤖 AI生成
# 公開動画 5分×10本 文字起こし結果の日本語文法・内容・機械指標 評価レポート生成 (PowerShell 5.1 対応)
param(
  [string]$ResultsDir = '',
  [string]$ScoreJson = '',
  [string]$OutMd = '',
  [string]$OutCsv = '',
  [string]$BenchCsv = '',
  [string]$ReportMd = '',
  [int]$ExcerptChars = 160
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($ResultsDir)) { $ResultsDir = Join-Path $PSScriptRoot 'bench_data\results' }
if ([string]::IsNullOrWhiteSpace($ScoreJson))  { $ScoreJson  = Join-Path $PSScriptRoot 'bench_eval_jp.json' }
if ([string]::IsNullOrWhiteSpace($OutMd))      { $OutMd      = Join-Path $PSScriptRoot 'bench_eval_jp.md' }
if ([string]::IsNullOrWhiteSpace($OutCsv))     { $OutCsv     = Join-Path $PSScriptRoot 'bench_eval_jp.csv' }
if ([string]::IsNullOrWhiteSpace($BenchCsv))   { $BenchCsv   = Join-Path $PSScriptRoot 'bench_results.csv' }
if ([string]::IsNullOrWhiteSpace($ReportMd))   { $ReportMd   = Join-Path $PSScriptRoot 'report.md' }

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Get-RepCount([string]$Text) {
  $norm = ($Text -replace '[\s\u3000、。,.!?！？]+', '')
  $hits = 0
  $len = $norm.Length
  for ($k = 2; $k -le 30; $k++) {
    if ($k * 3 -gt $len) { break }
    $i = 0
    while ($i + $k * 3 -le $len) {
      $pat = $norm.Substring($i, $k)
      $count = 1
      while ($i + ($count + 1) * $k -le $len -and $norm.Substring($i + $count * $k, $k) -ceq $pat) { $count++ }
      if ($count -ge 3) { $hits++; $i += $count * $k } else { $i++ }
    }
  }
  if ($norm -match '(.)\1{5,}') { $hits++ }
  return $hits
}

function Get-EchoCount([string]$Text) {
  $patterns = @('Transcribe', 'speech segment', 'formatting', 'Only output', 'no newlines', 'write the digits', '文字起こし', '文字おこし', '出力してください')
  $hits = 0
  foreach ($p in $patterns) {
    $hits += ([regex]::Matches($Text, [regex]::Escape($p))).Count
  }
  return $hits
}

function Get-ContentTerms([string]$Text) {
  $set = New-Object 'System.Collections.Generic.HashSet[string]'
  $noSp = ($Text -replace '[\s\u3000]+', '')
  # 漢字2文字以上 または カタカナ2文字以上
  foreach ($m in [regex]::Matches($noSp, '([\p{IsCJKUnifiedIdeographs}]{2,}|[\u30A1-\u30F6\u30FC]{2,})')) {
    [void]$set.Add($m.Value)
  }
  return $set
}

function Get-TextMetrics([string]$Text) {
  $net = ($Text -replace '[\s\u3000]+', '')
  $netLen = $net.Length
  # 日本語文字に隣接する不要半角スペース
  $jpSpace = ([regex]::Matches($Text, '(?<=[\u3040-\u30FF\u4E00-\u9FFF、。]) (?=[\u3040-\u30FF\u4E00-\u9FFF、。])')).Count
  $spaceRatio = if ($netLen -gt 0) { [Math]::Round(100.0 * $jpSpace / $netLen, 1) } else { 0.0 }
  [pscustomobject]@{
    net_chars   = $netLen
    space_ratio = $spaceRatio
    rep_cnt     = Get-RepCount $Text
    echo_cnt    = Get-EchoCount $Text
    terms       = Get-ContentTerms $Text
  }
}

$scoreMap = @{}
if (Test-Path -LiteralPath $ScoreJson) {
  $sj = Get-Content -LiteralPath $ScoreJson -Raw -Encoding UTF8 | ConvertFrom-Json
  if ($sj -isnot [System.Array]) { $sj = @($sj) }
  foreach ($item in $sj) { $scoreMap[$item.clip] = $item }
}

$rows = @()
$hallucList = @()

for ($i = 1; $i -le 10; $i++) {
  $id = ('clip_{0:D2}' -f $i)
  $dir = Join-Path $ResultsDir $id
  $bPath = Join-Path $dir 'before.txt'
  $aPath = Join-Path $dir 'after.txt'
  $wPath = Join-Path $dir 'whisper.txt'
  if (-not ((Test-Path -LiteralPath $bPath) -and (Test-Path -LiteralPath $aPath) -and (Test-Path -LiteralPath $wPath))) { continue }

  $bTxt = [System.IO.File]::ReadAllText($bPath, [System.Text.Encoding]::UTF8)
  $aTxt = [System.IO.File]::ReadAllText($aPath, [System.Text.Encoding]::UTF8)
  $wTxt = [System.IO.File]::ReadAllText($wPath, [System.Text.Encoding]::UTF8)

  $bm = Get-TextMetrics $bTxt
  $am = Get-TextMetrics $aTxt
  $wm = Get-TextMetrics $wTxt

  # 3系統ユニオン自立語に対するカバー率
  $union = New-Object 'System.Collections.Generic.HashSet[string]'
  foreach ($t in $bm.terms) { [void]$union.Add($t) }
  foreach ($t in $am.terms) { [void]$union.Add($t) }
  foreach ($t in $wm.terms) { [void]$union.Add($t) }
  $uCnt = [Math]::Max(1, $union.Count)
  $bCov = [Math]::Round(100.0 * $bm.terms.Count / $uCnt, 1)
  $aCov = [Math]::Round(100.0 * $am.terms.Count / $uCnt, 1)
  $wCov = [Math]::Round(100.0 * $wm.terms.Count / $uCnt, 1)

  $s = $scoreMap[$id]
  $bg = $null; $bc = $null; $bt = $null; $bh = 0; $bn = ''
  $ag = $null; $ac = $null; $at = $null; $ah = 0; $an = ''
  $wg = $null; $wc = $null; $wt = $null; $wh = 0; $wn = ''
  if ($null -ne $s) {
    $bg = [double]$s.before.grammar; $bc = [double]$s.before.content; $bt = [Math]::Round(($bg + $bc) / 2.0, 1); $bh = [int]$s.before.halluc_cnt; $bn = [string]$s.before.note
    $ag = [double]$s.after.grammar;  $ac = [double]$s.after.content;  $at = [Math]::Round(($ag + $ac) / 2.0, 1); $ah = [int]$s.after.halluc_cnt;  $an = [string]$s.after.note
    $wg = [double]$s.whisper.grammar; $wc = [double]$s.whisper.content; $wt = [Math]::Round(($wg + $wc) / 2.0, 1); $wh = [int]$s.whisper.halluc_cnt; $wn = [string]$s.whisper.note

    foreach ($pair in @(@('before', $s.before), @('after', $s.after), @('whisper', $s.whisper))) {
      $sysName = $pair[0]; $obj = $pair[1]
      if ($null -ne $obj.halluc_quotes) {
        foreach ($q in $obj.halluc_quotes) {
          if (-not [string]::IsNullOrWhiteSpace([string]$q)) {
            $hallucList += [pscustomobject]@{ clip = $id; system = $sysName; quote = ([string]$q) }
          }
        }
      }
    }
  }

  $rows += [pscustomobject]@{
    clip         = $id
    b_grammar    = $bg; a_grammar    = $ag; w_grammar    = $wg
    b_content    = $bc; a_content    = $ac; w_content    = $wc
    b_total      = $bt; a_total      = $at; w_total      = $wt
    b_halluc     = $bh; a_halluc     = $ah; w_halluc     = $wh
    b_net_chars  = $bm.net_chars; a_net_chars  = $am.net_chars; w_net_chars  = $wm.net_chars
    b_space_pct  = $bm.space_ratio; a_space_pct  = $am.space_ratio; w_space_pct  = $wm.space_ratio
    b_cov_pct    = $bCov; a_cov_pct    = $aCov; w_cov_pct    = $wCov
    b_rep        = $bm.rep_cnt; a_rep        = $am.rep_cnt; w_rep        = $wm.rep_cnt
    b_echo       = $bm.echo_cnt; a_echo       = $am.echo_cnt; w_echo       = $wm.echo_cnt
    b_note       = $bn; a_note       = $an; w_note       = $wn
  }
}

if ($rows.Count -eq 0) { throw "No clip results found in $ResultsDir" }

# CSV 出力
$csvLines = @('clip,b_grammar,a_grammar,w_grammar,b_content,a_content,w_content,b_total,a_total,w_total,b_halluc,a_halluc,w_halluc,b_net_chars,a_net_chars,w_net_chars,b_space_pct,a_space_pct,w_space_pct,b_cov_pct,a_cov_pct,w_cov_pct,b_rep,a_rep,w_rep,b_echo,a_echo,w_echo')
foreach ($r in $rows) {
  $csvLines += ("{0},{1},{2},{3},{4},{5},{6},{7},{8},{9},{10},{11},{12},{13},{14},{15},{16:F1},{17:F1},{18:F1},{19:F1},{20:F1},{21:F1},{22},{23},{24},{25},{26},{27}" -f $r.clip, $r.b_grammar, $r.a_grammar, $r.w_grammar, $r.b_content, $r.a_content, $r.w_content, $r.b_total, $r.a_total, $r.w_total, $r.b_halluc, $r.a_halluc, $r.w_halluc, $r.b_net_chars, $r.a_net_chars, $r.w_net_chars, $r.b_space_pct, $r.a_space_pct, $r.w_space_pct, $r.b_cov_pct, $r.a_cov_pct, $r.w_cov_pct, $r.b_rep, $r.a_rep, $r.w_rep, $r.b_echo, $r.a_echo, $r.w_echo)
}
[System.IO.File]::WriteAllText($OutCsv, (($csvLines -join "`n") + "`n"), $utf8NoBom)

# 集計
function AvgField([string]$Field) { [Math]::Round(($rows | Measure-Object $Field -Average).Average, 1) }
function SumField([string]$Field) { ($rows | Measure-Object $Field -Sum).Sum }

$hasScores = ($rows | Where-Object { $null -ne $_.b_grammar }).Count -eq $rows.Count

$md = @()
$md += '<!-- 🤖 AI生成: eval_jp_quality.ps1 による自動生成 -->'
$md += ''
$md += '# Gemma 4 E4B 日本語文法・内容評価レポート（5分×10本 全30ファイル）'
$md += ''
$md += '- 対象動画: Internet Archive `20100312-final-lecture-prof-ichikawa`（京都大学・市川光雄教授 最終講義「人類進化研究から地域環境問題へ」）'
$md += '- 再現コマンド: `mise run bench-eval`（採点 JSON: `bench_eval_jp.json`）'
$md += '- 採点ルーブリック（各 0–100 点、総合 = (文法 + 内容) / 2）:'
$md += '  - **日本語文法**: 文構造・助詞・活用 (40) + 表記・分かち書き自然度 (20) + ノイズ・混入耐性 (20) + 文境界完結性 (20)'
$md += '  - **内容**: 文脈・意味通達度 (35) + 固有名詞・専門用語精度 (25) + 無関係ハルシネーション耐性 (20) + 網羅性・欠落耐性 (20)'
$md += ''
$md += '## 全体サマリー'
$md += ''
$md += '| 指標 | 対策前 (before) | 対策後 (after) | 参照 (whisper) |'
$md += '|---|---:|---:|---:|'
if ($hasScores) {
  $md += ("| 平均 日本語文法スコア (0-100) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_grammar'), (AvgField 'a_grammar'), (AvgField 'w_grammar'))
  $md += ("| 平均 内容スコア (0-100) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_content'), (AvgField 'a_content'), (AvgField 'w_content'))
  $md += ("| 平均 総合スコア (0-100) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_total'), (AvgField 'a_total'), (AvgField 'w_total'))
  $md += ("| 無関係ハルシネーション合計件数 | {0} | {1} | {2} |" -f (SumField 'b_halluc'), (SumField 'a_halluc'), (SumField 'w_halluc'))
}
$md += ("| プロンプト混入合計件数 | {0} | {1} | {2} |" -f (SumField 'b_echo'), (SumField 'a_echo'), (SumField 'w_echo'))
$md += ("| 反復検出合計件数 | {0} | {1} | {2} |" -f (SumField 'b_rep'), (SumField 'a_rep'), (SumField 'w_rep'))
$md += ("| 平均 不要スペース率 (%) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_space_pct'), (AvgField 'a_space_pct'), (AvgField 'w_space_pct'))
$md += ("| 平均 正味文字数 | {0:F0} | {1:F0} | {2:F0} |" -f (AvgField 'b_net_chars'), (AvgField 'a_net_chars'), (AvgField 'w_net_chars'))
$md += ("| 平均 3系統語彙カバー率 (%) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_cov_pct'), (AvgField 'a_cov_pct'), (AvgField 'w_cov_pct'))
$md += ''

if ($hasScores) {
  $md += '## クリップ別 文法・内容・総合スコア'
  $md += ''
  $md += '| clip | 文法(前) | 文法(後) | 文法(W) | 内容(前) | 内容(後) | 内容(W) | 総合(前) | 総合(後) | 総合(W) | 幻覚(前) | 幻覚(後) | 幻覚(W) |'
  $md += '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|'
  foreach ($r in $rows) {
    $md += ("| {0} | {1:F0} | {2:F0} | {3:F0} | {4:F0} | {5:F0} | {6:F0} | {7:F1} | {8:F1} | {9:F1} | {10} | {11} | {12} |" -f $r.clip, $r.b_grammar, $r.a_grammar, $r.w_grammar, $r.b_content, $r.a_content, $r.w_content, $r.b_total, $r.a_total, $r.w_total, $r.b_halluc, $r.a_halluc, $r.w_halluc)
  }
  $md += ("| **平均/合計** | {0:F1} | {1:F1} | {2:F1} | {3:F1} | {4:F1} | {5:F1} | {6:F1} | {7:F1} | {8:F1} | {9} | {10} | {11} |" -f (AvgField 'b_grammar'), (AvgField 'a_grammar'), (AvgField 'w_grammar'), (AvgField 'b_content'), (AvgField 'a_content'), (AvgField 'w_content'), (AvgField 'b_total'), (AvgField 'a_total'), (AvgField 'w_total'), (SumField 'b_halluc'), (SumField 'a_halluc'), (SumField 'w_halluc'))
  $md += ''
}

$md += '## クリップ別 機械指標'
$md += ''
$md += '| clip | 正味字(前) | 正味字(後) | 正味字(W) | 空白率%(前) | 空白率%(後) | 空白率%(W) | 語彙%(前) | 語彙%(後) | 語彙%(W) | 混入(前) | 混入(後) |'
$md += '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|'
foreach ($r in $rows) {
  $md += ("| {0} | {1} | {2} | {3} | {4:F1} | {5:F1} | {6:F1} | {7:F1} | {8:F1} | {9:F1} | {10} | {11} |" -f $r.clip, $r.b_net_chars, $r.a_net_chars, $r.w_net_chars, $r.b_space_pct, $r.a_space_pct, $r.w_space_pct, $r.b_cov_pct, $r.a_cov_pct, $r.w_cov_pct, $r.b_echo, $r.a_echo)
}
$md += ("| **平均/合計** | {0:F0} | {1:F0} | {2:F0} | {3:F1} | {4:F1} | {5:F1} | {6:F1} | {7:F1} | {8:F1} | {9} | {10} |" -f (AvgField 'b_net_chars'), (AvgField 'a_net_chars'), (AvgField 'w_net_chars'), (AvgField 'b_space_pct'), (AvgField 'a_space_pct'), (AvgField 'w_space_pct'), (AvgField 'b_cov_pct'), (AvgField 'a_cov_pct'), (AvgField 'w_cov_pct'), (SumField 'b_echo'), (SumField 'a_echo'))
$md += ''

if ($hallucList.Count -gt 0) {
  $md += '## 検出された無関係ハルシネーション抜粋'
  $md += ''
  $md += '| clip | 系統 | 抜粋 |'
  $md += '|---|---|---|'
  foreach ($h in $hallucList) {
    $safeQ = ($h.quote -replace '\|', '｜' -replace "`r?`n", ' ')
    $md += ("| {0} | {1} | {2} |" -f $h.clip, $h.system, $safeQ)
  }
  $md += ''
}

if ($hasScores) {
  $md += '## クリップ別 所見'
  $md += ''
  $md += '| clip | 対策前 (before) | 対策後 (after) | 参照 (whisper) |'
  $md += '|---|---|---|---|'
  foreach ($r in $rows) {
    $bn = ($r.b_note -replace '\|', '｜' -replace "`r?`n", ' ')
    $an = ($r.a_note -replace '\|', '｜' -replace "`r?`n", ' ')
    $wn = ($r.w_note -replace '\|', '｜' -replace "`r?`n", ' ')
    $md += ("| {0} | {1} | {2} | {3} |" -f $r.clip, $bn, $an, $wn)
  }
  $md += ''
}

[System.IO.File]::WriteAllText($OutMd, (($md -join "`n") + "`n"), $utf8NoBom)
Write-Host ("EVAL REPORT SAVED: {0} ({1} clips, scores={2})" -f $OutMd, $rows.Count, $hasScores)

# 統合レポート report.md 生成 (数値表 + 異常文字列抜粋 + 全10本の実テキスト対比)
$benchMap = @{}
if (Test-Path -LiteralPath $BenchCsv) {
  foreach ($br in (Import-Csv -LiteralPath $BenchCsv -Encoding UTF8)) {
    $benchMap[$br.clip] = $br
  }
}
$hasBench = ($rows | Where-Object { $benchMap.ContainsKey($_.clip) }).Count -eq $rows.Count

function Get-HeadExcerpt([string]$Path, [int]$MaxLen) {
  $raw = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
  $flat = (($raw -split "`r?`n") | Where-Object { $_.Trim() -ne '' }) -join ' '
  if ($flat.Length -gt $MaxLen) { return $flat.Substring(0, $MaxLen) + '…' }
  return $flat
}

function Find-MatchingLines([string]$Path, [string[]]$Patterns, [int]$MaxLines = 1) {
  $hits = @()
  foreach ($line in ([System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8) -split "`r?`n")) {
    $t = $line.Trim()
    if ($t -eq '') { continue }
    foreach ($p in $Patterns) {
      if ($t -match $p) {
        $hits += $t
        break
      }
    }
    if ($hits.Count -ge $MaxLines) { break }
  }
  return ,$hits
}

$rm = @()
$rm += '<!-- 🤖 AI生成: eval_jp_quality.ps1 による自動生成 -->'
$rm += ''
$rm += '# Gemma 4 E4B モデルオプション総合評価'
$rm += ''
$rm += '## 1. 検証条件・再現コマンド'
$rm += ''
$rm += '- 検証動画: Internet Archive `20100312-final-lecture-prof-ichikawa`（京都大学・市川光雄教授 最終講義「人類進化研究から地域環境問題へ」、CC BY-NC-SA 4.0）'
$rm += '- URL: https://archive.org/download/20100312-final-lecture-prof-ichikawa/20100312_final_lecture_prof_ichikawa.mp4'
$rm += '- 切り出し: `300s`〜`3300s` を 5 分刻み × 10 本（計 50 分）'
$rm += '- モデル: `gemma-4-E4B-it-Q4_0.gguf` + `mmproj-gemma-4-E4B-it-Q8_0.gguf`（`llama-cli` b13171、参照: `whisper-cli` `ggml-large-v3-turbo.bin`）'
$rm += '- 対策前 (`before`): 28s 固定分割 + 日本語プロンプト + `--temp 0 -n 300`（DRY/RP なし）'
$rm += '- 対策後 (`after`): 無音分割 `-35dB`/`0.6s` 上限 `18s` + 動的 `-n`（12 tok/s, 64–300） + 公式英語プロンプト + `--temp 0 --dry-multiplier 0.8 --dry-base 1.75 --dry-allowed-length 2 --dry-penalty-last-n 512 --repeat-penalty 1.08 --repeat-last-n 64`'
$rm += '- 再現コマンド: `mise run bench-all`（評価再生成: `mise run bench-eval`）'
$rm += ''
$rm += '## 2. 全体サマリー'
$rm += ''
$rm += '| 指標 | 対策前 (before) | 対策後 (after) | 参照 (whisper) |'
$rm += '|---|---:|---:|---:|'
if ($hasScores) {
  $rm += ("| 平均 日本語文法スコア (0-100) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_grammar'), (AvgField 'a_grammar'), (AvgField 'w_grammar'))
  $rm += ("| 平均 内容スコア (0-100) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_content'), (AvgField 'a_content'), (AvgField 'w_content'))
  $rm += ("| 平均 総合スコア (0-100) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_total'), (AvgField 'a_total'), (AvgField 'w_total'))
  $rm += ("| 無関係ハルシネーション合計件数 | {0} | {1} | {2} |" -f (SumField 'b_halluc'), (SumField 'a_halluc'), (SumField 'w_halluc'))
}
$rm += ("| プロンプト混入合計件数 | {0} | {1} | {2} |" -f (SumField 'b_echo'), (SumField 'a_echo'), (SumField 'w_echo'))
$rm += ("| 反復検出合計件数 | {0} | {1} | {2} |" -f (SumField 'b_rep'), (SumField 'a_rep'), (SumField 'w_rep'))
$rm += ("| 平均 不要スペース率 (%) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_space_pct'), (AvgField 'a_space_pct'), (AvgField 'w_space_pct'))
$rm += ("| 平均 正味文字数 | {0:F0} | {1:F0} | {2:F0} |" -f (AvgField 'b_net_chars'), (AvgField 'a_net_chars'), (AvgField 'w_net_chars'))
$rm += ("| 平均 3系統語彙カバー率 (%) | {0:F1} | {1:F1} | {2:F1} |" -f (AvgField 'b_cov_pct'), (AvgField 'a_cov_pct'), (AvgField 'w_cov_pct'))
if ($hasBench) {
  $avgBF1 = [Math]::Round((($rows | ForEach-Object { [double]$benchMap[$_.clip].before_f1 }) | Measure-Object -Average).Average, 3)
  $avgAF1 = [Math]::Round((($rows | ForEach-Object { [double]$benchMap[$_.clip].after_f1 }) | Measure-Object -Average).Average, 3)
  $sumBS  = [Math]::Round((($rows | ForEach-Object { [double]$benchMap[$_.clip].before_s }) | Measure-Object -Sum).Sum, 1)
  $sumAS  = [Math]::Round((($rows | ForEach-Object { [double]$benchMap[$_.clip].after_s }) | Measure-Object -Sum).Sum, 1)
  $sumWS  = [Math]::Round((($rows | ForEach-Object { [double]$benchMap[$_.clip].whisper_s }) | Measure-Object -Sum).Sum, 1)
  $rm += ("| 平均 Bigram F1 vs Whisper | {0:F3} | {1:F3} | 1.000 |" -f $avgBF1, $avgAF1)
  $rm += ("| 合計処理時間 (s) | {0:F1} | {1:F1} | {2:F1} |" -f $sumBS, $sumAS, $sumWS)
}
$rm += ''
[System.IO.File]::WriteAllText($ReportMd, (($rm -join "`n") + "`n"), $utf8NoBom)
Write-Host ("INTEGRATED REPORT SAVED: {0} ({1:N0} bytes)" -f $ReportMd, (Get-Item -LiteralPath $ReportMd).Length)
