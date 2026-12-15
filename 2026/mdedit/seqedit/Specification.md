<!-- 🤖 AI 生成: seqedit_c.html のコードから作成した仕様書 (UI スタイルの仕様は対象外) -->
# シーケンス図エディタ 仕様書

## 概要

- 対象: `seqedit_c.html` (単一 HTML、外部ライブラリなし、vanilla JS)。`seqedit_d/e/f.html` は UI スタイルのみ異なる派生
- 機能: Mermaid / PlantUML のシーケンス図をテキストと図の双方向で編集。Markdown (.md) 内の `mermaid` / `plantuml` コードブロックの編集、記法の相互変換、.md / .mmd / .puml / 単体 .html 保存
- 起動: ブラウザでファイルを直接開く。URL に `?e` 付きで編集モード、無しで表示モード。`node launch-app.mjs [html]` で Chrome のアプリモード起動
- 対象外: 色・フォント・テーマ配色など UI スタイル
- 構成: 第1部 画面構成・構文解析 / 第2部 レイアウト・描画・選択・テキスト編集 / 第3部 図の操作・ドラッグ・色ピッカー / 第4部 メニュー・キー操作・ツールバー・ファイル入出力・記法変換・永続化・起動 / 付録
- 行番号 (L123 等) は `seqedit_c.html` の行

# 第1部 画面構成・URL パラメータ・構文解析

<!-- 🤖 AI 生成: seqedit_c.html 1–723 行の仕様 (HTML 構造 / URL フラグ / グローバル / パーサ) -->
## 1. 文書構造・DOM

### 1.1 head
- `<meta name="color-scheme" content="light dark">`、title「シーケンス図エディタ (C: コンパクト表示)」
- 外部依存なし。CSS / JS ともインライン

### 1.2 テーマ機構 (機能面のみ)
- 既定: `prefers-color-scheme` 追従
- `<html data-theme="light">` で常にライト、`data-theme="dark"` で常にダーク (CSS セレクタ `:root:not([data-theme="light"])` / `:root[data-theme="dark"]`)
- 1–723 行内に `data-theme` を設定するコードなし。グローバル `theme='auto'` は宣言のみ (参照箇所なし)。単体 HTML 保存時、複製 DOM から `data-theme` 属性を除去 (2731 行)

### 1.3 レイアウト
- `body`: 縦 flex (header → main)
- `main`: 横 flex。`.src` (幅 38%、最小 160px、ソース編集) / `#split` (5px、`col-resize`、ドラッグで幅変更) / `#stage` (残り幅、図表示、スクロール)
- 幅 ≤820px: `main` 縦並び、`.src` は幅 100%・高さ 40%
- エディタ行高 20px 固定 (`#src` `line-height:20px`、上 padding 8px、左 padding 52px)。行番号・エラー帯・ハイライトは 20px/行で位置計算 (定数 `LH=20`, `PAD=8`)
- 行番号領域 `#ln` 幅 44px、`pointer-events:none`
- `#src`: `white-space:pre`、`wrap="off"`、`spellcheck="false"`、`tab-size:2`

### 1.4 header 要素

| id / 要素 | 種別 | クラス | 役割 |
|---|---|---|---|
| `#cAuto` | checkbox (label「autonumber」) | 親 `.grp.edit-only` | autonumber 行の追加/削除 |
| `#bZm` | button「−」 | | 縮小 (図上 Ctrl+ホイールも可) |
| `#zv` | button「100%」 | | 倍率表示。クリックで 100% → 全体表示 → 元の倍率 |
| `#bZp` | button「＋」 | | 拡大 |
| `#bCompact` | button (SVG アイコン、`aria-pressed`) | | コンパクト表示切替 |
| `span.sp` | spacer (flex:1) | | 右寄せ用 |
| `#fn` | span | `edit-only` | ファイル名表示 |
| `#sBlk` | select (初期 `hidden`) | | .md 内の編集対象シーケンス図ブロック選択 |
| `#bEdit` | button (鉛筆 SVG) | `view-only-only` | 編集モード (?e 付与) へ遷移 |
| `#sLang` | select (`mermaid` / `plantuml`) | `edit-only` | 記法表示・相互変換 |
| `#bSample` | button「Demo」 | `edit-only` | サンプル (`SAMPLE`) 読込 |
| `#bOpen` | button「開く」 | `edit-only` | .md/.mmd/.puml を開く |
| `#bReload` | button「再読込」(初期 `hidden`) | `edit-only` | 再読込 (カーソル・選択・スクロール維持) |
| `#bSave` | button「保存 ▾」 | `edit-only` | 保存 (Ctrl+S) |
| `#bView` | button (目 SVG) | `edit-only` | 表示モード (?e なし) へ遷移 |
| `#file` | input[type=file] (hidden) | | accept=`.mmd,.md,.puml,.plantuml,.iuml,.txt` |

### 1.5 main 内要素

| id | 親 | 役割 |
|---|---|---|
| `#blkHl` | `.src` | 現在ブロック範囲の強調帯 (初期非表示) |
| `#errs` | `.src` | エラー行帯 (`.errl` + 右端メッセージ `span`) のコンテナ |
| `#ln` > `#lnI` | `.src` | 行番号 (1 行 = `div` 高 20px)。クラス `.e`=エラー行、`.s`=選択行、`.b`=ブロック行 |
| `#hl`, `#hl2` | `.src` | 行ハイライト帯 (高 20px、初期非表示) |
| `#src` | `.src` | textarea。ソース本体 (aria-label「Mermaid sequenceDiagram ソース」) |
| `#split` | main | 分割バー (`.on` でドラッグ中) |
| `#stage` | main | 図領域 (`position:relative`, padding 12px, overflow:auto) |
| `#stickyWrap` > `#stickyHdr` | `#stage` | スクロール時の上部アクター固定ヘッダー (`position:sticky; top:-12px`)。`.on` で表示 |
| `#stickyBody` | `#stickyHdr` | 固定ヘッダーの SVG 格納 |
| `#stickyWave` | `#stickyHdr` | 2 本波線セパレータ SVG (pattern `#stickyWavePat`、幅 24×高 13) |
| `#view` | `#stage` | 図 SVG 格納 (`user-select:none`, `touch-action:none`) |
| `#st` | body | トースト (`role=status`, `aria-live=polite`、`.on` で表示) |

### 1.6 CSS のみで定義される動的要素 (JS で生成)
`#dragPv` (ブロックドラッグ中プレビュー)、`#dropLine` (挿入位置破線)、`#menu` (コンテキストメニュー: `.row`, `.row.arr` 4 列矢印グリッド, `button.pin` ピン留め, `.row.dirsw` 向きスイッチ, `.sw` 色見本)、`#colPop` (カラーピッカー: `#cpSV`, `#cpSVK`, `#cpH`, `#cpAFill`, `#cpPv`, `#cpEye`, `.cp-nums`, `#cpFmt`, `.cp-txt`, `.cp-sws`)、`#pumlPop` (PlantUML 関連モーダル: `.pm-list`, `.pm-prev`)、`#editId` (ID 編集 input 幅 120px)、`#edit` (テキスト編集 textarea)、`#editCol`、`body.drop` (ファイルドロップ中)

## 2. URL パラメータ・モード

| フラグ | 判定 | 効果 |
|---|---|---|
| `e` | `URLSearchParams.has('e')` | 無し → `VIEW_MODE=true` (表示モード)。有り → 編集モード |
| `c` | `URLSearchParams.has('c')` | 有り → `compactLbl=true` (コンパクト表示) |
| ハッシュ `#src=<encodeURIComponent>` / `#z=<pack()>` | 3309 行で読込 | ソース受け渡し |

### 2.1 `setQueryFlag(u,k,on)`
- `searchParams.delete(k)`、on なら `set(k,'')`
- 返却 `u.href` から正規表現 `/([?&][ce])=(?=[&#]|$)/g` で `c=` / `e=` の `=` を除去 (`?e=` → `?e`)

### 2.2 表示モード (`VIEW_MODE`)
- `body.view-only` 付与、`#src.readOnly=true`
- 非表示: `.edit-only`, `.src`, `#split`, `header .sp`
- 表示: `.view-only-only` (`#bEdit`)
- header: `position:fixed; top:6px; right:20px`、透明・`pointer-events:none`。`.near` または `:focus-within` 時のみ表示/操作可
- `mousemove`: header 外接矩形からの距離 `hypot(dx,dy) ≤ NEAR_PX(60)` で `.near` 切替 (dx/dy は矩形外への距離、内側は 0)。`document` の `mouseleave` で `.near` 除去
- 図内 SVG 全要素 `cursor:default`
- 編集系イベント (クリック編集・右クリックメニュー・ドラッグ・ファイルドロップ等) は `VIEW_MODE` で早期 return (1615/1623/1661/2440/2447/2492/3199–3201/3249/3291 行)

### 2.3 モード遷移
- `#bEdit` クリック: `location.href = setQueryFlag(url,'e',true)` (ハッシュ維持)
- `#bView` クリック:
  1. `stopEdit(true)`, `closeColPop(true)`, `clearTimeout(saveT)`
  2. `EMBEDDED_DATA` 無し時: `localStorage['seqedit.src']=ta.value`、`localStorage['seqedit.doc']=JSON {pre,post,name,crlf,md,lang,idx,saved:savedSrc}` (例外無視)
  3. ハッシュ: `CompressionStream` 有 → `'#z='+await pack(ta.value)`、無/失敗 → `'#src='+encodeURIComponent(ta.value)`
  4. URL ハッシュ消去 → `setQueryFlag(u,'e',false)+h` へ遷移 (`?c` 維持)

### 2.4 コンパクト表示ボタン
- `syncCompactBtn()`: `aria-pressed=String(compactLbl)`、title を ON/OFF で切替
  - ON:「コンパクト表示 ON: 矢印のラベルを矢印の横に配置 (入らない場合のみ矢印の上)。クリックで通常表示」
  - OFF:「コンパクト表示: 矢印のラベルを矢印の横に配置し、行間を詰める」
- クリック: `compactLbl` 反転 → `history.replaceState(history.state,'',setQueryFlag(url,'c',compactLbl))` (例外無視) → 同期 → `model` 有なら `render()`

## 3. グローバル・定数 (1–723 行)

| 名前 | 値 / 内容 |
|---|---|
| `$` | `s=>document.querySelector(s)` |
| `ta, view, stage, hl, st, stickyHdr, stickyBody` | `#src, #view, #stage, #hl, #st, #stickyHdr, #stickyBody` |
| `VIEW_MODE` | const、§2 |
| `compactLbl` | let、§2 |
| `bCompact` | `#bCompact` |
| `FONT` | `'"Yu Gothic UI","Hiragino Sans",Meiryo,ui-sans-serif,system-ui,sans-serif'` (図テキスト計測用) |
| `LH` / `PAD` | `20` / `8` |
| `ctx` | 計測用 canvas 2D context、`font='13px '+FONT` |
| `SAMPLE` | デモ Markdown (§3.1) |
| `model` | `null` (パース結果) |
| `sel, pendingSel, pendingEdit, geo, editEl` | `null` |
| `zoom` | `1` |
| `theme` | `'auto'` (未使用) |
| `MSG, MSG_SP, PUML_MSG` | §5 |
| `ARROWS` | `['->>','-->>','->','-->','-x','--x','-)','--)','<<->>','<<-->>','<-','<--','<<-','<<--','(-','(--']` (16 種) |
| `REV_PAIR` | §4.3 |
| `PUML_TO_MMD_ARR` / `MMD_TO_PUML_ARR` | §4.4 |
| `MSG_END_HIT` / `SELF_END_HIT` / `NOTE_EDGE_HIT` | `18` / `12` / `10` (px、端ドラッグ判定幅) |

範囲外で定義され本範囲で参照: `curBlk` (1117 行、初期 null)、`doc` (2581 行、`{pre:'',post:'',name:'',handle:null,crlf:false,md:false,lang:'mermaid',orig:null,mtime:0,size:-1,lastPrompted:null}`)、`savedSrc`、`saveT` (3274 行)、`pack()` (3275 行)、`EMBEDDED_DATA` (3289 行、`#embedded-data` 要素の JSON、無/不正なら null)、`stopEdit`, `closeColPop`, `render`

### 3.1 SAMPLE
Markdown 文書 (行配列を `\n` 結合)。構成:
- `# シーケンス図エディタ 全機能デモ (Mermaid & PlantUML)` + 説明文
- `## 1. Mermaid シーケンス図` + ```` ```mermaid ```` ブロック: title (`<br/>` 含む)、autonumber、actor、box×2 (`rgba(...)` 色)、矢印 10 種 (`->`,`-->`,`->>`,`-->>`,自己`->>`,`-x`,`--x`,`-)`,`--)`,`<<->>`,`<<-->>`)、create/destroy、`+`/`-` 活性・ネスト・activate/deactivate、長文ラベル、Note 3 種、rect/alt/else/loop/opt/break/par/and/critical/option のネスト
- `## 2. PlantUML シーケンス図` + ```` ```plantuml ```` ブロック: `@startuml`〜`@enduml`、title (`\n`)、autonumber、`actor "..." as U`、`box "..." #RRGGBBAA` 〜 `end box`、`++`/`--` 活性、`create participant "..." as Pay`、destroy、note left of / over、`group #ECF3FEFF`、alt/loop/else、par/else
- 正確な本文は付録 A

## 4. 矢印モデル

### 4.1 `arrowStyle(a)` → `{bi,rev,dash,head}`
- `bi` = `a` が `<<` 始まりかつ `>>` 終わり
- `rev` = `!bi` かつ先頭 `<` または `(`
- `dash` = `a` に `--` を含む
- `head`: bi → `'F'`。rev → `(` 始まり `'O'` / `<<` 始まり `'F'` / それ以外 `''`。順方向 → 先頭 `-`/`--` 除去後 `>>`→`'F'`, `x`→`'X'`, `)`→`'O'`, その他 `''`
- head: `F`=塗り矢じり、`O`=開矢じり、`X`=✕、`''`=矢じり無し

| arrow | bi | rev | dash | head |
|---|---|---|---|---|
| `->>` | | | | F |
| `-->>` | | | ✓ | F |
| `->` | | | | (無) |
| `-->` | | | ✓ | (無) |
| `-x` | | | | X |
| `--x` | | | ✓ | X |
| `-)` | | | | O |
| `--)` | | | ✓ | O |
| `<<->>` | ✓ | | | F |
| `<<-->>` | ✓ | | ✓ | F |
| `<-` | | ✓ | | (無) |
| `<--` | | ✓ | ✓ | (無) |
| `<<-` | | ✓ | | F |
| `<<--` | | ✓ | ✓ | F |
| `(-` | | ✓ | | O |
| `(--` | | ✓ | ✓ | O |

### 4.2 `arrowIcon(a,self,dir)` (メニュー用 SVG)
- 共通: `fill=none stroke=currentColor stroke-width=1.5`、dash 時 `stroke-dasharray="6 4"`
- 矢じり `head(k,ex,ey,d)` (d=進行方向 ±1):
  - F: `M ex-10d,ey-4.5 L ex+.5d,ey L ex-10d,ey+4.5 z` 塗り (`data-head="F"`)
  - O: `M ex-9d,ey-4.5 L ex,ey L ex-9d,ey+4.5` (`data-head="O"`)
  - X: `ex±5, ey±5` の 2 斜線、stroke-width 1.6 (`data-head="X"`)
- 自己呼び出し (self): W=48,H=20, `d = rev?-1:1`, `lx = d>0?6:42`, y=5, sweep=`d>0?1:0`。生命線 `line x=lx` (stroke-width 1, opacity .45, `data-life`)、経路 `M lx y H lx+32d A4 4 0 0 sw lx+36d y+4 V y+6 A4 4 0 0 sw lx+32d y+10 H lx+2d` (`data-line`)、矢じり `(lx+2d, y+10, -d)`、bi なら始点 `(lx,y,-d)` に F
- 通常: W=48,H=14,y=7, `d=(rev?-1:1)*(dir<0?-1:1)`, `pad = head==='X'?8:1`, 始点 `tx = d>0?1:47`, 終点 `ex = d>0?48-pad:pad`。水平線 + 終点矢じり、bi なら始点に逆向き F

### 4.3 `REV_PAIR` (折返し左右反転用対応)
`->>`⇔`<<-`, `-->>`⇔`<<--`, `->`⇔`<-`, `-->`⇔`<--`, `-)`⇔`(-`, `--)`⇔`(--` (双方向で 12 エントリ)。`-x`,`--x`,`<<->>`,`<<-->>` は無し

### 4.4 Mermaid ⇔ PlantUML 矢印対応

| PlantUML (`PUML_TO_MMD_ARR` キー) | → Mermaid |
|---|---|
| `->` | `->>` |
| `-->` | `-->>` |
| `->>` | `-)` |
| `-->>` | `--)` |
| `->x` | `-x` |
| `-->x` | `--x` |
| `<->` | `<<->>` |
| `<-->` | `<<-->>` |
| `<-` | `<<-` |
| `<--` | `<<--` |
| `<<-` | `(-` |
| `<<--` | `(--` |

| Mermaid (`MMD_TO_PUML_ARR` キー) | → PlantUML |
|---|---|
| `->>`, `->` | `->` |
| `-->>`, `-->` | `-->` |
| `-x` | `->x` |
| `--x` | `-->x` |
| `-)` | `->>` |
| `--)` | `-->>` |
| `<<->>` | `<->` |
| `<<-->>` | `<-->` |
| `<-`, `<<-` | `<-` |
| `<--`, `<<--` | `<--` |
| `(-` | `<<-` |
| `(--` | `<<--` |

### 4.5 `arrowTip(a,self,pm)` ツールチップ文字列
形式: `` `${線種}・${kind}${use?`（${use}）`:''}${dirS}  記法: ${表記}` `` (記法の前は半角空白 2 個)
- 線種: dash `破線` / 他 `実線`
- kind: bi `双方向` / F `塗り矢印` / O `開矢印` / X `✕終端` / 他 `矢じり無し`
- use: bi → dash ? `双方向ストリーム` : `双方向同期`。F → `応答`/`同期呼出`。O → `非同期応答`/`非同期送信`。X → `エラー通知`/`失敗/破棄`。無 → 空 (前者 dash 時、後者 実線時)
- dirS: self → rev ? `・左折返し` : `・右折返し`。非 self → rev ? `・逆向き` : 空
- 表記: `pm` 真 → `MMD_TO_PUML_ARR[a]||a`、偽 → `a`

### 4.6 参加者種別
- `partKind(m,p)` = (`m.lang==='plantuml'` かつ `p.kw`) なら `p.kw`、そうでなければ `p.type==='actor'?'actor':'participant'`
- `partIcon(kind,ix,iy,ink)`: `<g class="pico" data-kind-ico=kind stroke=ink fill=none stroke-width=1.5 round>` 内に種別図形。対象 `actor`(頭円 r4.5+肩弧), `database`(円柱), `queue`(横円柱), `boundary`(縦棒+円), `control`(円+上矢じり), `entity`(円+下線), `collections`(重なり四角)。他種別は空文字 (座標は付録 B)

## 5. 言語判定

### 5.1 `detectLang(text)`
優先順:
1. `curBlk && curBlk.lang` → それ
2. `/^\s*@startuml\b/im` 一致 → `'plantuml'`
3. `/^\s*sequenceDiagram\b/im` 一致 → `'mermaid'`
4. `doc && doc.lang` → それ
5. `'mermaid'`

### 5.2 補助
- `curLang()`: `model.lang` があればそれ、無ければ `detectLang(curBlk ? curBlk.L.join('\n') : ta.value)`
- `isPuml()`: `curLang()==='plantuml'`

### 5.3 `pumlHexToRgba(c)`
- 空/偽 → `''`
- trim・先頭 `#` 除去
- `transparent` (大小無視) → `'transparent'`
- 8 桁 hex → `rgba(R, G, B, A)` (A = `Number((AA/255).toFixed(2))`)
- 6 桁 hex → `rgb(R, G, B)`
- その他 → `#` 除去後の文字列そのまま (3 桁 hex、色名も `#` 無しで返却)

