# 🤖 AI 生成: 公式カードリストの詳細ページ (保存済みの HTML) から、カード 1 種 1 ファイルの .qnt を作る
# 使い方 (pwsh):
#   cardgen.ps1 -DetailDir <dir> -OutDir <RuleEngine1>\rules\bs\cards -Fetched <取得日 yyyy-MM-dd> [-SymbolsFile <symbols.txt>]
#   DetailDir: カードごとのディレクトリ <カード番号>\page.html
#     (https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=<番号>&card_no2=<番号> を保存したもの)
#   SymbolsFile: 「<カード番号> <シンボルの Quint の式 (無ければ -)>」を 1 行ずつ。公式ページにシンボルの欄が無いので、
#     公式のカード画像の右下を見て書く (省略時はこのスクリプトと同じ場所の symbols.txt)
# 項目の対応と効果の分類の決め方は <RuleEngine1>\rules\bs\deck.qnt の先頭の注記
param([string]$DetailDir, [string]$OutDir, [string]$Fetched, [string]$SymbolsFile = (Join-Path $PSScriptRoot 'symbols.txt'))

$ErrorActionPreference = 'Stop'
$mark = [char]::ConvertFromUtf32(0x1F916)

$symbols = @{}
foreach ($line in [IO.File]::ReadAllLines($SymbolsFile, [Text.Encoding]::UTF8)) {
  $x = $line.Trim()
  if ($x -eq '' -or $x.StartsWith('#')) { continue }
  $k = $x.IndexOf(' ')
  if ($k -lt 0) { throw "symbols の行が読めない: $x" }
  $v = $x.Substring($k + 1).Trim()
  $symbols[$x.Substring(0, $k)] = $(if ($v -eq '-') { '' } else { $v })
}
$colorOf = @{ 'red' = 'Red'; 'purple' = 'Purple'; 'green' = 'Green'; 'white' = 'White'; 'yellow' = 'Yellow'; 'blue' = 'Blue' }
$colorJa = @{ '赤' = 'Red'; '紫' = 'Purple'; '緑' = 'Green'; '白' = 'White'; '黄' = 'Yellow'; '青' = 'Blue' }
$typeOf = @{ 'スピリット' = 'Spirit'; 'ネクサス' = 'Nexus'; 'マジック' = 'Magic'; 'アルティメット' = 'Ultimate'; 'ブレイヴ' = 'Brave' }
$rarityOf = @{ 'C' = 'RarityC'; 'R' = 'RarityR'; 'M' = 'RarityM'; 'X' = 'RarityX'; 'XX' = 'RarityXX' }
$timingOf = @{ '召喚時' = 'OnSummon'; 'アタック時' = 'OnAttack'; 'アタック中' = 'WhileAttacking'; 'ブロック時' = 'OnBlock'
  'ブロック中' = 'WhileBlocking'; '配置時' = 'OnDeploy'; '破壊時' = 'OnDestroyed'; '相手による破壊時' = 'OnDestroyedByOpponent' }