## 6. 共通モデル構造 (`parse` / `parsePuml` 戻り値)

```
{ lang:'mermaid'|'plantuml', items:[], parts:[], boxes:[], errors:[],
  title:string, titleLine:number|null, byLine:{[line]:entry}, nLines:number }
```
- 行番号はすべて 0 始まり (`text.split('\n')` の index)。`nLines = L.length`

### 6.1 participant (`parts[]` 要素)
| フィールド | 内容 |
|---|---|
| `id` | 識別子 |
| `label` | 表示名 (初期 = id、`<br>` 等は `\n` 化済) |
| `type` | `'participant'` / `'actor'` |
| `idx` | 並び順 (最終ソート後に振り直し) |
| `line` | 最初に宣言 (`line` 引数付き `part()`) した行。未宣言は null |
| `topLine` | PlantUML のみ。非 create の宣言行 (最初のもの) |
| `kw` | PlantUML のみ。宣言キーワード小文字 (`participant`/`actor`/`boundary`/`control`/`entity`/`database`/`collections`/`queue`) |
| `box` | 所属 box の idx / null |
| `created` / `destroyed` | bool |

- `part(id,label,type,line)`: map に無ければ新規 (末尾追加)。label!=null で上書き、type 真値で上書き、line!=null かつ未設定なら `line` 設定 + `byLine[line]={k:'part',raw:p.label}`
- 参照のみ (メッセージ・Note 等) で登場した参加者も自動生成
- 終了時ソート: `(a.line ?? Infinity) - (b.line ?? Infinity) || a.idx - b.idx` → idx 振り直し (宣言行順、未宣言は出現順で末尾)

### 6.2 items[] (`k` 別)
| k | フィールド |
|---|---|
| `auto` | `line` |
| `create` | `p`, `line` |
| `destroy` | `p`, `line` |
| `note` | `pos` (`'left of'`/`'right of'`/`'over'`), `ps` (participant 配列), `raw`, `text`, `line` |
| `act` | `on` (activate=true), `p`, `line` |
| `bstart` | `type` (`loop`/`alt`/`opt`/`par`/`critical`/`break`/`rect`), `raw`, `text`, `line` |
| `bsep` | `type` (`else`/`and`/`option`), `raw`, `text`, `line` |
| `bend` | `line` |
| `msg` | `f`, `t` (participant), `arrow` (Mermaid 表記), `act` (`'+'`/`'-'`/`''`), `raw`, `text`, `line`、PlantUML の PUML_MSG 一致時のみ `pumlArr` (元表記) |

- `raw` = ソース上の文字列、`text` = 改行変換後の表示文字列

### 6.3 byLine エントリ
| k | raw |
|---|---|
| `title` | タイトル文字列 (Mermaid: そのまま / PlantUML: 引用符除去) |
| `part` | 宣言ラベル (§7.4 / §8.4) |
| `pbox` | box 引数 |
| `pboxend` | なし |
| `destroy` | なし |
| `note` | 本文 raw |
| `act` | なし |
| `block` | bstart/bsep の引数 |
| `end` | なし |
| `msg` | ラベル raw |

- `auto`, `create` 行 (Mermaid 宣言付き create を除く) は byLine 未登録の場合あり (create は `part()` の line 設定で `part` 登録)

### 6.4 boxes[] 要素
`{idx, color, title, raw, line, endLine, parts:[participant]}`

### 6.5 errors[] 要素
`{line, msg}`

## 7. Mermaid パーサ `parse(text, forceLang)`

- `lang = forceLang || detectLang(text)`。`'plantuml'` なら `parsePuml(text)` を返却
- 各行 `t = raw.trim()`。空行・`%%` 始まりはスキップ
- 改行変換 `br(s)`: `/<br\s*\/?>/gi` → `\n` (`\n` リテラルは変換なし)
- 判定は以下の順。最初に一致した規則のみ適用

### 7.1 行規則 (順序どおり)
| # | 正規表現 (`i` フラグ) | 処理 |
|---|---|---|
| 1 | `/^sequenceDiagram\b/` | 無視 |
| 2 | `/^title\s*:?\s*(.*)$/` | `title=br(m1)`, `titleLine=n`, byLine title (raw=m1)。複数行時は後勝ち |
| 3 | `/^autonumber\b/` | items `auto` (引数無視) |
| 4 | `/^box(?:\s+(.*))?$/` | box 開始 (§7.3)。box 中なら error「box の入れ子は非対応です」 |
| 5 | `/^create\s+(participant\|actor)\s+(\S+?)(?:\s+as\s+(.+))?$/` | `part(m2, m3?br(m3):null, m1小文字, n)`、`created=true`、items `create`。box 所属なし |
| 6 | `/^(participant\|actor)\s+(\S+?)(?:\s+as\s+(.+))?$/` | `part(...)`、box 中かつ未所属なら所属 |
| 7 | `/^destroy\s+(\S+)$/` | `part(m1)`, `destroyed=true`, items `destroy` |
| 8 | `/^note\s+(left of\|right of\|over)\s+([^:]+?)\s*:\s*(.*)$/` | `ps = m2.split(',').map(trim→part)`, `pos=m1小文字`, items `note` |
| 9 | `/^(activate\|deactivate)\s+(\S+)$/` | items `act` |
| 10 | `/^(loop\|alt\|opt\|par\|critical\|break\|rect)\b\s*(.*)$/` | depth++, bstack push, items `bstart` (raw=m2, text=br(m2)) |
| 11 | `/^(else\|and\|option)\b\s*(.*)$/` | §7.2 |
| 12 | `/^end$/` | depth>0 → depth--, pop, items `bend`, byLine end。depth=0 かつ box 中 → box 終了 (`endLine=n`, byLine pboxend)。それ以外 error「対応するブロックが無い end」 |
| 13 | `MSG` | §7.5 |
| — | 不一致 | error `'解釈できない行: '+t.slice(0,30)` |

- Note は `left of`/`right of`/`over` の単語間空白 1 個固定、コロン必須
- `group` キーワードは非対応 (解釈不能扱い)
- block 中の `end` はブロックを優先して閉じる (box 終了は depth=0 時のみ)

### 7.2 区切り (else/and/option)
- 要求ブロック: `else`→`alt`, `and`→`par`, `option`→`critical`
- 直近 (bstack 末尾) が要求種別でなければ error `` `${sep} は ${want} ブロック内でのみ使用できます` `` (item 追加なし)
- 一致時 items `bsep` (type=sep)

### 7.3 box 引数 `parseBox(s)`
- 空 → `{color:'',title:''}`
- `isCssCol(c)`: `transparent` (大小無視) 真。あるいは `#` 始まりでなく、数字のみでなく、`CSS.supports('color',c)` 真
  - 注意: `#rrggbb` 形式は色と判定されない (タイトル扱い)
- 関数形式 `/^([a-z-]+\s*\([^)]*\))(?:\s+(.*))?$/i` かつ色 → `{color:m1, title:br(m2||'')}`
- 先頭トークン `/^(\S+)(?:\s+(.*))?$/` が色 → `{color:m1, title:br(m2||'')}`、色でない → `{color:'', title:br(s)}`
- box オブジェクト: `{idx:boxes.length, color, title, raw:arg(trim), line:n, endLine:null, parts:[]}`, byLine `pbox`

### 7.4 participant 宣言の byLine.raw
- その行で初宣言 (`p.line===n`) の場合のみ: `as` 有 → `m3` (br 前の原文)、無 → `m2` (id)
- label: `as` 有 → `br(m3)`、無 → 既存ラベル維持 (新規は id)
- type: 宣言キーワード小文字で上書き

### 7.5 メッセージ `MSG`
```
/^(.+?)\s*(<<-->>|<<->>|<<--|<<-|-->>|->>|--x|-x|--\)|-\)|<--|<-|\(--|\(-|-->|->)\s*([+-]?)\s*([^\s:]+?)\s*(?::\s*(.*))?$/
```
- 1: 送信元 (`trim` して id、空白含み可)、2: 矢印 (16 種 = `ARROWS`)、3: 活性化 `+`/`-`/空、4: 宛先 (空白・コロン不可)、5: ラベル (コロン以降、省略可)
- 送信元は非貪欲のため、行頭から最初に矢印候補が成立する位置で分割。候補は記載順に試行 (長い表記優先)
- items `msg` (`arrow=m2`, `act=m3`, `raw=m5||''`, `text=br(raw)`)
- `MSG_SP` (388 行): 同じ構文で空白も捕捉する版。群: 1 送信元 / 2 送信元-矢印間空白 / 3 矢印 / 4 矢印後空白 / 5 活性記号 / 6 活性記号後空白 / 7 宛先 / 8 コロン前空白 / 9 コロン後空白 / 10 ラベル。パーサ内では未使用 (書換処理用)

### 7.6 終了処理
1. parts ソート・idx 振り直し (§6.1)
2. depth>0 → error `{line:L.length-1, msg:'end が不足 ('+depth+')'}`
3. box 未終了 → error `{line:L.length-1, msg:'box の end が不足'}`
4. `validateCreateDestroy(items,parts,errors,'mermaid')`

## 8. PlantUML パーサ `parsePuml(text)`

### 8.1 補助関数
- `unq(s)`: 偽 → `''`。trim → 全体が `"..."` なら外側引用符除去 → `\"` を `"` に
- `br(s)`: `String(s||'')` の `<br>`/`<br/>` (大小無視) と リテラル `\n` を改行に
- `part()`: Mermaid と同じ + `id=unq(id)`、`topLine:null` フィールド
- `parsePumlBox(s)` (trim、空 → `{color:'',title:''}`):
  1. `/^"((?:[^"\\]|\\.)*)"(?:\s+(#?\S+))?$/` → title=`br(m1の\"→")`, color=`pumlHexToRgba(m2||'')`
  2. `/^(#\S+)(?:\s+"?([^"]*)"?)?$/` → color=`pumlHexToRgba(m1)`, title=`br(m2||'')`
  3. `/^(.+?)\s+(#\S+)$/` → title=`br(unq(m1))`, color=`pumlHexToRgba(m2)`
  4. それ以外 → `{color:'', title:br(unq(s))}`

### 8.2 複数行 Note 状態
- `multiNote` 中は全行 (空行・コメント含む) を対象に:
  - `/^end\s+note$/i` → `it.raw = lines.join('<br/>')`, `it.text = br(lines.join('\n'))`, `byLine[it.line].raw` 更新、状態解除
  - それ以外 → trim 済み行を `lines` に追加
- 文末まで `end note` が無くてもエラーなし

### 8.3 行規則 (順序どおり、`t=raw.trim()`)
| # | 条件 (`i` フラグ) | 処理 |
|---|---|---|
| 0 | 空行、`'` 始まり、`%%` 始まり | 無視 |
| 1 | `/^@(startuml\|enduml)\b/` または `/^(skinparam\|hide\|scale\|pragma\|!pragma\|!include\|!theme)\b/` | 無視 |
| 2 | `/^title\s*:?\s*(.*)$/` | `title=br(unq(m1))`, titleLine, byLine title raw=`unq(m1)` |
| 3 | `/^autonumber\b/` | items `auto` |
| 4 | `/^end\s+box$/` | box 中 → `endLine=n`, byLine pboxend, 解除。否 → error「対応する box が無い end box」 |
| 5 | `/^box(?:\s+(.*))?$/` | box 中 → error「box の入れ子は非対応です」。否 → `parsePumlBox` で box 生成 (構造は Mermaid と同じ) |
| 6 | 参加者宣言 (§8.4) | |
| 7 | `/^create\s+("[^"]+"\|\S+)$/` | `part(unq(m1),null,'participant',n)`, created, items `create` |
| 8 | `/^destroy\s+("[^"]+"\|\S+)$/` | `part(unq(m1))` (line 未設定), destroyed, items `destroy`, byLine destroy |
| 9 | `/^note\s+(left(?:\s+of)?\|right(?:\s+of)?\|over)\s+([^:]+?)(?:\s*:\s*(.*))?$/` | pos 正規化 (`left…`→`left of`, `right…`→`right of`, 他 `over`)。`ps = m2.split(',')` 各 `part(unq(trim))`。raw=`m3??''`。items `note`, byLine note。m3 が undefined (コロン無) → 複数行 Note 開始 |
| 10 | `/^(activate\|deactivate)\s+("[^"]+"\|\S+)$/` | items `act` (`p=part(unq(m2))`) |
| 11 | `/^group\s+(#[0-9a-f]{3,8}\|#transparent\|#\w+)(?:\s+(.*))?$/` | `col=pumlHexToRgba(m1)`。depth++, push `'rect'`, items `bstart` type `rect` raw=text=col, byLine block raw=col。後続テキスト (m2) は破棄 |
| 12 | `/^(loop\|alt\|opt\|par\|critical\|break\|group\|rect)\b\s*(.*)$/` | `group`→`opt`。`rect` は arg=`pumlHexToRgba(m2)`、他 arg=m2。depth++, push, items `bstart` (raw=arg, text=br(arg)) |
| 13 | `/^(else\|and\|option)\b\s*(.*)$/` | §8.5 |
| 14 | `/^end$/` | Mermaid と同じ (block 優先 → box → error「対応するブロックが無い end」) |
| 15 | `PUML_MSG` | §8.6 |
| 16 | `MSG` (Mermaid 形式) | `f=part(unq(m1))`, `t=part(unq(m4))`, `arrow=m2`, `act=m3`, raw=`m5||''` (pumlArr なし) |
| — | 不一致 | error `'解釈できない行: '+t.slice(0,30)` |

### 8.4 参加者宣言
```
/^(?:(create)\s+)?(participant|actor|boundary|control|entity|database|collections|queue)\s+(?:"((?:[^"\\]|\\.)*)"\s+as\s+("[^"]+"|\S+)|("[^"]+"|\S+?)(?:\s+as\s+("((?:[^"\\]|\\.)*)"|\S+))?)$/i
```
- 形式 A: `kw "ラベル" as ID` → label=`br(m3の\"→")`, id=`unq(m4)`
- 形式 B: `kw ID [as ラベル]` → id=`unq(m5)`, label=`m6!=null ? br(unq(m6)) : null`
- `type`: `actor` なら `'actor'`、その他キーワードは `'participant'`。`p.kw` = キーワード小文字
- `create` 付き: `created=true`, items `create` (box 所属・topLine 設定なし)
- 無し: `topLine` 未設定なら n、box 中かつ未所属なら所属
- 初宣言行なら `byLine[n].raw = (label ?? id)` の改行を `<br/>` に戻した文字列

### 8.5 区切り (else/and/option)
- 直近ブロック (bstack 末尾) が `alt`/`par`/`critical` 以外 (または無し) → error `` `${sep} は alt / par / critical ブロック内でのみ使用できます` ``
- キーワードに関係なく直近ブロックで type 決定: `par`→`and`、`critical`→`option` (arg 先頭 `/^\[option\]\s*/i` 除去)、`alt`→`else`
- items `bsep` (raw=arg, text=br(arg)), byLine block
- 注: `group #色` は bstack に `'rect'` を積む

### 8.6 メッセージ `PUML_MSG`
```
/^("[^"]+"|\S+?)\s*(<-->|<->|<<--|<<-|-->>|->>|-->x|->x|<--|<-|-->|->)\s*(?:(\+\+|--)\s*)?("[^"]+"|[^\s:]+?)(?:\s+(\+\+|--))?\s*(?::\s*(.*))?$/
```
- 1: 送信元 (引用符可、空白不可)、2: 矢印 (12 種)、3: 宛先前の活性化、4: 宛先、5: 宛先後の活性化 (空白区切り必須)、6: ラベル
- `arrow = PUML_TO_MMD_ARR[m2] || '->>'`、`pumlArr = m2`
- 活性化: `m3||m5`、`++`→`'+'`, `--`→`'-'`, 他 `''`
- `f=part(unq(m1))`, `t=part(unq(m4))`, raw=`m6||''`, text=`br(raw)`

### 8.7 終了処理
1. parts ソート・idx 振り直し
2. depth>0 → error `'end が不足 ('+depth+')'` (line=L.length-1)
3. box 未終了 → error `'box の end box が不足'` (line=L.length-1)
4. `validateCreateDestroy(items,parts,errors,'plantuml')`

## 9. `validateCreateDestroy(items,parts,errors,lang)`

items を順に走査。

### 9.1 Mermaid
- 「直後メッセージ」探索: idx+1 以降で最初の `msg`。途中に `note`/`bstart`/`bend`/`destroy`/`create` が出たら打切り (なし扱い)。`act`, `auto`, `bsep` は読み飛ばし
- 類似 ID: `id` 不一致かつ小文字比較一致の participant。存在時ヒント `` ` (大文字小文字違い: '${sim.id}' が存在)` ``
- `destroy`: 直後メッセージ無し、または `f`/`t` のどちらも対象でない → error (line=destroy 行) `` `破棄対象 ${id} に関与するメッセージが直後にありません${hint} (destroy は直前行に配置)` ``
- `create`: 直後メッセージ無し、または `t` が対象でない → error `` `生成対象 ${id} を宛先とするメッセージが直後にありません${hint} (create は直前行に配置)` ``

### 9.2 PlantUML
- `destroy`: 同一 id の participant 無し かつ 類似 ID 有 → error `` `破棄対象 ${id} が見つかりません (大文字小文字違い: '${sim.id}' が存在)` `` (実際は `part()` が必ず生成するため同一 id は常に存在、コード上は発火しない)
- `create`: `p.topLine != null` (create 以外でも宣言あり) → error (line=topLine) `` `create 対象 ${id} が先頭で事前宣言されています（PlantUML では途中生成にならず上部配置されるため先頭宣言を削除してください）` ``

# 第2部 レイアウト・描画・選択・テキスト編集

<!-- AI: 本ファイル全体は AI 生成 (seqedit_c.html 724–1285 行のコードから導出) -->
## B. レイアウト / SVG 生成・選択・テキスト編集・インライン編集 (L724–1285)

対象外: 配色・フォント・テーマ・線幅などの見た目 (CSS 外観)。位置計算・要素構造・挙動のみ記載。

### B.1 前提 (範囲外の定義で本節が使うもの)

| 名前 | 値 / 内容 |
|---|---|
| `ctx` | canvas 2D、`ctx.font='13px '+FONT`。文字幅計測専用 |
| `LH`, `PAD` | テキスト欄の行高 20、上余白 8 (ガター・ハイライト位置計算用) |
| `zoom` | 図の拡大率 (初期 1) |
| `compactLbl` | コンパクト表示フラグ。URL クエリ `c` の有無で初期化、ボタンでトグル (→ `render()`) |
| `MSG_END_HIT` / `SELF_END_HIT` / `NOTE_EDGE_HIT` | 18 / 12 / 10 (端ドラッグ判定幅) |
| `BSTART` | `/^(loop|alt|opt|par|critical|break|rect|group)\b/i` |
| `blockEnd(L,n)` | n 行以降を走査、`BSTART` 行で +1、`^end$` で −1、0 以下になった行を返す。見つからなければ最終行 |
| `getL()` | 現在の図ブロック行配列のコピー (Markdown 時は `curBlk.L`、それ以外は全文) |
| `partKind(m,p)` | PlantUML かつ `p.kw` あり → `p.kw`、それ以外 `p.type==='actor'?'actor':'participant'` |
| `arrowStyle(a)` | `{bi,rev,dash,head}` を返す (下表) |

`arrowStyle(a)`:

| 条件 | 判定 |
|---|---|
| `bi` | `a` が `<<` で始まり `>>` で終わる |
| `rev` | `!bi` かつ `a` が `<` または `(` で始まる |
| `dash` | `a` に `--` を含む |
| `head` (bi) | `F` |
| `head` (rev) | `(` 始まり → `O`、`<<` 始まり → `F`、それ以外 (`<-`,`<--`) → 無し `''` |
| `head` (順方向) | 先頭 `-`/`--` 除去後 `>>`→`F`、`x`→`X`、`)`→`O`、それ以外 (`>`) → 無し |

モデル (parse() の出力) で使う項目:
- `m.parts[]`: `{id,label,type,kw?,idx,line,topLine?(PlantUML),box(box idx|null),created,destroyed}`
- `m.items[]`: `k` = `auto` / `create{p}` / `destroy{p}` / `msg{f,t,arrow,act('+'|'-'|''),raw,text,line}` / `note{pos('left of'|'right of'|'over'),ps[],text}` / `act{on,p}` / `bstart{type,raw,text}` / `bsep{type,text}` / `bend`
- `m.boxes[]`: `{idx,color,title,raw,line,endLine,parts[]}`
- `m.byLine[n]`: `{k:'part'|'title'|'pbox'|'pboxend'|'destroy'|'note'|'act'|'block'|'end'|'msg', raw?}`。`block` は bstart / bsep 両方
- `m.title`, `m.titleLine`, `m.lang`, `m.errors[]{line,msg}`, `m.nLines`
- `text` は `<br>` (Mermaid) / `\n` (PlantUML) を改行に変換済み

### B.2 layout(m) — 共通ヘルパ

| ヘルパ | 定義 |
|---|---|
| `esc(s)` | `& < >` を実体参照化 |
| `lines(s)` | `String(s).split('\n')` |
| `tw(s)` | 各行の `ctx.measureText` 幅の最大 (空なら 0) |
| `LHT` | 16 (図中の行送り) |
| `TLH` | 18 (タイトル行送り) |
| `al(txt,cx)` | 複数行 → `x=cx-tw(txt)/2`, `text-anchor=start` (ブロック中央・行左揃え)。1 行 → `x=cx`, `middle` |
| `textLines(txt,cx,yBottom,anchor)` | 最終行のベースラインを `yBottom`、i 行目 `yBottom-(n-1-i)*LHT`。`anchor==='middle'` は `al` 使用、それ以外は `x=cx` と指定 anchor。各行 `<text class="t">` |
| `edge(i,l,side)` | 活性レベル l の端 x。`l===0` → `x[i]`、`side>0` → `x[i]+5+(l-1)*5`、`side<=0` → `x[i]-5` |
| `touch(a,b)` | 開いている全ブロック (stack 全要素) の `minX/maxX` を `[a,b]` で拡張 |
| `closeBar(i,y)` | `act[i].pop()`、あれば `bars.push({i,level:残り件数+1,y0,y1:y,line})` |

ラベル範囲・折り返し:
- `dL=6`, `dR=W-6`, `maxW=max(40,dR-dL)` (W は B.3 の参加者由来の幅。最終 viewBox 幅ではない)
- `brk(l,lim)`: 1 文字ずつ追加し、現在行が空でなく追加後幅 > lim なら改行 (文字単位貪欲)
- `wrapTxt(s)`: 行ごとに、幅 ≤ maxW ならそのまま。超えたら `k=brk(l,maxW).length` 行を保ったまま、`lo=lw/k, hi=maxW` で二分探索 (最大 20 回、`hi-lo>0.5` の間) し `brk(l,mid).length<=k` なら hi=mid。結果 `brk(l,hi)` (行幅を均等化)
- `formatMsgText(it)=wrapTxt(it.text)` (メッセージのみ。Note・ブロック・参加者は折り返さない)
- `clampCX(c,w)`: `w>=dR-dL` → `(dL+dR)/2`、それ以外 `c` を `[dL+w/2, dR-w/2]` にクランプ

コンパクト表示 (横置きラベル):
- `sideLbl(t,l,r,gL,gR,noL,noR,leftFirst)`: `compactLbl` 偽なら null。`w=tw(t)` (折り返し前の原文)
  - R 案: `!noR && r+gR+w<=dR` → `{x:r+gR, anchor:'start', l:r+gR, r:r+gR+w}`
  - L 案: `!noL && l-gL-w>=dL` → `{x:l-gL, anchor:'end', l:l-gL-w, r:l-gL}`
  - `leftFirst` なら L→R、既定 R→L。どちらも不可 → null (矢印上ラベルにフォールバック)
- `sideHalf(t)=(行数-1)*LHT/2+7`
- `sideText(t,s,yc)=textLines(t, s.x, yc+4.5+(行数-1)*LHT/2, s.anchor)` (縦中央を yc に合わせる)

### B.3 layout(m) — 寸法・横位置

- 早期 return: 参加者 0 かつ ブロック項目 (bstart/bsep/bend) なし かつ タイトルなし → `null`
- `n=参加者数`
- 参加者箱高 `BH = n ? max(38, max_p(行数(label)*16+22)) : 0` (全参加者共通)
- 参加者箱幅 `bw[i] = max(84, tw(label) + (種別≠participant ? 46 : 28))`
- 隣接間隔 `gap[i] = (bw[i]+bw[i+1])/2 + 24 + (P[i].box!==P[i+1].box ? 18 : 0)`
- 中心 `x[0]=30+bw[0]/2`、`x[i]=x[i-1]+gap[i-1]`
- 幅 `W = n ? x[n-1]+bw[n-1]/2+30 : 240`
- `hasBox` = 参加者を持つ box が 1 つ以上
- `boxHeaderH = hasBox ? max(1, 各(参加者ありbox)のタイトル行数 (タイトル無し=1))*16+10 : 0`
- タイトル行 `tL`。`top = (tL.length ? 22+tL.length*18 : 12) + boxHeaderH`
- 縦カーソル初期値 `cursor = top + BH + (n ? 22 : 8)`
- `minL=0`, `maxR=W` (viewBox 拡張用の描画範囲)

### B.4 layout(m) — 項目ごとの縦カーソル処理

各項目の先頭で `ys.push({line:it.line, y:cursor})` (auto 含む全項目)。
コンパクト表示の途中生成箱配置用に、描画済み要素の範囲 `[左, 右, 下端]` を記録する配列 `sky` と、区間 `(l, r)` と重なる要素の最大下端を返す `skyFloor(l, r)` (重なり無しは `-∞`) を持つ。

| k | 処理 |
|---|---|
| `auto` | `auto=true; num=0` (以後のメッセージに連番) |
| `create` | PlantUML で `p.topLine!=null` (先頭でも宣言済み) → 何もしない。次項目が当該参加者を含む非自己メッセージ → 下記 (a)、それ以外 → (b) |
| `destroy` | 次項目が当該参加者を含むメッセージ (自己可) → (c)、それ以外 → (d) |
| `msg` | `ys[末尾].ay = drawMsg(it)` |
| `note` | B.6 |
| `act` | on: `act[i].push({y0:cursor-4,line})`、off: `closeBar(i,cursor-4)`。`cursor+=6` |
| `bstart` | `stack.push({depth:stack.length,type,label:text,line,y0:cursor,minX:∞,maxX:-∞,inner:0,seps:[]})`。`cursor += type==='rect' ? 10 : 31+(行数-1)*16`、`b.fl=cursor` |
| `bsep` | スタック最上位に `seps.push({y:sy,label:text,line})`、`cursor = sy+31+(行数-1)*16`、`b.fl=cursor`。スタック空なら無視 |
| `bend` | pop。`endLine=line`。`endY = rect ? max(cursor+2, y0+24) : cursor+2`。`inner=closeBlock(endY,b)`。親があれば `親.inner=max(親.inner, inner+1)`、`親.minX=min(親.minX, b.minX-(18+10*inner))`、`親.maxX` 同様に `+`。`cursor = rect ? endY+14 : cursor+16` |

create:
- (a) 通常時: `Ln`=次メッセージ折返し後行数。`msgY=max(cursor+Ln*16+4, cursor+4+BH/2)`、`boxY=msgY-BH/2`。`createY[c]` 未設定なら boxY。create 行の ys.y=boxY、メッセージ行 `ys.push({line,y:msgY})` (ay なし)。`touch`/minL/maxR に箱 `[x-bw/2, x+bw/2]`。`drawMsg(nx,msgY,c)`。`cursor=max(cursor, boxY+BH+12)`。次項目を消費
  - コンパクト表示時: 上端下限 `fl = max(top+BH+8, skyFloor(箱左-6, 箱右+6)+6, 開いているブロックの fl+4)` を求め、`msgY = drawMsg(nx, undefined, c, fl+BH/2)`、`boxY = msgY - BH/2`。`createY[c]` 未設定なら boxY。create 行の `ys.y = max(ys.y, boxY)`、メッセージ行 `ys.push({line,y:msgY})`。`touch`/minL/maxR に箱を追加、`sky.push([箱左, 箱右, boxY+BH])`、`cursor=max(cursor, boxY+BH+12)`。次項目を消費
- (b) `boxY=cursor+4`、createY 同様、touch 同様、`cursor=boxY+BH+14`

destroy:
- (c) `my=drawMsg(nx)`、`dy=max(cursor+6, my+18)` (cursor は drawMsg 後)。参加者 c の全活性バーを dy で閉じる。`destroyY[c]` 未設定なら dy。destroy 行の ys.y=my、メッセージ行 `ys.push({line,y:dy,ay:my})`。`touch(x-12,x+12)`。× 描画。`sky.push([x-9, x+9, dy+9])`、`cursor=dy+16`。次項目を消費
- (d) `dy=cursor+8`、バーを閉じ、destroyY、touch、× 描画、`sky.push([x-9, x+9, dy+9])`、`cursor=dy+16`
- × 要素 (fg): `<g class="el" data-kind="destroy" data-line>` + 透明 circle (cx=x, cy=dy, r=14) + `path.destroy` `M x-9 dy-9 L x+9 dy+9 M x+9 dy-9 L x-9 dy+9`

ループ後:
- 未閉ブロックを同様に閉じる (endLine 無し → bend ヒット要素なし)
- 全参加者の残り活性バーを `cursor` で閉じる
- 下段参加者箱 y `by=cursor+6`
- 全高 `H = n ? by+BH+(hasBox?18:14) : cursor+14`

### B.5 drawMsg(it, customY, createdIdx, minY)

共通:
- `a=f.idx`, `b=t.idx`。`stepNum = auto ? ++num : null`
- 番号バッジ `numBadge(bx,by)`: `<g pointer-events="none"><circle class="nb" r=7.5/><text class="nbt" y=by+3.5 middle>番号</text></g>`
- `txt=formatMsgText(it)`, `Ln`=行数
- marker: head あり → `marker-end="url(#m{F|O|X})"`、無し → 空。`bi` → `marker-start="url(#mF)"` 追加
- 線 class: `msg` + (`dash` なら ` dash`)
- `act==='+'` → 先に `act[b].push({y0:0,line})` (レベル計算に含める)。y 決定後 `y0=y` (途中生成先なら `y+BH/2`)
- `lvS=act[a].length`, `lvT=act[b].length`
- `bU = !compactLbl && stepNum!=null ? 4 : 0` (矢印上ラベルの持ち上げ量。コンパクト表示時は 0)
- 戻り値: 矢印の y。`g` は msgLines、ラベル群は lbl へ

自己メッセージ (a===b):
- `sx1=edge(a,lvT,rev?-1:1)`
- side: rev → `sideLbl(text, sx1-36, x[a]+5, 8, 8, false,false, leftFirst=true)`、順 → `sideLbl(text, x[a]-5, sx1+36, 8, 8, false,false,false)` (左右余白は 8 固定)
- `y = customY ?? (side ? cursor+max(3, sh-2) : cursor+Ln*16+4+bU)` (sh=sideHalf)
- ラベル: side → `sideText(text,side,y+5)`、それ以外 → `textLines(txt,cx,y-7-bU,'middle')`
- 順方向 (右折返し) `x1=edge(a,lvT,1)`:
  - 経路 `d = M x1 y H x1+32 A4 4 0 0 1 x1+36 y+4 V y+6 A4 4 0 0 1 x1+32 y+10`
  - 線 `path.msg d+"H x1+2"` (marker 付)、`path.hit d+"H x1"` (透明, 幅 14)、`path.hz` 先端ゾーン `M x1+36-12 y H x1+32 …(同弧)… H x1+36-12` (透明, 幅 14)
  - `cx = side ? (side.l+side.r)/2 : clampCX(x1+18, tw(txt))`、`hw = side ? (side.r-side.l)/2+4 : w/2+4`
  - touch `[min(x1, side.l), max(x1+36, side.r)]`、minL/maxR は `cx±hw` と `x1+36`
- 逆方向 (左折返し, rev) `x1=edge(a,lvT,-1)`: 上記を左右反転 (`x1-32`, `x1-36`, 弧 sweep 0, 終端 `H x1-2`, ゾーン `x1-36+12`, `clampCX(x1-18,w)`)。touch `[min(x1-36, side.l), max(x1, side.r)]`、minL に `x1-36`
- 線 g 属性: `class="el" data-kind="msg" data-self="1"|"-1" data-x1=x1 data-x2=x1±36 data-line`
- ラベル g: 同属性 + `data-lbl="1"`。中身 = ラベル + バッジ (x1,y) + ハンドル `circle.mh data-end="from"` (x1,y,r5)、`data-end="to"` (x1±2, y+10, r5)
- `act==='-'` → `closeBar(a, y+5)`
- `sky.push([min(x1-8, xe, cx-hw), max(x1+8, xe, cx+hw), cb])`
- `cursor = max(cursor, y+16, side ? y+5+sh+3 : 0)`

通常メッセージ (a≠b):
- `src=rev?b:a`, `dst=rev?a:b`, `lv1=rev?lvT:lvS`, `lv2=rev?lvS:lvT`, `dir = dst>src ? 1 : -1`
- `x1 = createdIdx===src ? x[src]+dir*bw/2 : edge(src,lv1,dir)`
- `x2 = createdIdx===dst ? x[dst]-dir*bw/2 : edge(dst,lv2,-dir)` (途中生成参加者側は箱の縁で止める)
- 線は x1→x2 (marker-end は x2 側)。`fx = rev?x2:x1` (= f 側)、`tx = rev?x1:x2` (= t 側)
- side 判定:
  - `mL=min(x1,x2)`, `mR=max`
  - `cs` = 途中生成参加者あり → その x が中点より右なら 1、左なら −1、無ければ 0
  - 左右端の参加者 iL/iR とレベル lvL/lvR。`eL=min(mL, lvL ? x[iL]-5 : x[iL])`、`eR=max(mR, lvR ? x[iR]+5+(lvR-1)*5 : x[iR])` (活性バーの外側)
  - `sideLbl(text, eL, eR, 8, 8, noL=cs<0, noR=cs>0, 右優先)` (左右余白は 8 固定)
- `y = customY ?? (side ? cursor+sh+3 : cursor+Ln*16+4+bU)`。通常メッセージは `minY` 指定時に `y = max(y, minY)`
- `cx = side ? 中央 : clampCX((x1+x2)/2, tw(txt))`、`hw` 同上
- ゾーン: `mLen=|tx-fx|`, `sg=tx>=fx?1:-1`, `zt=min(18,mLen)`, `zf=min(18, max(0,mLen-18))`。`line.hz` を `[tx-sg*zt, tx]`、`zf>0` なら `[fx, fx+sg*zf]` (透明, 幅 14)
- 線 g: `<g class="el" data-kind="msg" data-x1=fx data-x2=tx data-line>` + `line.msg` + `line.hit` (透明, 幅 14) + hz
- ラベル g: 同属性 + `data-lbl="1"`。ラベル (side → `sideText(text,side,y)`、それ以外 → `textLines(txt,cx,y-7-bU,'middle')`) + バッジ (fx,y) + `circle.mh` from (fx,y)、to (tx,y) r5
- touch `[min(x1,x2,side.l), max(x1,x2,side.r)]` (矢印上ラベルはブロック幅に含めない)。minL/maxR は `min(x1,x2,cx-hw)` / `max(x1,x2,cx+hw)`
- `act==='-'` → `closeBar(a, y)` (送信元 a のバーを閉じる)
- `sky.push([min(x1, x2, cx-hw, fx-8), max(x1, x2, cx+hw, fx+8), cb])`
- `cursor = max(cursor, side ? y+sh+3 : y+10)`
- ブロック下端基準 `cb`: 自己は `max(y+10, side?y+5+sh:-∞, !compactLbl&&番号あり?y+7.5:-∞)`、通常は `max(side?y+sh:-∞, y+(!compactLbl&&番号あり?7.5:4))` (コンパクト表示時は番号バッジによる下端拡張を行わない)

### B.6 Note

- `Ln`=行数、幅 `W2=max(70, tw(text)+24)`、高さ `h=Ln*16+10`、`i=ps[0].idx`
- `left of`: `x1=x[i]-8`, `x0=x1-W2` / `right of`: `x0=x[i]+8`, `x1=x0+W2` (2 人目以降は無視)
- `over`: `a/b`=対象 x の min/max、`x0=a-10`, `x1=b+10`。幅 < W2 なら `(a+b)/2` 中心に W2
- `y=cursor+4`
- 要素 (fg): `<g class="el" data-kind="note" data-x0 data-x1 data-line>` + `rect.note` + 各行 text (`al(text,(x0+x1)/2)`, y=`y+14+k*16`) + `rect.hz` 左 `[x0, x0+min(10,w)]`・右 `[max(x0,x1-10), …]` (右を後に描画=優先) + `rect.nh` 左右端中心幅 10 (選択時のみ pointer-events 有効)
- touch `[x0,x1]`、minL/maxR 拡張、`sky.push([x0, x1, y+h])`、`cursor=y+h+14`

### B.7 ブロック枠 closeBlock(y,b) → inner

- `pad = 18 + 10*b.inner` (内側ブロックのネスト段数ぶん外へ広がる)
- タブ幅 `tabW = tw(type)+20`
- 参加者 0 件時のみ必要幅 `needW = max(160, rect ? 160 : max(tabW+12+(label ? tw('['+label+']')+12 : 0), 各区切りラベル tabW+8+tw('['+label+']')+12))`
- 範囲未設定 (`minX===∞`): 参加者あり → `[x[0], x[n-1]]`、無し → `W/2 ± max(0, needW/2-pad)`。参加者 0 で幅不足 → 左右均等に拡張
- `x0=minX-pad`, `x1=maxX+pad`, `w=x1-x0`。minL/maxR 拡張、`sky.push([x0, x1, y])`
- `rect` ブロック:
  - 色 = label から `[^\w(),.%\s/-]` を除去、空なら `transparent`
  - 不透明度: `rgba(`/`hsla(` 始まり・`/` を含む・`rgb(`/`hsl(` の 4 引数形式・`transparent` → 1、それ以外 0.35
  - 要素: `rect.bbody` + `rect.blk.rblk` (style で fill 色/不透明度, pointer-events none) + 外枠ヒット rect (stroke 幅 8, `pointer-events="stroke"`) + `line.btop` (上辺, 透明, 幅 10)。タブ・ラベルなし
- その他ブロック:
  - `rect.bbody` + `rect.blk` + 外枠ヒット rect + `line.btop`
  - blkLbl に `<g class="el" data-kind="bstart" data-line>`: `path.tab` `M x0 y0 h tabW v12 l-8 8 h -(tabW-8) z` (高さ 20, 右下面取り)、種別名 text (x0+8, y0+14, 太字)、ラベル `'['+label+']'` の各行を (x0+tabW+8, y0+15+k*16)
- 本体 g: `<g class="el" data-kind="bstart" data-line=開始行>`
- 区切り (bsep): `<g class="el" data-kind="bsep" data-line>` + `line.sep` (x0–x1, y=sp.y) + `line.hit` (透明, 幅 12)。ラベルあれば blkLbl に `'['+label+']'` 各行を (x0+tabW+8, sp.y+16+k*16)
- 終端 (endLine あり): `<g class="el" data-kind="bend" data-line>` + `line.hit` (y, 幅 10)
- `bg.push({depth, area:w*(y-y0), s})`。出力順: depth 昇順 → 面積降順
- 戻り値 `b.inner`

### B.8 参加者グループ (box)