function Plain([string]$html) {
  $x = [regex]::Replace($html, "<img[^>]*ico_soulcore\.png[^>]*>", '（ソウルコア）')
  if ($x -match '<img') { throw "未対応の画像: $x" }
  $x = [regex]::Replace($x, '<[^>]+>', '')
  return ([System.Net.WebUtility]::HtmlDecode($x) -replace '\s+', ' ').Trim()
}
function Field([string]$html, [string]$term) {
  $m = [regex]::Match($html, '(?s)<dt class="detailColListTerm">' + [regex]::Escape($term) + '</dt>(.*?)</dl>')
  if (-not $m.Success) { throw "項目なし: $term" }
  return $m.Groups[1].Value
}
function Q([string]$s) { return '"' + $s.Replace('\', '\\').Replace('"', '\"') + '"' }

foreach ($dir in Get-ChildItem $DetailDir -Directory | Sort-Object Name) {
  $no = $dir.Name
  $h = [IO.File]::ReadAllText((Join-Path $dir.FullName 'page.html'), [Text.Encoding]::UTF8)
  if (([regex]::Matches($h, '<section class="detailCol"')).Count -ne 1) { throw "$no : 面が 1 つではない" }
  $m = [regex]::Match($h, '<p class="cardNum">\s*([^<\s]+)\s*<span class="cardRarity">([^<]*)</span>')
  if ($m.Groups[1].Value -ne $no) { throw "$no : カード番号が違う" }
  $rarityText = $m.Groups[2].Value.Trim()
  $name = Plain ([regex]::Match($h, '(?s)<h2 class="cardName">(.*?)</h2>').Groups[1].Value)
  $category = Plain (Field $h 'カテゴリー')
  if (-not $typeOf.ContainsKey($category)) { throw "$no : カテゴリー $category" }
  $colors = @([regex]::Matches((Field $h '属性'), 'attributeItem ([a-z]+)') | ForEach-Object { $colorOf[$_.Groups[1].Value] })
  $cost = [int](Plain (Field $h 'コスト'))
  $reductions = @([regex]::Matches((Field $h '軽減コスト'), 'ico_([a-z]+)\.png') | ForEach-Object { 'Reduce(' + $colorOf[$_.Groups[1].Value] + ')' })
  $families = @((Plain (Field $h '系統')) -split '・' | Where-Object { $_ -ne '' -and $_ -ne '-' })
  $block = Plain (Field $h 'ブロックアイコン')
  $work = Plain (Field $h '作品アイコン'); if ($work -eq '-') { $work = '' }

  # Lv・Lv コスト・BP。Lv コストにソウルコアのアイコンがあれば《真界放》 [S 12-2-1-1-1]
  $levels = @(); $shinkaiho = $false
  foreach ($b in [regex]::Matches((Field $h 'BP/コア'), '(?s)<div class="bpCoreItem[^"]*">(.*?)</div>')) {
    $x = $b.Groups[1].Value
    $lv = [int][regex]::Match($x, 'alt="LV(\d+)"').Groups[1].Value
    $bp = [int](Plain ([regex]::Match($x, '(?s)<span class="bpCoreVal">(.*?)</span>').Groups[1].Value))
    $core = [regex]::Match($x, '(?s)<span class="bpCoreLevel">(.*?)</span>').Groups[1].Value
    if ($core -match 'ico_soulcore') { if ($lv -ne 2) { throw "$no : Lv2 以外に真界放" }; $shinkaiho = $true }
    $coreNum = [int][regex]::Match((Plain ([regex]::Replace($core, '<img[^>]*>', ''))), '^\d+').Value
    $levels += "{ lv: $lv, cost: $coreNum, bp: Bp($bp) }"
  }

  # 能力・効果。段落 1 つが、効果 1 つ または 共通効果 1 つ
  $commons = @(); $effects = @()
  foreach ($p in [regex]::Matches((Field $h '能力・効果'), '(?s)<p class="text">(.*?)</p>')) {
    $parts = @($p.Groups[1].Value -split '<br\s*/?>' | ForEach-Object { Plain $_ } | Where-Object { $_ -ne '' })
    $first = $parts[0]
    if ($first -eq '《継召》') { $commons += 'Keisho'; continue }
    $sm = [regex]::Match($first, '^《ソウルマジック：(.)》$')
    if ($sm.Success) { $commons += 'SoulMagic([Sym(' + $colorJa[$sm.Groups[1].Value] + ')])'; continue }
    $lvs = @(); $timings = @(); $keywords = @(); $kind = ''; $isShin = $false
    $rest = ($parts -join '')
    $rest = $rest.Replace('［', '[').Replace('］', ']')
    $lm = [regex]::Match($rest, '^\[Lv(\d)(?:-(\d))?\]')
    if ($lm.Success) {
      $from = [int]$lm.Groups[1].Value; $to = if ($lm.Groups[2].Success) { [int]$lm.Groups[2].Value } else { $from }
      $lvs = @($from..$to); $rest = $rest.Substring($lm.Length)
    }
    while ($true) {
      if ($rest.StartsWith('《真界放》')) { $isShin = $true; $rest = $rest.Substring(5); continue }
      $km = [regex]::Match($rest, '^【([^】：]+)(?:：([^】]*))?】')
      if ($km.Success) { $keywords += '{ name: ' + (Q $km.Groups[1].Value) + ', param: ' + (Q $km.Groups[2].Value) + ' }'; $rest = $rest.Substring($km.Length); continue }
      $tm = [regex]::Match($rest, '^『([^』]+)』')
      if ($tm.Success) {
        $t = $tm.Groups[1].Value
        $timings += $(if ($timingOf.ContainsKey($t)) { $timingOf[$t] } else { 'OtherTiming(' + (Q $t) + ')' })
        $rest = $rest.Substring($tm.Length); continue
      }
      $dm = [regex]::Match($rest, '^\[(メイン|フラッシュ)\]')
      if ($dm.Success) { $timings += $(if ($dm.Groups[1].Value -eq 'メイン') { 'MainTiming' } else { 'FlashTiming' }); $kind = 'Declared'; $rest = $rest.Substring($dm.Length); continue }
      break
    }
    if ($rest -match '^[\[【『《]') { throw "$no : 未対応の記法: $rest" }
    # 効果の分類 [S 9-1]: [メイン][フラッシュ] は宣言型 (9-1-7-1)。時の指定 (〜時、ステップ) か「〜時」の条件があれば誘発型
    # (9-1-5-2、12-2-1-8-2)。それ以外は常在型 (9-1-4)
    if ($kind -eq '') {
      $timed = @($timings | Where-Object { $_ -in 'OnSummon', 'OnAttack', 'OnBlock', 'OnDeploy', 'OnDestroyed', 'OnDestroyedByOpponent' -or $_ -like 'OtherTiming*' }).Count -gt 0
      $kind = if ($timed -or $rest -match '時、') { 'Triggered' } else { 'Continuous' }
    }
    $f = @('...blankEffect')
    if ($lvs.Count) { $f += 'levels: [' + ($lvs -join ', ') + ']' }
    $f += "kind: $kind"
    if ($timings.Count) { $f += 'timings: [' + ($timings -join ', ') + ']' }
    if ($keywords.Count) { $f += 'keywords: [' + ($keywords -join ', ') + ']' }
    if ($isShin) { $f += 'shinkaiho: true' }
    $effects += '        { ' + ($f -join ', ') + ",`n          text: " + (Q $rest) + ' }'
  }
  if ($shinkaiho) { $commons += 'Shinkaiho' }

  $rarity = if ($rarityOf.ContainsKey($rarityText)) { $rarityOf[$rarityText] } else { 'OtherRarity(' + (Q $rarityText) + ')' }
  $bm = [regex]::Match($block, '^<([A-Za-z]+)>$'); $bn = [regex]::Match($block, '^<(\d+)>$')
  $blockExpr = if ($bm.Success) { 'BlockLetter(' + (Q $bm.Groups[1].Value) + ')' } elseif ($bn.Success) { 'BlockNumber(' + $bn.Groups[1].Value + ')' } elseif ($block -in '', '-') { 'NoBlock' } else { throw "$no : ブロックアイコン $block" }
  if (-not $symbols.ContainsKey($no)) { throw "$no : シンボルの読み取りが無い" }
  $sym = $symbols[$no]
  $module = 'c_' + ($no -replace '[^A-Za-z0-9]', '_')
  $url = "https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=$no&card_no2=$no"

  $L = @()
  $L += "// $mark AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記"
  $L += "// 出典: $url ($Fetched 取得)"
  $L += "module $module {"
  $L += '  import bscard.* from "../card"'
  $L += ''
  $L += "  pure val card_$($no -replace '[^A-Za-z0-9]', '_'): Card = {"
  $L += '    ...blankCard,'
  $head = "    number: $(Q $no), block: $blockExpr, rarity: $rarity"
  if ($work -ne '') { $head += ", workIcon: $(Q $work)" }
  $L += $head + ','
  $L += '    face: {'
  $L += '      ...blankFace,'
  $L += "      name: $(Q $name), cost: $cost, reductions: [$($reductions -join ', ')], cardType: $($typeOf[$category]),"
  $L += "      illustration: $(Q "https://www.battlespirits.com/images/cardlist/$no.webp"),"
  $L += "      families: [$(($families | ForEach-Object { Q $_ }) -join ', ')],"
  if ($effects.Count) { $L += '      effects: ['; $L += ($effects -join ",`n"); $L += '      ],' }
  if ($commons.Count) { $L += "      commons: [$($commons -join ', ')]," }
  if ($levels.Count) { $L += "      levels: [$($levels -join ', ')]," }
  $L += "      symbols: [$sym], colors: [$($colors -join ', ')]"
  $L += '    }'
  $L += '  }'
  $L += '}'
  $out = Join-Path $OutDir "$no.qnt"
  [IO.File]::WriteAllText($out, (($L -join "`n") + "`n"), (New-Object Text.UTF8Encoding($false)))
  "$no -> $module  ($name / 効果 $($effects.Count) / 共通効果 $($commons.Count) / Lv $($levels.Count))"
}