- `hdrY0 = hasBox ? top-boxHeaderH+2 : top-2`、`hdrY1 = top+BH+10`、`hdrH = hdrY1-hdrY0`
- 参加者を持つ各 box:
  - `boxY0=top-boxHeaderH+2`, `boxY1=by+BH+10`
  - `x0 = min(x-bw/2)-10`, `x1 = max(x+bw/2)+10`。タイトル幅 `tw(title)+24` が大きければ左右均等拡張
  - minL/maxR 拡張、`boxGeo.push({idx,x0,x1})`
  - 端ハンドル (最前面 edgeS): `rect.bedge data-side="L"|"R" data-bi=idx`、x=端-5、幅 10、高さ boxY0–boxY1、透明、`<title>ドラッグで Group の範囲を変更</title>`
  - 色: `b.color` から `[^\w(),.%\s/-]` 除去。色あり → 不透明度 rgba/hsla/`/`/4 引数形式 → 1、`transparent` → 0、それ以外 0.22。色なし → テーマ既定色 + 0.45
  - タイトル各行: 中央 `(x0+x1)/2`, y=`boxY0+17+k*16`, 太字
  - 本体 (pboxBg): `<g class="el" data-kind="pbox" data-line>` + `rect.pbox` (rx6, pointer-events none) + 外枠ヒット rect (stroke 幅 8) + ヘッダ部透明 rect (高さ boxHeaderH, クリック可) + タイトル
  - スティッキー版: `rect.pbox` 高さ `hdrY1-boxY0+8` + タイトル

### B.9 ライフライン・参加者箱・活性バー・タイトル

- ライフライン: `topY = createY[i] ?? top`、`ly0=topY+BH`、`ly1 = destroyY[i]!=null ? max(ly0,destroyY[i]) : by`。`ly1>ly0` なら
  - `line.life data-pid=encodeURIComponent(id)` (x, ly0→ly1)
  - `rect.lh data-i=i` (x-12, 幅 24, 透明) — ライフライン上のヒット域
  - 非生成参加者はスティッキー用 `line.life` (top+BH → hdrY1)
- 参加者箱: 描画 y = destroy あり → `[topY]` のみ、無し → `[topY, by]` (上下 2 箇所)
  - `<g class="el" data-kind="part" data-pi=i [data-line=p.line] [data-vonly="1": PlantUML かつ created]>`
  - `rect.box` (x-bw/2, yy, bw, BH, rx5)
  - 種別≠participant: アイコン (`partIcon`, 中心 `ix=x-bw/2+16`, `iy=yy+BH/2`)、文字中心 `x+8`
  - ラベル各行 (太字): `al(label,tx)`, y=`yy+BH/2+5+(k-(n-1)/2)*16`
  - スティッキーには非生成参加者の上段箱のみ
- 活性バー: level 昇順 → 長い順に並べ、`<g class="el" data-kind="bar" data-line=activate行>` + `rect.bar` x=`x[i]-5+(level-1)*5`, 幅 10, 高さ `max(4,y1-y0)`
- タイトル: `<g class="el" data-kind="title" [data-line=titleLine]>`、各行 (W/2, 24+k*18) 中央・太字。minL/maxR を `W/2 ± (tw(title)*1.08/2+8)` で拡張

### B.10 SVG 組み立て・戻り値

- `vbX = min(0, minL-8)`, `vbW = max(W, maxR+8) - vbX`
- `<svg viewBox="vbX 0 vbW H" width=vbW*zoom height=H*zoom font-family=FONT>`
- 子の順 (後ほど前面): `style`, `defs`, タイトル, box 背景, ブロック枠 (bg), ライフライン, メッセージ線, 活性バー, ブロックタブ/ラベル, Note・destroy (fg), メッセージラベル (lbl), 参加者箱, box 端ハンドル
- marker (`markerUnits=userSpaceOnUse`, 12×12):

| id | refX,refY | orient | 形状 |
|---|---|---|---|
| `mF` | 10,6 | `auto-start-reverse` | 塗り三角 `M0 1.5L10.5 6L0 10.5z` |
| `mO` | 10,6 | `auto` | 開き山形 `M1 1.5L10 6L1 10.5` |
| `mX` | 7,6 | `auto` | × `M2 1L12 11M12 1L2 11` |

- 埋め込み style の挙動関連規則: `.bbody` / `.nh` は通常 pointer-events 無効、`.sel` 内で有効化。`.mh` は通常非表示、`.sel` 内で表示。`.dash` は破線。文字幅計測と同じ 13px
- スティッキーヘッダ SVG (参加者あり時のみ): `viewBox="vbX hdrY0 vbW hdrH"`、同 style + スティッキー box + スティッキーライフライン + 上段参加者箱
- 戻り値 `geo`:

| キー | 内容 |
|---|---|
| `svg`, `stickySvg` | SVG 文字列 (参加者 0 なら stickySvg は `''`) |
| `hdrY0` | スティッキー領域上端 |
| `x` | 参加者中心 x 配列 |
| `ys` | `[{line, y, ay?}]` 項目ごとの縦位置 (`ay`=矢印 y) |
| `vbX`, `vbW`, `H` | viewBox |
| `top` | `top+BH` (ライフライン開始 y) |
| `bottom` | 最終 cursor |
| `boxes` | `[{idx,x0,x1}]` |

### B.11 render / 選択

- `render()`: `geo=layout(model)`。geo 無し → `#view` に案内文 (`<p>`): Markdown で図ブロック無し → 「シーケンス図ブロックなし (図の欄を右クリック →「参加者を追加」で末尾に図ブロックを追加)」、それ以外 → 「参加者 / メッセージを入力してください」。`#stickyBody` に stickySvg。`applySel()` → `syncSticky()`
- `syncSticky()`: stickySvg 無し → `#stickyHdr` の `on` 除去。有り → `stage.scrollTop > 12+hdrY0*zoom-4` で `on`
- `selEndLine()`: 選択行が `block` かつ BSTART 行 (区切りでない) → `blockEnd()` 行、それ以外 null
- `applySel()`: 図・スティッキー両方の `.sel` 解除 → `.el[data-line=sel]` 全てに `.sel`。ブロック開始行選択時は終端行の要素 (図側のみ) にも `.sel`。最後に `syncHl()`
- `syncHl()`: `syncLn()` (model あり時)、`syncBlkHl()`。選択無し → `#hl`/`#hl2` 非表示。有り → `#hl.top = PAD+(sel+blkStart())*LH - ta.scrollTop`。終端行 ≠ sel なら `#hl2` を同式で表示、それ以外非表示
- `syncBlkHl()`: Markdown かつ図ブロックあり → `#blkHl` を `top=PAD+start*LH-scrollTop`, `height=(end-start+1)*LH`、それ以外非表示
- `select(n, scroll)`: `byLine[n]` があれば sel=n、無ければ null。`applySel()`。scroll 指定時: 行 y=`PAD+(sel+blkStart())*LH` が `[scrollTop, scrollTop+clientHeight-2LH]` 外なら `scrollTop=max(0, y-clientHeight/2)`、`syncHl()`、図要素を `scrollIntoView({block:'nearest',inline:'nearest'})`
- `status()`: `syncErrs()` + `syncLn()`
- `syncLn()` (行番号ガター `#lnI`): テキスト欄全行に `<div>行番号(1 起点)</div>`。class 優先順: エラー行 `e` > 選択行・終端行 `s` > Markdown の図ブロック範囲内 `b`。モデル行番号には `blkStart()` を加算。`lnScroll()`
- `lnScroll()`: `#lnI` を `translateY(-ta.scrollTop)`
- `syncErrs()`: `#errs` に各エラー `<div class="errl" style="top:PAD+(line+b0)*LH-scrollTop"><span>⚠ msg</span></div>`

### B.12 テキスト編集ヘルパ

- `curBlk`: Markdown 時の対象図ブロック。`computeBlk()`: `doc.md` 偽または `splitDoc(ta.value, doc.idx).md` 偽 → null。それ以外 `{start:pre の行数-1, end, c0:pre 長, c1:c0+本文長, L:本文行 (末尾改行 1 つ除去), d, lang}`
- `blkStart()`: `curBlk ? curBlk.start : 0`
- `lineOffsets()`: 全文の行と行頭オフセット (`off[i+1]=off[i]+len+1`)。図ブロック時は `L` をブロック行に、`off` を `start..end+1` に切り出し (オフセットは全文絶対値、ブロック相対行番号でアクセス)
- `edit(a,b,txt)`:
  - `dryRun` 中 (ドラッグプレビュー): 実編集せず `dryRun.full/delta/sel` に試算結果を格納
  - テキスト欄をスクロールさせずフォーカス → 範囲選択 → `execCommand('delete')` / `('insertText')` (ブラウザの undo 履歴に載せる)。失敗時 `setRangeText` + `input` イベント発火
  - `input` イベントで同期的に `update()` (再解析・`pendingSel`→sel・再描画・`pendingEdit`→`startEdit`)
  - 元々テキスト欄にフォーカスが無かった場合: blur、scrollTop 復元、`reveal(sel)`
- `reveal(n)`: select の scroll と同じ条件でテキスト欄スクロール + `syncHl()`
- `indentOf(l)`: 先頭空白。`indent(ind,t)`: t の全行に ind を付与
- `insertAfter(n,txt,ed)`: n を最終行にクランプ。行 n 末尾に `'\n'+indent(indentOf(L[n]),txt)`。`pendingSel=n+1`、ed なら `pendingEdit=n+1`
- `insertBefore(n,txt,ed)`: 行 n 先頭に `indent(indentOf(L[n]),txt)+'\n'`。`pendingSel=n`、ed なら `pendingEdit=n`
- `insertEnd(txt,ed)`: 末尾から空行・`@enduml` 行を飛ばした最後の内容行の後に `insertAfter`
- `replaceLine(n,txt)`: 行 n 全体を置換、`pendingSel=n`
- `moveLine(n,d)`: `m=n+d` が範囲外なら無視。lo/hi 2 行を入れ替え (`L[hi]+'\n'+L[lo]` で置換)、`pendingSel=m`
- `deleteLine(n)`: `byLine[n].k` で分岐

| k | 処理 |
|---|---|
| `part` | `deletePart(i)`: 宣言行 (`participant/actor` の `id` / `"label" as id`、create 付含む)、その参加者のみの box と end、関係する msg / act / destroy 行を削除。Note は対象リストから当該 ID のみ除去 (唯一の対象なら行削除)。`rewrite` 成功後、同じ index (無ければ末尾) の参加者の宣言行を選択 |
| `pbox` | `unwrapBox(n)`: 対応 end (endLine、無ければ以降最初の `end`/`end box`) を探し、内側を `dedentInner` で 1 段戻し、end 行と box 行を削除。選択解除 |
| `pboxend` | 削除せず `flash('box 行から解除できます')` |
| `block` かつ BSTART 行 | `unwrapBlock(L,n)`: 内側を dedent、同階層の `else/and/option` 行・end 行・開始行を削除。選択解除 |
| その他 (msg/note/act/destroy/title/end/区切り等) | sel 解除後、行 n を削除: 最終行でなければ `[off[n], off[n+1])`、最終行かつ n>0 なら直前の改行から行末まで、1 行のみなら内容を空に。その後 `selectNear(n)` |

- `dedentInner(L,n,e)`: n<i<e の非空行について、開始行インデントを接頭辞に持ち超過がある行の最小超過量を各行から除去。条件を満たさない行が 1 つでもあれば何もしない
- `selectNear(n)`: n から 0 方向へ `byLine` のある行を探し `select(m,true)`、無ければ選択解除 (削除後は「次の要素」=新しい n 行目、無ければ手前)
- `rewrite(L,selLine,editLine)` (定義は範囲外、L1326〜): 行配列を結合し現内容と同一なら false。再解析エラー数が増えるなら `flash('⚠ その操作は構文が崩れるため中止')` で false。それ以外 `pendingSel/pendingEdit` 設定後、差分範囲のみ `edit` で置換 (以降はコード上 L1331 以降)
- `setText(n,v)` (インライン編集のテキスト確定):
  - 改行を PlantUML → `\n`、Mermaid → `<br/>` に変換
  - `msg`/`note`: 最初の `:` 以降を `': '+v` に置換 (`:` 無ければ末尾に追加)
  - `block`: PlantUML の `group #…` 行 → `group ` + `colToPumlHex(v,'rect')` (無効なら `#transparent`)。それ以外 先頭キーワード + (v ? ' '+v : '')
  - `pbox`: PlantUML → `box "タイトル" #色` 形式で再構成 (タイトル中の `\n` は空白、`"` はエスケープ、色は既存色を `colToPumlHex(color,'pbox')`)。Mermaid → `box` + ' '+v
  - `part`: PlantUML → `[create ]kw "v" as id` (kw は `p.kw` 優先で種別保持)。Mermaid → `[create ](participant|actor) ID as v`
  - `title`: `title v`
  - 変化があれば `replaceLine`

### B.13 インライン編集

- `setPart(n,id,label)`: id/label の null は「変更なし」
  - id 無指定 → 現 ID、label 無指定 → (raw===旧ID ? 新ID : raw)。label の改行は PlantUML `\n` / Mermaid `<br/>`
  - 拒否 (`flash('⚠ ID に使えない文字/語: '+id)`): 空、空白含む、`: , ;` 含む、予約語 `end|note|title|loop|alt|opt|par|rect|group|else|and|box|create|destroy` (大小無視)、矢印断片 `-[->x)]` または `<<` を含む
  - 他参加者と重複 → `flash('⚠ ID 重複: '+id)`
  - ID 変更時の参照置換: msg (from/to)、note (対象リスト)、activate/deactivate、destroy 行
  - 宣言行再構成: PlantUML → label が空または ID と同一なら `[create ]kw id`、異なれば `[create ]kw "label" as id`。Mermaid → `(create )participant|actor id[ as label]` (label≠id 時のみ)
  - `rewrite(L,n)`
- `startEdit(n,what)`:
  - `what` 省略時は保留中の `editWhat` を使用 (使用後 null)
  - `byLine[n]` に `raw` が無い種別 (act/destroy/end/pboxend) は不可。図上に `.el[data-line=n]` が無ければ不可
  - 既存の編集を破棄 (`stopEdit(false)`)、カラーポップを閉じる
  - 配置: 当該要素内の最初の `text.t` (無ければ g) の画面矩形を `#stage` 座標 (+スクロール) に変換。`left=max(0, 左-8)`, `top=max(0, 上-6-(参加者なら 28))`
  - 本体: `textarea#edit` (`wrap=off`)。初期値 = raw の `<br>` と `\n` を改行に変換
  - 参加者: 上に `input#editId` (初期値 ID, placeholder `ID`) を置き、textarea は 28px 下 (表示名欄)
  - box (`pbox`): textarea 右 6px に `button#editCol` (「🎨 色」)。mousedown/click で編集確定 → `openColorPicker(n, ボタン左, ボタン下+4)`
  - 自動サイズ `fit()`: rows=行数、幅 = max(200, scrollWidth+24)px。入力毎に再計算、色ボタン位置追従
  - `editEl={inp,n,v0,idInp,id0,colBtn}`
  - 初期フォーカス: 参加者かつ `what==='id'` → ID 欄、それ以外 textarea。全選択
- キー操作 (両欄、イベント伝播停止):

| キー | 動作 |
|---|---|
| Ctrl/Cmd+S | 何もせず素通し (保存へ) |
| Enter (IME 変換中除く) | textarea: Ctrl/⌘ 無し時に確定 (Shift/Alt 付きも確定)。ID 欄: 常に確定 |
| Ctrl+Enter / ⌘+Enter (textarea) | 改行入力 <!-- 🤖 AI 更新: 2026-12-12 ユーザー指示「テキスト編集はすべて Ctrl-Enter で改行挿入」により Shift/Alt+Enter から変更。右クリックメニューの複数行入力欄も Ctrl/⌘+Enter で改行、Enter で閉じる --> |
| Escape | 破棄 |
| Tab | 特別処理なし (ブラウザ既定のフォーカス移動。欄間移動は確定しない) |

- blur: 次ティックでフォーカス先が textarea / ID 欄 / 色ボタンのいずれでもなければ確定
- `stopEdit(commit)`: 入力要素を除去。commit 時、参加者 → 値か ID が変化していれば `setPart(n, 変化した ID or null, 変化した表示名 or null)`、それ以外 → 値が変化していれば `setText(n,v)`

### B.14 不明点

- `rewrite()` の差分適用以降、`splitDoc`、`colToPumlHex`、`splitBoxLine`、`openColorPicker`、`partIcon` 個別形状は本範囲外 (コード上別節)
- `act==='-'` で閉じるのが送信元 a のバーである点は Mermaid 仕様との整合をコード上で確認不可 (コード通り記載)
- destroy (c) で ys の destroy 行に矢印 y、メッセージ行に × の y を入れる意図はコード上不明

# 第3部 図の操作・ドラッグ・色ピッカー

<!-- 🤖 AI生成: seqedit_c.html L1286–2248 のコード挙動から作成。ソースのコメントは参照せずコードで確認 -->
## 図の操作 (view interaction) 共通部品

### 定数・正規表現

| 名前 | 内容 |
|---|---|
| `NOTE` | `^note\s+(left(?:\s+of)?\|right(?:\s+of)?\|over)\s+([^:]+?)\s*:\s*(.*)$` (大文字小文字無視) |
| `BSTART` | `^(loop\|alt\|opt\|par\|critical\|break\|rect\|group)\b` (i)。ブロック開始行 |
| `BANY` | `^(box\|loop\|alt\|opt\|par\|critical\|break\|rect\|group)\b` (i)。深さ計算用 (box 含む) |
| `BLOCKS` | `loop,alt,opt,par,critical,break,rect` |
| `MSG_END_HIT=18` / `SELF_END_HIT=12` / `NOTE_EDGE_HIT=10` | 端点判定距離 (SVG 座標、L438 定義) |
| `PART_KINDS` | participant, actor, boundary, control, entity, database, collections, queue |
| `PART_KW_RE` | `^(\s*(?:create\s+)?)(PART_KINDS)\b` (i) |

### 行配列取得・解析/生成

- `getL()`: ブロック編集中 (`curBlk`) なら `curBlk.L` のコピー、それ以外はテキストエリア全体を `\n` 分割。
- `msgP(l)` メッセージ行解析 → `{ind,f,a,act,t,x,sp}`
  - PlantUML: `PUML_MSG` 照合。f/t は外側の `"` を除去。矢印は `PUML_TO_MMD_ARR` で Mermaid 形式へ (未定義なら `->>`)。活性化 `++`→`+`、`--`→`-`。x=テキスト。
  - Mermaid: `MSG_SP` 照合。`sp` に元の空白を保持 (b: 送信元と矢印の間 / sa: 矢印と活性化記号の間 / st: 宛先の前 / bc: コロン前 / ac: コロン後)。
- `msgS(o)` 生成
  - PlantUML: `${ind}${f} ${MMD_TO_PUML_ARR[a]||'->'} ${t}${' ++'|' --'|''}${x!=null?' : '+x:''}`
  - Mermaid: `${ind}${f}${sp.b}${a}${act?sp.sa:''}${act}${sp.st}${t}${x!=null? sp.bc+':'+(sp.ac??' ')+x :''}`。sp 無しは `{b:'',sa:'',st:'',bc:'',ac:' '}`。
- `noteP(l)` → `{ind,pos,ps,x}`。pos は `left…`→`left of`、`right…`→`right of`、他→`over`。ps はカンマ分割・trim・外側 `"` 除去。
- `noteS(o)`: `${ind}${Puml?'note':'Note'} ${pos} ${ps.join(Puml?', ':',')}: ${x}`
- `blockEnd(L,n)`: n から走査、BSTART で d++、`end` で d--、d≤0 でその行。無ければ最終行。
- `lastContent(L)`: 末尾から空行と `@enduml` 行を飛ばした最後の行 (最小 0)。
- `topIndent(L)`: `sequenceDiagram/@startuml/@enduml` 以外の最初の非空行のインデント。無ければ PlantUML `''`、Mermaid 2 空白。
- `headEnd(L)`: ヘッダ部 (宣言部) の終了行+1。`sequenceDiagram|@startuml` の次行から走査し、空行は飛ばし、
  - `box` → inBox、`end`/`end box` (inBox 中) → 抜ける、inBox 中の `participant|actor|%%|'` → 継続
  - inBox 外の `title|autonumber|participant|actor|skinparam|hide|scale|%%|'` → 継続
  - それ以外で停止。返値は最後に継続扱いした行+1。
- `headerPos(L)`: `sequenceDiagram|@startuml` 行の index。

### flash / rewrite

- `flash(msg)`: dryRun 中は無効。`#st` に表示し 2200ms 後に消去。
- `rewrite(L,selLine,editLine)`:
  1. `v=L.join('\n')`、比較元 o はブロック編集中なら該当範囲 `ta.value.slice(c0,c1)`、他は全文。同一なら false。
  2. `parse(v).errors.length > model.errors.length` なら flash「⚠ その操作は構文が崩れるため中止」で false。
  3. `pendingSel=selLine??null`、`pendingEdit=editLine??null`。
  4. 先頭・末尾の共通部分を除いた最小差分区間で `edit(c0+a, c0+eo, 差分)`。true。
- `edit` は dryRun 中、実編集せず `dryRun.full`(結果全文)、`dryRun.delta`(長さ差)、`dryRun.sel`(pendingSel) を記録 (L1134)。

### 座標・ヒット補助

- `svgPt(e)`: client 座標を SVG の `getScreenCTM().inverse()` で SVG 座標へ。
- `nearestPart(x,lim=∞)`: `geo.x` (参加者中心 x) のうち |差| が lim 未満で最小の index。無ければ -1。
- `overlay(html)`: SVG 末尾の `g#ov` (pointer-events none、無ければ生成) の innerHTML を差替え。
- `geo.ys`: 図の各項目の `{line,y[,ay]}` 列 (上→下)。`y` は項目の上端。`ay` は矢印の y で、通常のメッセージ (L947 `ys[ys.length-1].ay=drawMsg(...)`) と destroy 直後のメッセージ (L929、y=× 位置、ay=矢印の y) に付与。create 直後メッセージは別項目 y=msgY。
- `dropTarget(y,a,b)`: ドラッグ種別 `drag.kind==='bstart'` かつ `ay` 有りなら `ay`、他は `y` を基準とし、基準 > y かつ行が a..b 外の最初の項目。
- `dropPartTarget(y,ln)`: `(ay??y) > y-6` かつ `line!==ln` の最初の項目。
- `innerBlockAt(cx,cy)`: `.el[data-kind=bstart] .bbody` の各矩形 (client 座標) のうち点を含み面積最小のものの `data-line`。無ければ null。
- `addAt(y,txt,ed=true)`: `nx = geo.ys` の y>指定y の最初の項目。`nx.line < headEnd` なら headEnd-1 行の後に挿入、nx 有りなら nx.line の前、無ければ末尾に挿入。挿入行は編集開始 (ed)。
- `rangeOf(n)`: n 行が BSTART なら `[n, blockEnd]`、他は `[n,n]`。
- `boxAtX(x)`: `geo.boxes` の `x0≤x≤x1` の最初。

## クリック / ダブルクリック

### click (#view)

- 無視条件: VIEW_MODE、直前ドラッグ (`drag.moved`)、カラーピッカー直後 (`justClosedColPop`)。
- 対象: `e.target.closest('.el')` の `data-line`。`.el` 外、またはクリック対象が `.bbody` の場合は `innerBlockAt(clientX,clientY)` (最小ブロック) の行。
- 行が `model.byLine[n]` に存在 → `select(n,false)`、テキストエリアのキャレット選択をその行全体 (`off[n]`〜`off[n]+L[n].length`) に設定、`reveal(n)` でスクロール。
- 該当無し → 選択解除 (`sel=null; applySel()`)。

### dblclick (#view)

- VIEW_MODE では無効。
- `.el` 上:
  - kind=`part` → `renamePart(pi,'label')`
  - kind=`bstart` かつ行 (trim) が `^(rect\b|group\s+#)` → カラーピッカー (rect) をカーソル位置に開く
  - kind=`pbox` かつ `splitBoxLine` のタイトル空 → カラーピッカー (box)
  - その他 data-line 有り → `startEdit(line)`
- 空白部 (参加者 1 名以上): `j=nearestPart(x)`、`k = j+1 < 参加者数 ? j+1 : max(0,j-1)`。`addAt(y, …)` で挿入:
  - Mermaid `${id_j}->>${id_k}: メッセージ`
  - PlantUML `${id_j} -> ${id_k} : メッセージ`

### contextmenu / wheel (参考、範囲外 L2439 / L2529)

- contextmenu: `.el` 上なら select、他は選択解除後メニュー表示。
- wheel: Ctrl/⌘ 時のみズーム (×1.1 / ÷1.1、0.1〜3)、カーソル位置固定でスクロール補正。詳細は該当パートの仕様参照。

## 参加者・box・ブロック編集関数

### reorderParts(L,from,to,allowAddTop=false,opt={}) → `{L,at}` / `{needConfirm,part}` / null

1. `hasTop(p)`: `!p.created`、または (Mermaid かつ create 項目有りかつ `p.line!=null && p.line!==create行`) = 先頭宣言を持つ。
2. 移動対象 fp が先頭宣言無し・`allowAddTop` false → `{needConfirm:true,part:fp}`。
3. `hp` = 先頭宣言有り参加者 (+ allowAddTop 時の fp)。fi=hp 内 index (無ければ null)。
4. 挿入先 ti = hp 対象のうち idx≠from かつ (`idx<to` または `to>from && idx===to`) の数。
5. 宣言行判定 `isDecl`: `^\s*(PART_KINDS)\s+\S`。boxKill = 全 box の開始行・end 行。
6. 挿入位置 pos = 最初の宣言行/box 行 (インデントもそこから)。無ければヘッダ行の後に続く `title|autonumber|%%|'` 行の後。
7. items: 各 hp に `{p, box, line}`。line は先頭宣言有りならその行 trim、無ければ生成
   - PlantUML `participant "${label}" as ${id}`
   - Mermaid `participant ${id}` (+ `as ${label}` ラベルが id と異なる場合)
8. box 所属決定:
   - `opt.boxOf(p)` 指定時: 戻り値が undefined 以外ならその box に上書き (box 端ドラッグ)。
   - `opt.box` 指定時: 移動体 mv の box = opt.box。その box に他メンバーがいて、前後どちらの隣もその box でなければ null (box 外)。
   - どちらも無し: mv の box が 2 名以上かつ前後どちらも同 box でない → null。
   - 共通: mv が box 外で前後が同一 box → その box へ編入。
9. 宣言行・box 行を除去した配列の pos に再構築して挿入。box 毎に `box…` 行 (元の行 trim)、メンバーは +2 空白、終端は PlantUML `end box` / Mermaid `end`。at=mv の新行。

### movePartY(L,i,y) 生成位置 (縦) 移動

- `y ≤ geo.top` (ヘッダ帯へ):
  - created でない、または create 行無し → null。
  - 先頭宣言が create 行と別に存在 → create 行削除のみ、at=p.line。
  - それ以外 → create 行を削除し `create ` を除いた宣言を `headEnd` 位置に topIndent で挿入。
- created で create 行有り → `moveRange(L,cl,cl,y)`。
- 先頭宣言参加者 (非 created): `dropPartTarget(y,p.line)` → ins=対象行 (無ければ lastContent+1)。直前の空行を遡る (p.line は除く)。headEnd 未満は headEnd。インデントは対象行 (+2 空白 if 対象が `end|else|and|option`)、他は topIndent。元宣言を削除し `create <宣言>` を挿入。

### isPartVert(pr,p) 縦方向判定

- created: `p.y ≤ geo.top` または (|Δy|>12 かつ |Δy|>|Δx|)
- 非 created: `p.y > geo.top` かつ |Δy|>|Δx|

### その他

| 関数 | 挙動 |
|---|---|
| `dedentInner(L,n,e)` | n+1..e-1 の非空行で n 行インデントからの最小超過量を除去 (超過なし行があれば何もしない) |
| `createBoxFor(i)` | box 無し・非 created のみ。`reorderParts(i,i)` で正規化後、対象行を +2 空白、前に `box rgba(59, 130, 246, 0.14) グループ` (PlantUML `box "グループ" #3B82F624`)、後に `end`/`end box`。選択・編集対象は box 行 |
| `unwrapBox(n)` | box の end 行 (不明時は以降最初の `end( box)?`) までを dedent、end 行と box 行削除 |
| `unwrapBlock(L,n)` | BSTART 行のみ。dedent、深さ 0 の `else|and|option` 行・end 行・開始行を削除 |
| `wrap(a,b,type)` | a..b 非空行 +2 空白、前に見出し、後に `end`。見出し: rect → Mermaid `rect rgb(240,240,240)` / PlantUML `group #2D5BB926`、他 → `${type} 条件` |
| `renamePart(i,what)` | 宣言行有りなら `startEdit(line,what)`、無ければ reorderParts で宣言生成後その行を編集 |
| `setPartType(i,type)` | created は create 行と先頭宣言行のキーワードを置換。他は reorderParts 後の行のキーワード置換 |
| `deletePart(i)` | 該当 id の宣言行、全員が対象の box 行/end、関与メッセージ・act・destroy 行を削除。Note は対象リストから除外 (全員なら行削除)。成功後、同 index (無ければ末尾) の参加者を選択 |
| `toggleAuto()` | autonumber 行の有無を反転 (ヘッダ直後に topIndent 付きで追加) |
| `addTitle()` | ヘッダ直後に `title タイトル` を追加し編集 |

## ドラッグ

### 開始 (pointerdown on #view)

- 無視: VIEW_MODE、左ボタン以外、geo 無し、インライン編集中 (`editEl`)、カラーピッカー表示中/直後。
- 状態 D: `{on,moved:false,sx,sy(SVG座標),mode,line,kind,copy:false,lp:null}`。mode 決定 (優先順):

| 対象 | mode | 付加情報 |
|---|---|---|
| `.lh` (ライフライン) | `new` | i=参加者 index |
| `.bedge` (box 端) | `bedge` | bi, side (`L`/`R`) |
| `.el[kind=part]` | `part` | i=pi |
| `.el[kind=msg]` 端点ハンドル `.mh` | `.mh` の `data-end` (`to`/`from`) | |
| msg ラベル (`data-lbl`) | `move` | |
| 自己メッセージ | \|x−x2\|≤12 → `to`、他 `move` | |
| 通常メッセージ | \|x−x2\|≤18 → `to`、\|x−x1\|≤18 → `from`、他 `move` | |
| `.el[kind=note]` | x≥x1−10 → `nR`、x≤x0+10 → `nL`、他 `note` | |
| `.el[kind=bstart]` の `.btop` | `btop` | a=b=line |
| `.el[kind=bstart]` 他 | `move` | |
| `bsep` / `bend` / `destroy` | `move` | |

- msg の固定端 `fx`: 自己メッセージは x1、`from` なら x2、他は x1。
- `move`/`note` は `[a,b]=rangeOf(line)` (ブロック開始なら end まで)。
- mode 未決定なら drag 開始しない。

### 移動 (pointermove)

1. `setDragCopy(ctrl||meta)` でコピー状態とカーソル更新。
2. 未開始時、始点からの距離 <5 なら無視。≥5 で `moved=true`、pointer capture。
3. オーバーレイ (#ov) 内容:

| mode | 表示 |
|---|---|
| `new` | 始点参加者 x → カーソル x の水平破線 (y=sy)、`nearestPart(x,40)` 有りでその縦ガイド |
| `to`/`from` | fx → カーソル x の水平破線 + 近傍 (40 以内) 参加者縦ガイド |
| `move`/`btop` | ブロック (kind=bstart) 以外: 全幅水平破線 at `dropTarget` の y−2 (無ければ geo.bottom)。ブロック: オーバーレイ無し、代わりに `#dropLine` をカーソルの clientY に表示 |
| `note` | \|Δy\|>12 なら挿入位置水平線 + 最寄り参加者縦ガイド |
| `nL`/`nR` | 最寄り参加者縦ガイド |
| `part` 縦 | y>geo.top: `dropPartTarget(y, create行|-1)` の `ay??y` (無ければ geo.bottom) に水平線。y≤top: geo.top に水平線 |
| `part` 横 | カーソル x の縦線、±30 幅帯、カーソル下に box があればその box 範囲枠 |
| `bedge` | `boxRangeFor` 結果の範囲 (L: `min(x,box.x1)`〜box.x1、R: box.x0〜`max(x,box.x0)`) 枠 + 新メンバーの縦ガイド |

4. rAF でライブプレビュー `dragPreview(p)` (直前要求はキャンセル)。`drag.lp` に最終座標保持。

### コピー (Ctrl / ⌘)

- 対象 mode: `move`, `note`, `to`, `from` (`btop`/`part`/`new`/`bedge`/`nL`/`nR` は不可)。
- keydown/keyup の Control/Meta でドラッグ中に切替、変化時は即プレビュー更新。
- 確定はドロップ時のキー状態で判定。

### カーソル (dragCursor)

| 条件 | cursor |
|---|---|
| copy | `copy` |
| move / btop | `ns-resize` |
| to / from / nL / nR / bedge | `ew-resize` |
| note | `move` |
| new | `crosshair` |
| part | (PlantUML かつ created) または isPartVert → `ns-resize`、他 `ew-resize` |

ドラッグ終了で解除。

### 終了 (pointerup / pointercancel → endDrag)

- copy 判定確定、`on=false`、カーソル解除、オーバーレイ・#ov・プレビュー・#dropLine 除去。
- 未移動なら終了 (クリック扱い)。`moved` は setTimeout 0 で false に戻す (直後 click 抑止)。
- pointercancel は反映なし。pointerup は `applyDrop(svgPt(e), getL(), false)`。

### ドロップ処理 applyDrop(p,L,dry)

| mode | 処理 |
|---|---|
| `new` | `j=nearestPart(x,40)`、無ければ中止。`addAt(sy, "${from}->>${to}: メッセージ")` (PlantUML `${from} -> ${to} : メッセージ`)。自己メッセージ可 |
| `to`/`from` | `j=nearestPart(x,40)`、msgP 失敗/j<0 で中止。t または f を置換。copy: 元行の直後に元インデント+生成行を挿入 (選択=新行)。非 copy: 行置換 |
| `move` | copy → `copyRange`、他 `moveRange`。null なら何もしない |
| `btop` | `moveRange(L,line,line,y)` (開始行のみ移動) |
| `note` | 下記 |
| `nL`/`nR` | 最寄り参加者 j で nR→hi=j / nL→lo=j (逆転時入替)。pos=`over`、ps=lo==hi ? [lo] : [lo,hi] |
| `bedge` | `boxRangeFor` → `reorderParts(L,ids[0],ids[0],false,{boxOf})`。boxOf: 範囲内→当該 box、元メンバーで範囲外→null、他 undefined。選択行は box 行 (同内容行を検索) |
| `part` | 下記 |

#### note

- copy: |Δy|>12 → `copyRange`、他 → 元範囲の直後に複製 (at=b+1)。
- 非 copy: |Δy|>12 → `moveRange` (null なら元位置のまま)。
- 横移動: `d = nearestPart(x) − nearestPart(sx)`。d≠0 なら対象参加者 index 群を d だけシフト (範囲 0..参加者数−1 にクランプ、群の幅保持)。位置種別 (left of/right of/over) は維持。
- 縦・横を一度に適用し rewrite (選択=at)。

#### part

1. `isPartVert` → `movePartY`。
2. 横: `to` = 自分以外で x < カーソル x の参加者数。カーソル下 box `nb`、現 box `curB`。`to===from && nb===curB` なら何もしない。
3. `reorderParts(L,from,to,false, nb!==curB?{box:nb}:{})`。
4. needConfirm (先頭宣言無しの created 参加者):
   - dry (プレビュー) → 何もしない。
   - PlantUML → flash「⚠ PlantUML では create 参加者を先頭宣言すると途中生成にならず上部配置されるため、左右移動はできません（上下ドラッグで生成位置を変更できます）」。
   - Mermaid → `showConfirmPop` (タイトル「⚠ 途中生成 (create) 参加者の位置指定 (互換性警告)」、説明: 公式 Mermaid では事前宣言による横位置指定は非サポートで重複 ID エラーとなる旨 + 「先頭に事前宣言 (participant <id>) を追加して指定位置に移動しますか？」、リスト: 対象参加者 `label (id)`、注記、ボタン「同意して移動する」「キャンセル」)。同意 → `reorderParts(L,from,to,true)` で反映 (box 指定なし)。

### boxRangeFor(bi,side,x)

- 現メンバー index の min=lo / max=hi。
- R: x>geo.x[hi] → hi+1 から右へ、x 未満の参加者を拡張 (created は飛ばす、他 box 所属で停止)。他 → hi>lo の間 geo.x[hi]>x なら縮小。
- L: 対称 (x<geo.x[lo] で左拡張、他は lo<hi の間 geo.x[lo]<x なら縮小)。
- 最低 1 名保証。ids = lo..hi の非 created。空なら null。

### copyRange(L,a,b,y)

1. `tg=dropTarget(y,a,b)`、ins=tg.line (無ければ lastContent+1)。
2. 直前が空行 (範囲外) の間 ins を遡る。
3. `ins<headEnd && a≥headEnd` → ins=headEnd。範囲内部 (a<ins≤b) → b+1。
4. インデント: tg が headEnd 以降 → tg 行インデント (+2 if tg が `end|else|and|option`)。他、ins が b+1 または a → 元 a 行インデント。他 topIndent。
5. 範囲を最小インデント基準で再インデントし挿入。at=ins。

### moveRange(L,a,b,y)

1. ins 算出は copyRange 1–3 と同じ (ただし内部判定は `a ≤ ins ≤ b+1` で null = 移動なし)。
2. ブロック開始行単独 (`isBStart`) の追加検証 (null = 拒否):
   - lim = 対応 end、ただし深さ 0 の最初の `else|and|option` があればその行。
   - ins > lim → 拒否。
   - 下方向で ins..lim−1 に非空行が無い (中身が空になる) → 拒否。
   - 上方向: a−1..ins を遡り end で +1・BSTART で −1、負になる/最終 ≠0 → 拒否。
   - 下方向: a+1..ins−1 で BSTART +1・end −1、負/≠0 → 拒否。
3. インデント: isBStart または単独の `end|else|and|option` 行 → 元行インデント維持。tg が headEnd 以降 → tg 行 (+2 if 区切り/end)。他 topIndent。
4. 範囲除去、at = ins>b ? ins−行数 : ins。
5. isBStart 時の境界行調整 (end は固定):
   - 上へ (at<a): 元位置直前が空行なら削除。at..a−1 の非空行を +2 空白 (ブロック内へ)。
   - 下へ (at>a): 元位置直前が空行・その前が非空・a−1>headEnd・深さ 0 なら空行削除。元位置が空行なら削除。a..at−1 で `ind+2空白` 始まりの行を 2 空白戻す。
6. 単独 `end` 行の移動:
   - 下へ: 元位置の空行を削除、a..at−1 の非空行を +2 空白。
   - 上へ: at..a−1 の `ind+2空白` 行を 2 空白戻す。
7. 挿入後、空行セパレータ整理: 位置 k ∈ {at, at+n, 元位置} を降順で
   - 前後とも空行 → 1 行削除。
   - 前後とも非空、深さ 0 (BANY で +1、`end( box)?` で −1)、かつ (前が `end( box)?` または 後が BSTART) → 空行挿入。
8. 戻り値 `{L,at}` (選択行 at)。

## ライブプレビュー

- `dragPreview(p)`:
  1. pendingSel/Edit を退避、`dryRun={}` で `applyDrop(p,getL(),true)` を実行 (edit は記録のみ、flash 抑止)。例外・結果無しはプレビュー除去。
  2. 結果範囲を parse、エラー増加なら除去。`layout` 失敗も除去。
  3. 前回と同テキストなら何もしない。
  4. `#dragPv` (stage 内、view と同位置・同最小サイズ) に新 SVG を描画。`res.sel` 行の `.el` に `sel` クラス。
  5. FLIP: 旧表示 (前回プレビュー、無ければ元図) と新図の要素をキー対応 (`life|pid` / `part|id` / `kind|行内容trim`、同キーは出現順 `#n`)。新規要素は opacity 0 から、移動要素は軸ごとに「左右 (上下) 辺の移動量のうち絶対値の小さい方」を画面倍率で割った translate から 0.3s で戻す。合計移動量 ≤0.5px は無し。位置計測は `.mh` 子要素を除外した外接矩形。
- `#dropLine`: ブロック (bstart) の move/btop 時、カーソル clientY に全幅の水平線 (stage スクロール考慮)。

## カラーピッカー (box / rect)

### 起動

- dblclick (前述) → `openColorPicker(n,x,y)`。インライン編集終了・メニュー非表示。
- kind: `byLine[n].k==='pbox'` → `pbox`、他 `rect`。
- 現在色: pbox → `splitBoxLine(raw).color`。rect → 行から `rect|group` を除いた残り (PlantUML は `pumlHexToRgba`)。
- 状態: `{n,kind,origL,origErrs,origCol,cur,h(彩度0時 217),s,v,a,fmt}`。fmt は現在色が `hsl(a)` 始まりなら `hsla`、他 `rgba`。
- タイトル「box の背景色」/「rect の背景色」、クリアボタン「既定色」(pbox) /「透明」(rect)。
- 表示位置: クリック座標、画面内 (4px 余白) にクランプ。SV 領域にフォーカス。
- EyeDropper API 有無でスポイトボタン表示。

### splitBoxLine(rawLine) → `{ind,color,rawTitle}`

- `box` 除去後空 → 色・タイトル無し。
- PlantUML: `"title" [#color]` / `#color ["]title["]` / `title #color` / タイトルのみ。色は pumlHexToRgba で変換。
- Mermaid: 先頭が関数形 `name(...)` かつ CSS 色 → 色、残りタイトル。他、先頭トークンが CSS 色 → 色。他は全体タイトル。
- `isCssColVal(c)`: `transparent`、または `#` 始まり/数字のみ以外で `CSS.supports('color',c)`。

### parseColRGBA(col,kind) → `{r,g,b,a,css}`

- 既定 alpha defA: rect 0.35 / pbox 0.22。
- 空: rect → 透明 (59,130,246,a0)。pbox → CSS 変数 `--box` (無ければ `#eaf0fc`) の RGB、a=0.45。
- `transparent` → (59,130,246,0)。無効色 → (59,130,246,defA)。
- `#hex(3/4/6/8)` / `rgb(a)(整数,…)` は直接解析 (alpha 無しは defA)。
- その他は canvas 1px 描画で RGB 取得。alpha は式に alpha を含む場合 (`rgba/hsla(`, `/`, 4 引数 rgb/hsl, #4/#8 桁) のみ画素値、他 defA。
- a は 0..1 クランプ、css は `rgba(r, g, b, a小数2桁)`。

### 操作

| UI | 動作 |
|---|---|
| SV 正方形 | x→s、(1−y)→v。矢印キー ±0.02 (Shift ±0.1) |
| 色相バー | x→h (0–360)。←→ ±2° (Shift ±15°)、循環 |
| 不透明度バー | x→a。←→ ±0.02 (Shift ±0.1) |
| 数値欄 4 つ | RGBA 時 R/G/B (0–255)、HSLA 時 H(0–360)/S%/L%、4 つ目 A% (0–100)。整数丸め・クランプ、非数値なら無視。Enter=適用、Esc=キャンセル |
| 形式ボタン | RGBA ⇄ HSLA 切替し再出力 |
| テキスト欄 | CSS 色 (pbox は空も可) なら即反映、他は不正表示のみ。Enter=適用、Esc=キャンセル |
| 比較プレビュー (旧/新) | クリックで元色へ戻す |
| スポイト | 取得色の RGB を設定。a が 0 なら rect 0.22 / pbox 0.16 に |
| クリア | pbox → `''` (色指定削除)、rect → `transparent` |
| スウォッチ 16 種 | COL_PRESETS の値をそのまま適用 (現在値と一致するものを選択表示) |
| ヘッダドラッグ | ポップアップ移動 (画面内クランプ、ボタン上は除外) |
| ×/キャンセル/Esc | 破棄 |
| 適用 / ポップ外 pointerdown | 確定 |

- COL_PRESETS: `rgba(59, 130, 246, 0.14)`, `rgba(99, 102, 241, 0.14)`, `rgba(139, 92, 246, 0.14)`, `rgba(236, 72, 153, 0.13)`, `rgba(239, 68, 68, 0.13)`, `rgba(245, 158, 11, 0.15)`, `rgba(16, 185, 129, 0.16)`, `rgba(6, 182, 212, 0.15)`, `rgba(59, 130, 246, 0.30)`, `rgba(16, 185, 129, 0.30)`, `rgba(245, 158, 11, 0.28)`, `rgba(100, 116, 139, 0.15)`, `lightblue`, `lavender`, `rgba(59, 130, 246, 1)`, `transparent`。
- HSV 操作時の出力 `formatHSVA`: a≤0 → `transparent`。a≥1 → 1、他小数 2 桁。`rgba(r, g, b, a)` または `hsla(h, s%, l%, a)` (整数丸め)。
- 値読込 `loadValToState`: 彩度 0 なら h 維持、明度 0 なら s 維持。
- 変更毎のプレビュー `previewCol`: 元行配列の n 行を formatColorLine で置換して parse。エラーが開始時以下なら model 差替え・再描画 (テキスト未変更)。

### 確定時のソース書換 formatColorLine(kind,rawLine,col)

| 言語 | kind | 出力行 |
|---|---|---|
| Mermaid | pbox | `${ind}box[ ${col}][ ${title}]` (色空なら色省略) |
| Mermaid | rect | `${ind}rect ${col||'transparent'}` |
| PlantUML | pbox | `${ind}box[ "${title}"][ ${hex}]` (タイトル内改行→空白、`"`→`\"`) |
| PlantUML | rect | `${ind}group ${hex||'#transparent'}` |

- PlantUML 色 `colToPumlHex`: 空→`''`、transparent / a≤0 → `#transparent`、a<0.995 → `#RRGGBBAA`、他 `#RRGGBB` (大文字)。
- 確定: 行が変化した場合のみ `rewrite(L2,n)` (選択=n)、無変化・キャンセルは `update()` で元表示へ復帰。
- ポップ外クリックで閉じた直後 400ms は `justClosedColPop` により図クリック・ドラッグを抑止。

## 不明点

- `.lh` `.bbody` `.btop` `.bedge` `.mh` の描画範囲・寸法は layout 側 (本範囲外)。
- `--box` CSS 変数の値は本範囲外。

# 第4部 メニュー・キー操作・ツールバー・ファイル入出力・記法変換・永続化

<!-- AI: 生成文書 (seqedit_c.html L2249–3338 および参照箇所のコードから抽出) -->

## コンテキストメニュー

### 共通基盤

| 項目 | 仕様 |
|---|---|
| 要素 | `div#menu` を body 末尾に生成。`showMenu(x,y,items,ctx)` で中身を再構築 |
| 項目表現 | `'-'` = `<hr>` / `{t,f,on,dis,tip}` = ボタン / `{sw,op,t,on,f}` = 色見本ボタン / `{html,tip,...}` = アイコンボタン (内部生成 SVG) / `{h,row:[...],cls}` = 見出し付き横並び行 / `{h,sw2:{l,r,right,dis,f}}` = 向きスイッチ行 |
| `on` | ボタンに `on` クラス (現在値表示) |
| `dis` | `disabled` |
| `tip` | `title` と `aria-label` に設定 |
| 色見本 `sw` | `title` = `t` または色値 または「既定色」。色 `''` は既定色 (`var(--box)`) 表示 |
| 位置 | (x,y) を基準に、ビューポート内に 4px 余白で収まるようクランプ |
| ピン留めボタン | `ctx` 指定時 (=図の右クリックメニュー) のみ右上に表示。ツールバー「保存 ▾」メニューには無し |
| ピン状態 | `menuKeep`。localStorage `seqedit.menuPin` (`'1'`/`'0'`) に保存・起動時復元。title: ON「ピン留め中: 項目を選んでもメニューを閉じない (クリックで解除)」/ OFF「ピン留め: 項目を選んでもメニューを閉じない」。`aria-pressed` 連動 |

### 項目実行 `menuRun(f)`

- ctx 無し or ピン OFF: メニューを閉じてから `f()` 実行
- ピン ON: `menuBusy=true` で `f()` 実行 (この間の `update()` ではメニューを閉じない)
  - 戻り値が Promise (非同期処理: 記法変換等) → 閉じる
  - それ以外 → `reopenMenu(ctx)` で再構築
- `reopenMenu`: インライン編集中 (`editEl`)・カラーポップ表示中・確認ダイアログ表示中 → 閉じる。表示直後 200ms はスクロールで閉じない (`menuHold`)
  - 選択 `sel` あり → `data-line=sel` の `.el` (ラベル要素除く) のうち元の kind と同じもの、無ければ先頭
  - 選択無しで参加者メニュー → 同 ID の参加者要素を再検索
  - 空き領域メニュー → 同座標で空き領域メニュー再生成
  - 対象無し → 閉じる

### 閉じる条件

| 契機 | 動作 |
|---|---|
| document pointerdown (capture) でメニュー外 | 閉じる。カラーポップ外なら `closeColPop(true)` (確定して閉じる) |
| keydown Escape (window) | 閉じる + `closeColPop(false)` (取消) |
| `#stage` スクロール | `menuHold` 経過後なら閉じる。sticky ヘッダ同期 |
| `update()` 実行時 | `menuCtx` があり `menuBusy` でなければ閉じる (メニュー外操作で図が変わった場合) |

### 開く契機

| 契機 | 条件 | 動作 |
|---|---|---|
| `#view` contextmenu | VIEW_MODE でない、model・geo あり | 既定動作抑止。`.el` 上なら `data-line` を選択 (`select(n,false)`)、それ以外は選択解除。`menuFor(g, SVG座標, client座標)` |
| `#stage` contextmenu | 対象が stage 自体か view 自体、model あり | 空き領域メニュー (SVG座標 p=null) |

- ライフライン (`line.life` / `rect.lh`) は `.el` でないため空き領域メニュー扱い
- 選択色のクイック見本で使う 🎨 / カラーピッカー位置: 右クリック client 座標 (無ければ 120,120)

### 種別別メニュー (`menuFor`)

判定順: `data-kind` が `pbox` → `destroy` → `part` → 行種別 `k` が `msg` → `note` → `block`かつ kind `bstart` → `block` → `end` → `title` → `act` → それ以外 (空き領域)。

共通末尾 `tail` (行番号 n がある場合のみ、msg/note で使用):
`-`、「複製」(範囲 `rangeOf(n)` の行群を直後に複製、複製先先頭を選択)、「削除」(範囲を削除、選択解除)。`rangeOf`: ブロック開始行ならブロック終端まで、それ以外は 1 行。

`囲む` 行 (wrapRow): 見出し「囲む」、ボタン `loop alt opt par critical break rect` → `wrap(範囲先頭, 範囲末尾, 種別)`。

#### Group (box、kind `pbox`)

1. 「Group 名・色を編集」→ `startEdit(n)`
2. 「🎨 カラーピッカーで色変更...」→ カラーピッカー
3. 行「色 (クイック選択)」→ 下記クイック色 + 「既定色」(色指定削除)
4. `-`
5. 「Group を解除」→ `unwrapBox(n)`

#### クイック色行 (pbox / rect 共通)

| 名称 | 値 |
|---|---|
| ブルー | `rgba(59, 130, 246, 0.14)` |
| エメラルド | `rgba(16, 185, 129, 0.16)` |
| アンバー | `rgba(245, 158, 11, 0.15)` |
| レッド | `rgba(239, 68, 68, 0.13)` |
| バイオレット | `rgba(139, 92, 246, 0.14)` |
| シアン | `rgba(6, 182, 212, 0.15)` |
| 透明 | `transparent` |
| 既定色 (pbox のみ) | `''` |
| 🎨... | カラーピッカーを開く |

- title: `名称: 値` (既定色は名称のみ)
- `on`: 現在色と小文字比較で一致
- 実行: `formatColorLine(kind, 行, 値)` で行を書換え (記法変換は formatColorLine 側)

#### destroy マーカー (kind `destroy`)

「削除」→ `deleteLine(n)` のみ。

#### 参加者 (kind `part`)

1. 「表示名を変更」→ `renamePart(i,'label')`
2. 「ID を変更 (<現ID>)」→ `renamePart(i,'id')`
3. 行「種別」: Mermaid = `participant` `actor`、PlantUML = `participant actor boundary control entity database collections queue`。on = PlantUML かつ宣言キーワード `P.kw` があればそれ、無ければ actor/participant。→ `setPartType(i,種別)`
4. 行「並び」: 「← 左へ」(無効: 途中生成 or 先頭)、「右へ →」(無効: 途中生成 or 末尾) → `reorderParts` 後 rewrite
5. Group 作成項目 (いずれか 1 つ)
   - 途中生成: 「Group を作成（途中生成は不可）」無効、tip「途中生成 (create) の参加者は Group に入れられません」
   - 所属済み: 「Group を作成（所属済み）」無効、tip「すでに Group に所属しています (Group の左右端のドラッグで範囲変更、Group 名の右クリックで編集・解除)」
   - それ以外: 「Group を作成」→ `createBoxFor(i)`
6. 「末尾で破棄 (destroy) を追加」(無効: 破棄済み) → 末尾に `destroy <ID>` 挿入 (編集開始なし)
7. `-`
8. 「削除（関連する矢印も削除、Note の対象から除外）」→ `deletePart(i)`

#### メッセージ (行種別 `msg`)

1. 「文言を編集」→ `startEdit(n)`
2. 行「矢印」(cls `arr`): 矢印種別ボタン群。アイコンは実際の自己呼出/向きに合わせ描画、tip は `arrowTip`、on = 現矢印。実行で矢印のみ置換
   - Mermaid: 16 種 `->> -->> -> --> -x --x -) --) <<->> <<-->> <- <-- <<- <<-- (- (--`
   - PlantUML: 往復変換で同一になるもののみ 12 種 (`-> --> <- <--` を除外)
   - tip 書式: `{実線|破線}・{双方向|塗り矢印|開矢印|✕終端|矢じり無し}（用途）{・左折返し|・右折返し|・逆向き}  記法: {表記}` (用途: 双方向同期/双方向ストリーム/同期呼出/応答/非同期送信/非同期応答/失敗/破棄/エラー通知。PlantUML では表記を PlantUML 矢印で表示)
3. 行「活性化」: 「なし」(act='')、「+ 宛先ON」(PlantUML「++ 宛先ON」, act='+')、「- 送信元OFF」(PlantUML「-- 送信元OFF」, act='-')
4. 向きスイッチ行
   - 見出し: 自己呼出「折返し」、通常「方向」
   - 左ラベル/右ラベル: 自己呼出「左折返し」/「右折返し」、通常「← 逆方向」/「順方向 →」
   - 右状態: 自己呼出 = 逆向き矢印でない、通常 = (逆向き矢印なら -1 else 1)×(宛先が送信元より左なら -1 else 1) > 0
   - 無効: 自己呼出かつ REV_PAIR 無し (双方向矢印)。つまみ title「この矢印は切替できません」/「クリックで切替」、`role=switch`・`aria-checked`
   - 動作: 自己呼出かつ REV_PAIR あり → 矢印を REV_PAIR へ置換 (`->>`⇔`<<-`、`-->>`⇔`<<--`、`->`⇔`<-`、`-->`⇔`<--`、`-)`⇔`(-`、`--)`⇔`(--`)、それ以外 → 送信元と宛先を入替
   - ラベルクリック: 現状と異なる側なら切替実行、同じ側なら (ピン留め中以外) 閉じるのみ。つまみクリックは常に切替
5. 「囲む」行
6. 「下に Note を追加」→ 直後に挿入・編集開始。Mermaid `Note over F,T: メモ` / PlantUML `note over F, T : メモ` (自己呼出は単一参加者)
7. 「下にメッセージを追加」→ 直後に逆向き応答。Mermaid `T-->>F: 応答` / PlantUML `T --> F : 応答`
8. tail (複製・削除)

#### Note (行種別 `note`)

1. 「文言を編集」
2. 行「位置」: 「左」(left of)・「上」(over)・「右」(right of)。over 以外にすると対象参加者を先頭 1 名に縮約
3. 「囲む」行
4. tail

#### ブロック開始行 (行種別 `block` かつ kind `bstart`)

- 種別判定: 行頭語。`rect` または PlantUML `group #...` → rect、それ以外の `group` → opt 扱い
- 先頭部
  - rect: 「🎨 カラーピッカーで色変更...」、「色テキストを編集」、クイック色行 (現在色: PlantUML は Hex→rgba 変換値)
  - 他: 「条件を編集」
- 行「種別」: `loop alt opt par critical break rect`、on=現種別
  - 変更先が alt/par/critical: 直下レベル (ネスト深さ 0) の区切り行 `else|and|option` の語を変更先に合わせ置換 (Mermaid: alt=else, par=and, critical=option / PlantUML: すべて else)
  - 変更先がそれ以外: 直下レベルの区切り行を削除
  - 開始行書換え: rect へ → Mermaid `rect rgba(45, 91, 185, 0.15)` / PlantUML `group #2D5BB926` (インデント維持)。rect から他へ → `<種別> 条件`。他→他 → 先頭語のみ置換
- 「<区切り語> を追加」: 区切り語 = PlantUML は else、Mermaid は par=and / critical=option / 他=else。alt/par/critical 以外は無効。ブロック end 行の直前に `<区切り語> 条件` を挿入し編集開始
- 「囲む」行
- `-`
- 「複製」(ブロック全体)、「削除」(`unwrapBlock`: 枠のみ削除し中身残す)、「削除(内容含む)」(ブロック全体削除)

#### その他行種別

| 種別 | 項目 |
|---|---|
| block (区切り `else/and/option` 行) | 「条件を編集」、`-`、「削除」 |
| end | 「下端を上下ドラッグで範囲変更」(無効のみ) |
| title | 「タイトルを編集」、「削除」 |
| act (activate/deactivate 行、活性バー) | 「削除」 |

#### 空き領域 (上記以外)

1. 「参加者を追加」→ `addParticipant`
2. 参加者があり SVG 座標 p がある場合のみ (j = x 最寄り参加者、k2 = j+1 が存在すれば j+1、無ければ max(0,j-1)、新 ID = `P<参加者数+1>` から未使用まで増加)
   - 「ここにメッセージを追加」Mermaid `Pj->>Pk2: メッセージ` / PlantUML `Pj -> Pk2 : メッセージ`
   - 「ここに Note を追加」Mermaid `Note over Pj: メモ` / PlantUML `note over Pj : メモ`
   - 「ここに途中生成 (create) を追加」Mermaid `create participant <nid> as 新規` / PlantUML `create participant "新規" as <nid>`
   - 「ここで <Pj> を破棄 (destroy)」(無効: 破棄済み) → `destroy Pj` (編集開始なし)
   - 挿入位置 `addAt(y)`: y より下の最初の行がヘッダ部内ならヘッダ末尾の後、あればその行の前、無ければ末尾
3. `-`
4. 「タイトルを追加」(タイトル未設定時のみ) → ヘッダ直後に `title タイトル` 挿入・編集
5. 「自動採番」(on = autonumber あり) → `toggleAuto`
6. `-`
7. 「🔄 このブロックを PlantUML 記法に変換...」(Mermaid 時) / 「🔄 このブロックを Mermaid 記法に変換...」(PlantUML 時) → `switchBlockSyntax`

## ソース欄 (textarea) 連携

### Markdown ブロック検出正規表現 `MD_BLK_RE`

`/^([ \t]*)(`{3,}|~{3,})[ \t]*(mermaid|plantuml|puml)\b[^\n]*\n([\s\S]*?)^\1\2[ \t]*\r?$/gm`

- 開始フェンス: 任意インデント + 3 個以上の ` または ~ + 言語タグ (小文字のみ一致)
- 終了フェンス: 開始と同一インデント・同一フェンス文字列 + 空白のみ
- シーケンス図判定 `isSeqBlockMatch`: mermaid は本文に行頭 `sequenceDiagram` を含む場合のみ。plantuml/puml は常に対象

### キャレット追従

- textarea の keyup / click / mouseup → `followCaret`
  1. `syncBlockFromCursor` (Markdown 時): キャレットがシーケンス図ブロック (フェンス含む) 内ならそのブロック。どれにも入らない場合、各ブロックの「直前見出し開始 (前ブロック終端以降の最後の `#`〜`######` 見出し行、無ければフェンス開始) 〜 フェンス終端」範囲にあればそのブロック。対象が変われば `doc.idx` 更新・選択解除・再描画・ブロック一覧更新
  2. `curLine()`: キャレット行。Markdown 時はブロック内相対行 (範囲外は null)
  3. その行が図要素なら選択、それ以外は選択解除
- scroll: ハイライト・エラー表示・行番号を同期
- input: 図を再解析・描画 (`update`)。inputType が `history*` (ブラウザの取消/やり直し) の場合、選択を末尾に畳み、`docSnaps` から同一文面の doc 状態を復元しブロック一覧更新
- Tab キー: 既定動作抑止、半角空白 2 個を `insertText` (取消可能)

### グローバルキー (document keydown)

VIEW_MODE では全て無効。

| キー | 条件 | 動作 |
|---|---|---|
| Ctrl/⌘+S | 常時 (textarea 内でも) | 既定抑止、インライン編集確定、カラーポップ確定、`saveFile()` |
| (以下) | カラーポップ表示中、またはフォーカスが TEXTAREA/INPUT/SELECT | 無処理 |
| Ctrl/⌘+Z | | textarea へ一時フォーカス (スクロール維持) → `execCommand('undo')` → blur |
| Ctrl/⌘+Y、Ctrl/⌘+Shift+Z | | 同上で `redo` |
| Delete、Ctrl/⌘+X (Shift/Alt なし) | 選択あり | 既定抑止、`deleteLine(sel)` (クリップボード不使用) |
| Escape | | 選択解除 |

- 別リスナー: Escape でメニュー閉じ + カラーポップ取消 (VIEW_MODE でも動作)。確認ダイアログ表示中の Escape はキャンセル

### `deleteLine(n)` (削除と次選択)

| 行種別 | 動作 |
|---|---|
| part | `deletePart` |
| pbox | `unwrapBox` |
| pboxend | flash「box 行から解除できます」のみ |
| block (開始行) | `unwrapBlock` (中身保持) |
| その他 | 行を削除 (最終行以外は改行ごと、最終行は直前改行ごと、唯一行は内容のみ) |

- 削除後 `selectNear(n)`: n 行から上方向に最初の図要素行を選択 (削除で詰まるため n 行=元の次要素)。無ければ選択解除。連続削除可能

### `edit(a,b,txt)` (共通テキスト置換)

- textarea にフォーカスして範囲選択 → `execCommand('insertText'|'delete')` (ブラウザ取消履歴に載る)。失敗時 `setRangeText` + input イベント
- 元々フォーカスが無ければ blur・スクロール復元、選択行を表示範囲へ

## ツールバー

| 要素 | 表示 | 動作 |
|---|---|---|
| `#cAuto` checkbox「autonumber」 | 編集モードのみ | 状態と model が異なれば `toggleAuto` (autonumber 行を削除、無ければヘッダ直後に挿入)。blur、model に合わせ再設定。`update()` 毎に同期 |
| `#bZm`「−」 | 常時 | zoom −0.1 |
| `#zv`「NN%」 | 常時 | 倍率サイクル (下記) |
| `#bZp`「＋」 | 常時 | zoom +0.1 |
| `#bCompact` | 常時 | コンパクト表示切替。URL `?c` を `replaceState` で付け外し、再描画。`aria-pressed`・title 切替 |
| `#fn` | 編集モードのみ | ファイル名表示 (下記) |
| `#sBlk` select | 図ブロック 2 個以上時のみ | 編集対象ブロック切替 |
| `#bEdit` | 表示モードのみ | `?e` を付与して遷移 |
| `#sLang`「記法: Mermaid / 記法: PlantUML」 | 編集モードのみ | 記法変換 `switchBlockSyntax` |
| `#bSample`「Demo」 | 編集モードのみ | デモ読込 |
| `#bOpen`「開く」 | 編集モードのみ | ファイルを開く |
| `#bReload`「再読込」 | 編集モード・ファイル名あり時 | 再読込 |
| `#bSave`「保存 ▾」 | 編集モードのみ | 保存メニュー |
| `#bView` | 編集モードのみ | 表示モードへ遷移 |

### ズーム

- 範囲 0.1〜3。`setZoom` で `#zv` 更新・再描画。サイクル外からの変更でサイクル状態リセット (`step=0, orig=現倍率`)
- 全体表示倍率 `fitZoom` = min((stage幅−24)/図幅, (stage高−24)/図高) を 0.1〜3 にクランプ
- `#zv` クリック
  - step0: orig=現倍率。100% と差 ≥0.005 なら 100% (step1)、既に 100% なら全体表示 (step2)
  - step1: 全体表示 (スクロール 0,0、step2)
  - step2: orig が現倍率と異なり (>0.005) かつ orig≠100% なら orig へ (step0)、それ以外 100% (step1)
- Ctrl/⌘+ホイール (stage 上): 既定抑止 (ブラウザズーム防止)、インライン編集確定、上で ×1.1 / 下で ÷1.1、カーソル位置の図座標を固定するようスクロール補正 (上余白 12)

### ソース欄幅

- `#split` を左ボタンドラッグ: 幅 = max(160, min(main幅−200, カーソルX−main左))
- 終了時 localStorage `seqedit.w` に保存、起動時復元

### テーマ

- OS の `prefers-color-scheme: dark` 変化で再描画のみ。`theme='auto'` 変数は本範囲で未使用。`data-theme` 属性を JS で設定する処理は本範囲に無し (HTML 書出し時に除去のみ)

### 表示/編集モード

- `VIEW_MODE` = URL クエリに `e` が無い。表示モード: body に `view-only`、textarea 読取専用、編集系 UI 非表示、ヘッダはマウスがヘッダ矩形から 60px 以内で表示 (ページ外で非表示)
- `setQueryFlag(url,k,on)`: クエリ k を付け外し、`?c=`/`?e=` の `=` を除去した URL を返す
- 「編集」(`#bEdit`): 現 URL に `?e` 付与して遷移 (ハッシュ維持)
- 「表示」(`#bView`): インライン編集確定・カラーポップ確定・保存タイマ破棄 → (埋込データ無し時) localStorage `seqedit.src`/`seqedit.doc` に即時書出し → ハッシュ `#z=<圧縮>` (CompressionStream 無し/失敗時 `#src=<encodeURIComponent>`) を作成 → 旧ハッシュ除去・`?e` 除去 (`?c` 維持) の URL + 新ハッシュへ遷移

### 参加者追加 `addParticipant`

- 図ブロックの無い Markdown: 末尾 (改行補完、本文ありなら空行 1 つ) に fenced ブロック追加、idx=0、1 行目選択・編集開始
  - Mermaid: ```` ```mermaid\nsequenceDiagram\n  participant P1 as 新規\n``` ````
  - PlantUML: ```` ```plantuml\n@startuml\nparticipant "新規" as P1\n@enduml\n``` ````
- それ以外: 新 ID `P<参加者数+1>` から未使用まで増加。宣言 Mermaid `participant <id> as 新規` / PlantUML `participant "新規" as <id>`
  - 挿入基準 = ヘッダ部末尾行。ヘッダ無しなら `sequenceDiagram|@startuml|title|autonumber` で始まる最後の行
  - 基準無し: 先頭に `sequenceDiagram\n  <宣言>\n` / `@startuml\n<宣言>\n@enduml\n`
  - 基準あり: 基準行の後に挿入。インデントは基準行が `end`/`end box` ならその行のインデント、他はトップインデント
  - 挿入行を選択・編集開始

### 保存メニュー (`#bSave`)

ボタン直下 (+4px) にメニュー (ピン無し)。

| 順 | 表示 | 条件 | 動作 |
|---|---|---|---|
| 1 | `💾 上書き保存 (<ファイル名>) [Ctrl+S]` | ファイルハンドルあり | `saveFile()` |
| 2 | `Markdown形式 *.md`、ただし Markdown でなく PlantUML 時は `PlantUML形式 *.puml (現在のブロック設定)` | 常時 | `saveAsBlockSetting()` |
| 3 | `HTML形式 *.html` | 常時 | `saveAsHtml()` |
| 4 | `Mermaid形式 *.mmd` | 常時 | `saveAsBlockSetting('mmd')` |
| 5 | `PlantUML形式 *.puml` | 常時 | `saveAsBlockSetting('puml')` |

「Markdown か」= `doc.md` または現テキストに図ブロックあり。

### Demo (`#bSample`)

- インライン編集確定、カラーポップ確定、メニュー閉じ
- 内容が SAMPLE (LF 化) と異なる: 現文面の doc スナップショット保存 → doc を `name:'sample.md', md:true, handle:null, orig:SAMPLE` 等に設定 → 新文面スナップショット保存 → `edit` で全文置換 (Ctrl+Z で元文面・doc 状態に復帰可)
- 同一: doc 再設定・再描画のみ
- ブロック一覧更新、IDB ハンドル削除 (`keepHandle`)、対象ブロックへスクロール、flash「全機能デモサンプル (Mermaid & PlantUML ブロック) を読み込みました」

### doc スナップショット `docSnaps`

- `{val:文面, doc:docのコピー, saved:savedSrc}`。同一文面は置換、最大 20 件 (古い順に破棄)
- 履歴系 input で同一文面があれば doc・savedSrc 復元、選択解除、`keepHandle`
- `loadText` でクリア。`switchBlock` 時、現文面のスナップショットの idx も更新

## ファイル入出力

### doc 状態

`{pre, post, name, handle, crlf, md, lang, idx, orig, mtime, size, lastPrompted, perm}` と `savedSrc` (最終保存/読込時の textarea 内容)。

### `splitDoc(t,k)`

- 全シーケンス図ブロックを列挙、idx = k を 0〜件数−1 にクランプ
- ブロック無し: `{md:false, body:LF化全文, lang: 行頭 @startuml があれば plantuml 他 mermaid, crlf:CRLF含むか, cnt:0}`
- あり: `pre` = 先頭〜開始フェンス行末改行まで、`body` = 本文 (LF化・末尾改行 1 つ除去)、`post` = 本文以降 (終了フェンス含む)、`crlf` = 本文に CRLF、`lang` = タグ mermaid→mermaid / plantuml,puml→plantuml、`fenceTag`、`fenceStart`、`fenceLineEnd`、`cnt`、`idx`
- ブロックラベル: `<i+1> [Mermaid|PlantUML]: <名称>`。名称 = 本文の `title` 行 → 直前の最後の Markdown 見出し → 「シーケンス図」。`<br>`/`\n` を空白化・trim・44 文字で切詰め

### 現在ブロック `computeBlk` / `curBlk`

- Markdown 時のみ。textarea は常に全文表示。`{start,end (全文行番号), c0,c1 (文字オフセット), L (本文行), d, lang}`
- 編集・図の対象は idx のブロックのみ。図以外 (Markdown 本文・他ブロック) はテキストとして直接編集可
- 図ブロック無しの Markdown: 空の図 (doc.lang で解析)

### ファイル名表示 `showName`

`<名前|無題>` + 種別 + 追従状態:

- 種別: Markdown かつブロックあり ` [mermaid ブロック]`/` [plantuml ブロック]`、Markdown ブロック無し ` [Markdown・図なし]`、単体 ` [mermaid]`/` [plantuml]`
- 追従状態: ハンドルあり → 権限 prompt なら ` [要許可:クリック]` (カーソル pointer)、他 ` [自動追従]`。ハンドル無しで名前あり ` [追従不可]`
- 併せて `#bReload` 表示切替、`#sLang` 値同期、`document.title = <表示> - シーケンス図エディタ`
- `#fn` クリック: ハンドルあり時 `requestPermission({mode:'read'})`、granted なら即更新確認

### 開く

| 経路 | 仕様 |
|---|---|
| File System Access | `showOpenFilePicker` (単一)、types `Markdown / Mermaid / PlantUML` accept `text/plain: .md .mmd .puml .plantuml .iuml .txt`。ハンドル付きで `loadText`。失敗 (Abort 以外) flash「読込失敗: …」 |
| フォールバック | `<input type=file accept=".mmd,.md,.puml,.plantuml,.iuml,.txt">` → `loadFile` (ハンドル無し) |
| ドラッグ&ドロップ | VIEW_MODE 以外。dragover で body に `drop` クラス、dragleave (relatedTarget 無し) / drop で除去。先頭ファイルのみ。`getAsFileSystemHandle` で kind=file のハンドル取得を試み (失敗は null) `loadFile(f,h)` |

- ピッカー共通 `pick`: `id:'seqedit-md'` (最後のフォルダ記憶)、ハンドルあれば `startIn` に指定。Abort 以外の失敗かつ startIn 指定時は startIn 除去で再試行

### `loadText(t,name,handle,meta,silent)`

1. docSnaps クリア、`splitDoc(t)`
2. Markdown 扱い = ブロックあり or 拡張子 `.md/.markdown`。拡張子 `.puml/.plantuml/.iuml` なら lang=plantuml
3. doc 設定 (`orig=t`, mtime/size, `perm`: ハンドルあり granted)。textarea = Markdown なら全文 LF 化、他は本文。savedSrc 同期、選択解除、再描画、ブロック一覧、IDB にハンドル保存/削除
4. flash (silent 時なし): ブロック無し .md「Markdown として開きました (シーケンス図ブロックなし。参加者の追加で末尾に図ブロックを追加)」、2 個以上「シーケンス図 N 個: 右上のプルダウンで編集対象を選択」
5. 対象ブロックへスクロール (`PAD + start*LH − 20`)

### ブロック切替

- `#sBlk`: 2 個以上時表示、option 値 = idx、文言 = ブロックラベル。change → `switchBlock` → blur
- `switchBlock(k)`: インライン編集確定、idx 設定、選択解除、再描画、一覧更新、対象ブロックへスクロール

### 再読込 (`#bReload`)

- 名前無しなら無処理。未保存変更 (textarea≠savedSrc) あり → confirm「未保存の変更があります。破棄して再読込しますか?」
- ハンドルあり: `requestPermission({mode:'read'})`、granted 以外中止。取得して `reloadFromExternal`。失敗 flash「再読込失敗: …」
- ハンドル無し: ファイル選択 input を開く (`reloadViaInput`)。同名ファイル選択時は `reloadFromExternal`、別名なら通常読込

### 外部変更追従

- `checkFileUpdate`: 1500ms 毎 (タブ表示中)、window focus、visibilitychange (表示時)
- 中止条件: VIEW_MODE、ハンドル無し、確認中、インライン編集中
- `queryPermission({mode:'read'})` の変化で表示更新、granted 以外中止
- mtime と size が前回と同一なら中止。内容が `orig` と同一なら中止
- 未保存変更あり: 同内容で未通知なら flash「⚠ 外部で更新されました(未保存変更があるため自動再読込を保留)」(1 回のみ)
- それ以外 `reloadFromExternal`
- `reloadFromExternal(cur)`:
  - キャレット範囲・方向、textarea/stage スクロール、選択行とその文字列、現在ブロックラベル (番号・種別除去) を保存
  - 新文面でブロックラベルが変われば同ラベルのブロックを探して idx 補正
  - doc 更新 (md は旧値 OR 新値。ブロック消失でも Markdown 維持)、textarea=LF 化全文、savedSrc 同期
  - 選択行: 同一行が同文字列なら維持、他は同文字列の最も近い行、無ければ min(旧行, 最終行)
  - キャレット: 共通接頭辞・接尾辞で位置写像 (`mapOffset`)
  - スクロール復元、flash「外部変更を反映: <名前>」

### 保存 `saveFile` (Ctrl/⌘+S、上書き)

- ハンドル無し → `saveAsBlockSetting()`
- `requestPermission({mode:'readwrite'})` 非 granted → 失敗「書込権限なし」
- `orig` あり: 現ファイル内容≠orig → confirm「ファイルが読込後に外部で変更されています。上書きしますか?」
- `orig` 無しの Markdown: 現ファイルの pre/post と不一致 → confirm「ファイルの図以外の部分が、エディタの保持内容と異なります(外部で変更された可能性)。上書きしますか?」
- 書込データ `fullText()` = crlf なら LF→CRLF。書込後 name/orig/mtime/size 更新、IDB 保存
- savedSrc 同期、表示更新、永続化、flash「保存: <名前>」。失敗 (Abort 以外) flash「保存失敗: …」
- ハンドル無し時のダウンロード分岐はコード上到達不可

### 名前を付けて保存 `saveAsBlockSetting(forceMode)`

- mode = forceMode、無ければ Markdown→`md`、単体 PlantUML→`puml`、単体 Mermaid→`md`
- 既定名 = 名前 (無ければ `sequence`) から `.mmd/.txt/.md/.markdown/.puml/.plantuml/.iuml` 除去 + `.puml|.mmd|.md`
- ピッカー types (先頭が既定)

| mode | types |
|---|---|
| puml | `PlantUML (.puml)` [.puml .plantuml .iuml]、`Markdown (.md)` |
| mmd | `Mermaid (.mmd)` [.mmd .txt]、`Markdown (.md)` |
| md | `Markdown (.md)`、`PlantUML (.puml)` [.puml .plantuml] または `Mermaid (.mmd)` [.mmd .txt] (現記法) |

- 出力内容は選択されたファイル名の拡張子で決定
  - `.puml/.plantuml/.iuml`: PlantUML なら現ブロック本文 (単体は全文)+改行。Mermaid なら `toPlantUml` → 警告ありで同意ダイアログ (操作名「保存」、キャンセルで中止)
  - `.mmd/.txt`: PlantUML なら `toMermaid`、Mermaid なら現ブロック本文/全文 +改行
  - その他 (.md): Markdown なら `fullText()` 全文、単体なら ```` ```<mermaid|plantuml>\n本文\n```\n ```` で包む
- 書込後の状態 (Picker 経路のみ)
  - 包んだ場合: doc.md=true, idx=0, crlf=false、textarea=包んだ文面 (直接代入)
  - Markdown から .mmd/.puml 出力: doc を単体化 (md=false, pre/post 空, lang=出力記法)、textarea=出力 (末尾改行除去) (直接代入)
  - ハンドル・名前・orig・mtime・size 更新、IDB 保存
- Picker 非対応: 既定名でダウンロード (MIME: md→text/markdown、他 text/plain)。状態変更なし
- 共通後処理: savedSrc 同期、表示、永続化、一覧、flash「保存: <名前>」

### HTML 書出し `saveAsHtml`

- 既定名: 名前 (無ければ sequence) から `.mmd/.txt/.md/.markdown/.puml/.plantuml/.iuml/.html/.htm` 除去 + `.html`。types `HTML (.html)` [.html .htm]。非対応時ダウンロード (text/html)。flash「HTML 保存: <名前>」
- `buildStandaloneHtml(name)`: 現 `document.documentElement` を複製し
  - `data-theme` 属性除去
  - 除去要素: `#embedded-data #menu #colPop #pumlPop #edit #editId #editCol #dragPv`
  - `<title>` = `<保存名|名前|シーケンス図> - シーケンス図エディタ`
  - head 末尾に `<script id="embedded-data" type="application/json">` = `{src: textarea全文, name, md, lang, idx, crlf}` (JSON、`<` `>` を `<` `>` にエスケープ)
  - body の `view-only` クラス除去
  - 内容クリア: `#view #stickyBody #lnI #errs #blkHl #fn #sBlk #st`。`#hl #hl2 .src` の style 属性除去、`#stickyHdr` の `on` 除去、`#sBlk`・`#bReload` hidden、`#src` 空・読取専用解除・style 除去、`#cAuto` 未チェック、`#zv`「100%」、`#st` class 空
  - 先頭 `<!doctype html>\n`

### ファイルハンドル永続化 (IndexedDB)

- DB `seqedit` v1、objectStore `kv`、キー `handle`
- `keepHandle()`: ハンドルあれば put、無ければ delete (エラー無視)
- 起動時復元: 表示モードでなく埋込データ無し、doc.name あり・ハンドル無し → 取得ハンドルの name が doc.name と一致し doc 未変更なら採用・更新確認

## Mermaid ⇄ PlantUML 変換

### 色変換 `colToPumlHex(col,kind)`

空→`''`、`transparent`→`#transparent`、他は RGBA 解析: α≤0 → `#transparent`、α<0.995 → `#RRGGBBAA` (大文字)、他 `#RRGGBB`。逆方向は `pumlHexToRgba`。

### 矢印対応

| Mermaid | → PlantUML | PlantUML | → Mermaid |
|---|---|---|---|
| `->>` | `->` | `->` | `->>` |
| `-->>` | `-->` | `-->` | `-->>` |
| `->` | `->` | `->>` | `-)` |
| `-->` | `-->` | `-->>` | `--)` |
| `-x` | `->x` | `->x` | `-x` |
| `--x` | `-->x` | `-->x` | `--x` |
| `-)` | `->>` | `<->` | `<<->>` |
| `--)` | `-->>` | `<-->` | `<<-->>` |
| `<<->>` | `<->` | `<-` | `<<-` |
| `<<-->>` | `<-->` | `<--` | `<<--` |
| `<-` | `<-` | `<<-` | `(-` |
| `<--` | `<--` | `<<--` | `(--` |
| `<<-` | `<-` | (未定義) | `->>` |
| `<<--` | `<--` | | |
| `(-` | `<<-` | | |
| `(--` | `<<--` | | |

PlantUML 読込時、未定義矢印は `->>`。内部 model の矢印は常に Mermaid 表記。

### `toMermaid(model)`

出力順・規則:

1. `sequenceDiagram`
2. title あり → `  title <改行を<br/>>`
3. autonumber 項目あり → `  autonumber` (位置は常にヘッダ)
4. 途中生成以外の参加者を出現順に: `participant|actor <id>[ as <label>]` (label≠id 時)。種別は actor 以外すべて participant (PlantUML の database 等は失われる)。連続する同一 box 所属参加者は `  box[ <rgba>][ <title>]` 〜 `  end` で囲み内側インデント 4
5. 項目 (インデント 2 から、ブロック毎 +2)
   - create: `create participant|actor <id>[ as <label>]`
   - destroy: `destroy <id>`
   - msg: `<f><arrow><act><t>[: <text>]`
   - note: `Note over a,b: text` / `Note left of|right of a: text`
   - act: `activate|deactivate <id>`
   - bstart: rect → `rect <rgba>` (raw を Hex→rgba、無ければ `rgba(45, 91, 185, 0.15)`)。他 `<type>[ <text>]`
   - bsep: 親が alt/par/critical の時のみ、1 段浅いインデントで `<type>[ <text>]` (type は解析時に親に応じ else/and/option)
   - bend: `end`
- 改行は `<br/>`。model に無い行 (コメント・エラー行等) は出力されない

### `toPlantUml(model)` → `{code, warnings}`

1. `@startuml`
2. title → `title <改行を\n>`
3. 参加者 (途中生成以外): `participant|actor "<label>" as <id>` / `participant|actor <id>`。id は `[A-Za-z_][A-Za-z0-9_]*` 以外なら `"…"` (`"`エスケープ)。label は `\`・`"` エスケープ、改行→`\n`。box: `box[ "<title(改行→空白)>"][ <colToPumlHex>]` 〜 `end box`、内側インデント 2
4. 項目 (インデント 0 から +2)
   - auto: `autonumber` (出現位置)
   - create: `create participant|actor "<label>" as <id>` / `create … <id>`
   - destroy: 直後の項目が当該参加者を送信元/宛先とする msg ならそのメッセージを先に出力してから `destroy <id>` (その msg を消費)。他は `destroy <id>`
   - msg: `<f> <PlantUML矢印> <t>[ ++| --][ : <text>]`
   - note: `note over a, b : text` / `note left of|right of a : text`
   - act: `activate|deactivate <id>`
   - bstart: rect → `group <colToPumlHex(raw)|#transparent>`。他 `<type>[ <text>]`
   - bsep: 親が alt/par/critical のみ。option → `else[ [option] <text>]`、他 → `else[ <text>]` (1 段浅いインデント)
   - bend: `end`
5. `@enduml`

### 表現不可警告 (warnings: `{line(1始まり), feat, detail}`)

| feat | 条件 | detail |
|---|---|---|
| `構文エラー (N件)` | model.errors あり | 現在ソースに構文エラー（L<行>: <msg> など）があるため、その行は PlantUML 出力から除外されます。 |
| `create 参加者の先頭事前宣言 (<id>)` | 途中生成参加者に create 行と別の宣言行あり | PlantUML では先頭に participant 宣言があると途中生成にならず上部配置となるため、先頭宣言を除去して create 出現順で出力します。 |
| `box の半透明色指定 (<色>)` | box 色が α 表現 (rgba/hsla 等) | PlantUML の box 背景色は rgba()/hsla() 表記に非対応かつ処理系によってはアルファ値を無視するため、8桁Hex (<Hex>) に変換します。 |
| `box タイトルの改行 (<br/>)` | box タイトルに改行 | PlantUML の box タイトルは複数行に非対応のため、空白区切り1行に変換します。 |
| `背景ハイライト (rect <raw>)` | rect ブロック毎 | PlantUML には Mermaid の rect（ヘッダ枠なし背景ハイライト）が無いため、「group <Hex>」ブロックで代替表現します（左上に group タブ枠が描画されます）。 |
| `<type> ブロック見出しの改行` | ブロック見出しに改行 | PlantUML の <type> 条件見出しでは改行を \n として1行出力します。 |
| `孤立した分岐セパレータ (<type> <raw>)` | 区切りが alt/par/critical 外 (出力除外) | <type> が alt / par / critical ブロック外にあるため、PlantUML 出力から除外しました。 |
| `critical 内の option 分岐 (<raw>)` | option 区切り | PlantUML の critical ブロックには option 区切り構文が無いため、「else [option] ...」に変換します。 |
| `矢じり無し線 (<f><arrow><t>)` | 矢印 `-> --> <- <--` | Mermaid の「<arrow>」は矢じり無し直線ですが、PlantUML シーケンス図には矢じり無しメッセージ線が無いため「<PlantUML矢印>」（塗り矢印）に変換します。 |
| `左折返し自己呼び出し (<f><arrow><t>)` | 自己呼出かつ矢印が `<` or `(` 始まり (双方向除く) | PlantUML の「<PlantUML矢印>」による左折返し自己呼び出しは、標準レイアウトでは図の左端または隣接ライフラインと重なる場合があります。 |

- PlantUML 解析時は `[option]` 接頭辞を除去し critical 内区切りを option に復元

### 同意ダイアログ (`#pumlPop`)

- 構成: タイトル、説明、警告リスト、変換後コードのプレビュー、「キャンセル」「(OK 文言)」ボタン。`role=dialog aria-modal`
- `confirmPlantUmlIssues(res, act)`: 警告 0 件なら即 true。他
  - タイトル「⚠ PlantUML で完全には表現できない要素があります」
  - 説明「以下の Mermaid / エディタ固有表現は PlantUML に直接対応する構文が無いため、代替構文へ変換または省略されます。同意して PlantUML へ<act>ますか？」 (act 既定「切り替え」、保存時「保存」)
  - リスト各行 `<b>L<line> <code>feat</code></b><br>detail` (HTML エスケープ)
  - プレビュー = 変換後コード (テキスト)
  - OK 文言「同意して PlantUML に<act>」
- OK → true、キャンセル / 背景クリック / Escape → false。表示時 OK ボタンにフォーカス

### 記法切替 `switchBlockSyntax(target)`

- 起点: `#sLang` change (blur 後)、空き領域メニューの 🔄 項目
- インライン編集確定、カラーポップ確定。現記法と同じなら select を戻して終了
- PlantUML へ: `toPlantUml` → 同意ダイアログ (キャンセルで select を現記法へ戻し中止)。Mermaid へ: `toMermaid` (警告・確認なし)
- Markdown のブロック: 開始フェンス行の言語タグを target (`mermaid`/`plantuml`) に置換し、フェンス開始〜本文末を「新フェンス行\n新本文」に `edit` 置換 (取消可能)。一覧更新
- 単体: `doc.lang=target`、全文を `edit` 置換
- 選択解除、flash「コードブロックを PlantUML|Mermaid 記法に切り替えました」

## 永続化

| 保存先 | キー | 内容 | 書込契機 |
|---|---|---|---|
| localStorage | `seqedit.src` | textarea 全文 | `save()` (300ms デバウンス)、表示モード遷移時。埋込データ時は書かない |
| localStorage | `seqedit.doc` | JSON `{pre, post, name, crlf, md, lang, idx, saved: savedSrc}` | 同上 |
| localStorage | `seqedit.w` | ソース欄幅 (px 文字列) | 分割ドラッグ終了 |
| localStorage | `seqedit.menuPin` | `'1'`/`'0'` | ピン切替 |
| URL ハッシュ | `#z=<base64url>` | textarea 全文を deflate-raw 圧縮 → base64url (`+`→`-`、`/`→`_`、`=` 除去) | `save()`。`history.replaceState`。古い非同期結果は破棄 (連番) |
| URL ハッシュ | `#src=<encodeURIComponent>` | 同全文 | CompressionStream 非対応・圧縮失敗時 |
| URL クエリ | `?e` / `?c` | 編集モード / コンパクト表示 | ボタン操作 |
| IndexedDB | `seqedit`/`kv`/`handle` | FileSystemFileHandle | `keepHandle()` |

- `save()` は VIEW_MODE では無処理

### `update()` (再解析・描画の中心)

1. メニュー表示中かつメニュー実行中でなければ閉じる
2. `computeBlk` → 対象テキスト (ブロック本文 / 図無し Markdown は空 / 単体は全文) を解析
3. `pendingSel` を選択へ適用、存在しない行の選択は解除
4. 描画、行番号・エラー表示、ファイル名表示、永続化、autonumber チェック同期
5. `pendingEdit` があり要素行ならインライン編集開始

## 起動シーケンス (`init`)

1. ハッシュ `#src=` / `#z=` があれば復号 (失敗は無視) → src
2. src 無しかつ埋込データ (`#embedded-data` JSON、`src` 文字列) あり:
   - crlf なら LF→CRLF 化して `loadText(src, name, null, null, silent)`
   - 単体で lang が埋込値と異なれば lang 設定・再描画
   - Markdown で idx>0 ならそのブロックへ切替・スクロール
   - 終了
3. 埋込データ無しなら localStorage `seqedit.src` を読む。以下に該当する旧デモは破棄: `sequenceDiagram` + `title 注文フロー` で始まる、または ```` ```plantuml ```` を含まず `title シーケンス図エディタ 全機能デモ<br/>` を含む
4. src 無しなら localStorage 値を使用
5. src が localStorage 値と同一: `seqedit.doc` から pre/post/name/crlf/md/lang (既定 mermaid)/idx と savedSrc を復元、textarea 設定、再描画、一覧更新
6. それ以外: `loadText(src, '', …, silent)`、src 無しなら `loadText(SAMPLE, 'sample.md', …, silent)`
7. 表示モードでなく埋込データ無し、名前ありハンドル無し → IndexedDB からハンドル復元 (名前一致時) → 更新確認

### 既定 Demo (SAMPLE) 概要

Markdown 文書 (`sample.md`)。

- `# シーケンス図エディタ 全機能デモ (Mermaid & PlantUML)` と説明文
- `## 1. Mermaid シーケンス図 (`mermaid`)` + ```` ```mermaid ```` ブロック
  - `%%` コメント区切りで: title (`<br/>` 改行)、autonumber、actor U、box 2 個 (rgba 色・タイトル) に W/A と D
  - 矢印 10 種 (`-> --> ->> -->> -x --x -) --) <<->> <<-->>`) と自己呼出
  - `create participant Wk` / `A->>+Wk` / `destroy Wk` / `Wk-->>-A`
  - 活性: `+`/`-` ショートハンド、ネスト、自己呼出ネスト、`activate D`/`deactivate D`、長文ラベル
  - Note: left of、right of、over W,A (`<br/>`)
  - rect 内に alt (else、内側 rect+loop、opt、break)、par/and、critical/option
- `## 2. PlantUML シーケンス図 (`plantuml`)` + ```` ```plantuml ```` ブロック
  - `@startuml`、title (`\n`)、autonumber、actor、box 2 個 (`"タイトル" #RRGGBBAA`)
  - `++`/`--` 活性、`create participant "…" as Pay`、`destroy Pay`
  - note left of / note over W, A
  - `group #ECF3FEFF` 内に alt (loop、`->>`)、else (`-->x`)
  - par / else、応答 `-->` と `--`、`@enduml`

# 付録

## 付録 A: Demo 内容 (SAMPLE 本文)

`````markdown
# シーケンス図エディタ 全機能デモ (Mermaid & PlantUML)

右上のブロック切替プルダウン（またはエディタ内のカーソル移動）で **Mermaid ブロック** と **PlantUML ブロック** を切り替えて編集できます。また「記法: Mermaid ⇄ PlantUML」プルダウンで各コードブロックの記法を相互変換できます。

## 1. Mermaid シーケンス図 (`mermaid`)

```mermaid
sequenceDiagram
  %% 1. タイトル・自動連番・グループ囲み (box)・参加者定義 (actor / participant / <br/>改行)
  title シーケンス図エディタ 全機能デモ (Mermaid)<br/>（Box囲み・create/destroy・全矢印10種・活性区間・ブロック7種・Note3種）
  autonumber
  actor U as ユーザー<br/>(Actor)
  box rgba(45, 91, 185, 0.14) フロントエンド＆API層
    participant W as Web<br/>フロント
    participant A as API<br/>サーバー
  end
  box rgba(16, 185, 129, 0.22) データ層
    participant D as DB / Queue
  end

  %% 2. 矢印全10種 (->> / -->> / -> / --> / -x / --x / -) / --) / <<->> / <<-->> )
  U->W: 実線・矢じり無し (->)
  W-->U: 破線・矢じり無し (-->)
  U->>W: 実線・塗り矢印 (->>) 同期呼出
  W-->>U: 破線・塗り矢印 (-->>) 応答
  U->>U: 自己呼び出し (->>)
  W-xA: 実線・✕終端 (-x) 失敗/破棄
  A--xW: 破線・✕終端 (--x) エラー通知
  W-)A: 実線・開矢印 (-)) 非同期送信
  A--)W: 破線・開矢印 (--)) 非同期応答
  W<<->>A: 実線・双方向 (<<->>) 双方向同期
  A<<-->>D: 破線・双方向 (<<-->> ) 双方向ストリーム

  %% 3. 途中生成 (create) と 消滅 (destroy ✕)
  create participant Wk as 一時Worker<br/>(create)
  A->>+Wk: ジョブ生成 & 開始
  destroy Wk
  Wk-->>-A: 処理完了

  %% 4. 活性区間（+ / - ショートハンド、ネスト活性、activate / deactivate、自己呼び出し）
  U->>+W: 活性開始 (+W)
  W->>+A: ネスト活性開始 (+A)
  A->>+A: 自己呼び出し & ネスト活性 (+A)<br/>複数行ラベルの折り返し表示
  A-->>-A: 自己呼び出し終了 (-A)
  activate D
  A->>D: 明示的 activate / deactivate と長文ラベルの自動折り返し確認用メッセージ（全体図の左右端を超えないように自動クランプ＆折り返し）
  deactivate D
  A-->>-W: 活性終了 (-A)
  W-->>-U: 活性終了 (-W)

  %% 5. Note 3種 (left of / right of / over 単一・複数参加者・改行)
  Note left of U: 左側ノート (left of)<br/>2行目テキスト
  Note right of D: 右側ノート (right of)
  Note over W,A: 複数参加者またぎノート (over W,A)<br/>ドラッグで範囲変更・ダブルクリックで編集

  %% 6. 複合フラグメント・背景ハイライト全7種 (alt/else, loop, opt, par/and, critical/option, break, rect)
  rect rgba(236, 243, 254, 1)
    alt 条件分岐 (alt) : 正常系
      W->>A: 通常リクエスト
      rect rgba(254, 247, 224, 1)
        loop ループ (loop) : 最大3回
          A->>D: クエリ実行
        end
      end
      opt オプション (opt) : キャッシュ更新
        A-)D: 非同期キャッシュ書込
      end
    else 分岐 (else) : 異常系
      A--xW: エラー応答
      break 中断 (break) : リトライ上限到達
        W--xU: 処理中断通知
      end
    end
  end

  par 並列処理 (par) : 通知A
    A-)U: メール通知送信
  and 並列分岐 (and) : 通知B
    A-)W: WebSocket Push通知
  end

  critical クリティカル区間 (critical) : 排他トランザクション
    A->>D: ロック取得 & 更新
  option 例外条件 (option) : デッドロック時
    D--xA: ロールバック
  end
```

## 2. PlantUML シーケンス図 (`plantuml`)

```plantuml
@startuml
title PlantUML シーケンス図デモ\n（Box・create/destroy・活性区間・複合フラグメント）
autonumber
actor "ユーザー\n(Actor)" as U
box "フロントエンド＆API層" #2D5BB924
  participant "Web\nフロント" as W
  participant "API\nサーバー" as A
end box
box "データ層" #10B98138
  participant "DB / Queue" as D
end box

U -> W ++ : 注文リクエスト (同期 ->)
W -> A ++ : API 呼び出し
create participant "決済Worker\n(create)" as Pay
A -> Pay ++ : 決済ジョブ起動
Pay --> A -- : 決済オーソリ完了 (-->)
destroy Pay

note left of U : 左側ノート\n2行目テキスト
note over W, A : 複数参加者またぎノート (over W, A)

group #ECF3FEFF
  alt 在庫あり (正常系)
    loop 最大3回リトライ
      A -> D : 在庫引当クエリ
    end
    A ->> D : 非同期イベント発行 (->>)
  else 在庫不足 (異常系)
    A -->x W : 引当エラー通知 (-->x)
  end
end

par 並列通知
  A ->> U : 注文完了メール送信
else プッシュ通知
  A ->> W : WebSocket 通知
end

A --> W -- : レスポンス返却
W --> U -- : 画面表示完了
@enduml
```

`````

## 付録 B: 参加者種別アイコン `partIcon` (ソース原文)

```js
function partIcon(kind,ix,iy,ink){
  const g=b=>`<g class="pico" data-kind-ico="${kind}" stroke="${ink}" fill="none" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${b}</g>`;
  switch(kind){
    case 'actor':return g(`<circle cx="${ix}" cy="${iy-4}" r="4.5"/><path d="M${ix-6.5} ${iy+7}c0-5.2 13-5.2 13 0"/>`);
    case 'database':return g(`<ellipse cx="${ix}" cy="${iy-5}" rx="6" ry="2.6"/><path d="M${ix-6} ${iy-5}v10c0 3.4 12 3.4 12 0v-10"/>`); /* 円柱 */
    case 'queue':return g(`<ellipse cx="${ix+5}" cy="${iy}" rx="2.6" ry="6"/><path d="M${ix+5} ${iy-6}h-10c-3.4 0-3.4 12 0 12h10"/>`); /* 横向きの円柱 */
    case 'boundary':return g(`<circle cx="${ix+2}" cy="${iy}" r="5"/><path d="M${ix-7} ${iy-5.5}v11M${ix-7} ${iy}h4"/>`); /* 縦棒につながる円 */
    case 'control':return g(`<circle cx="${ix}" cy="${iy+1}" r="5.5"/><path d="M${ix+3} ${iy-7}l-3.5 2.5l3.5 2.5"/>`); /* 上に矢じりの付いた円 */
    case 'entity':return g(`<circle cx="${ix}" cy="${iy-1.5}" r="5.5"/><path d="M${ix-6.5} ${iy+6.5}h13"/>`); /* 下線の付いた円 */
    case 'collections':return g(`<rect x="${ix-7}" y="${iy-3}" width="11" height="9"/><path d="M${ix-4} ${iy-3}v-3h11v9h-3"/>`); /* 重なった四角 */
  }
  return '';
}
```
