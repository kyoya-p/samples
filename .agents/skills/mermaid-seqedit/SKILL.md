---
name: mermaid-seqedit
description: Mermaid sequenceDiagram / PlantUML シーケンス図の単一HTMLエディタ (seqedit.html) の設計・SVGレイアウト仕様と、主要9シーケンス図レンダラ比較表 (seq_renderers_comparison.html) のリファレンス。シーケンス図エディタの改修やレンダラ比較時に参照。
generated: AI
update: 2026-12-10
---

<!-- 🤖 AI 生成: 2026-11-20 作成、2026-12-10 更新。seqedit.html の改修内容およびシーケンス図レンダラ比較表に基づく -->

# mermaid-seqedit — Mermaid シーケンス図エディタ & レンダラ比較

## 対象ファイル

- エディタ本体: `seqedit/seqedit.html`（`2026/mdedit/` からの相対パス）
- 9レンダラ比較表: `seqedit/seq_renderers_comparison.html`（`2026/mdedit/` からの相対パス）
- 🤖 アプリ起動・タスク定義: `seqedit/launch-app.mjs`, `seqedit/mise.toml`
- 🤖 スナップショット: `seqedit.261210.html`（`2026-12-10` 時点の `seqedit.html` スナップショット。現行との差分は上辺ドラッグ往復時の空行残存修正 (`moveRange`)・プレビューのブロック枠アニメ抑止 (`dragPreview`、後に移動基準変更へ一般化)・`#bView` 追加・中身が空になる上辺ドラッグの拒否・矢印メニューのアイコン化・カーソルをドラッグの向きに合わせる変更 (上下 / 左右)・プレビューの移動基準変更 (動かしていない辺を固定) の 7 点、単体 HTML 保存・アクター 0 件ブロック描画・ブロック上辺/内部ドラッグ・削除メニュー分割・view モード対応込み）、`seqedit.261202.html`（CRLF。7621587 (2026-12-09) 直前の版。現行とは footer 廃止・描画順・title 複数行化の差分あり、2026-12-09 確認）、`seqedit.261127.html`（PlantUML 対応前の旧版）

## `seqedit.html` の主要仕様・レイアウト規約

1. **対応矢印 (`ARROWS` / `MSG` 正規表現)**
   - 前向き・双方向10種: `->>`, `-->>`, `->`, `-->`, `-x`, `--x`, `-)`, `--)`, `<<->>`, `<<-->>`
   - 逆向き・左折返し6種: `<-`, `<--`, `<<-`, `<<--`, `(-`, `(--`（自己呼び出しでは左側ループ描画、参加者間では逆向き矢印として描画）
   - 双方向矢印（`<<->>`, `<<-->>`）は `marker-start="url(#mF)"` と `orient="auto-start-reverse"` で両端塗り矢じりを描画。

2. **自己呼び出し (`a === b`) の描画**
   - 右折返し（通常）: `M${x1} ${y}H${x1+32}A4 4 0 0 1 ${x1+36} ${y+4}V${y+6}A4 4 0 0 1 ${x1+32} ${y+10}H${x1+2}`（角は半径 4 の丸め）、ラベル中心 `x1 + 18`（`data-self="1"`）。
   - 左折返し（`<-`, `<--`, `<<-`, `<<--`, `(-`, `(--`）: `M${x1} ${y}H${x1-32}A4 4 0 0 0 ${x1-36} ${y+4}V${y+6}A4 4 0 0 0 ${x1-32} ${y+10}H${x1-2}`、ラベル中心 `x1 - 18`（`data-self="-1"`）。右クリックメニュー「⇄ 折返し左右を反転」で左右反転（`#bFlip` ボタンは無い、2026-12-09 確認）。

3. **ラベル配置・クランプ・自動折り返し (`wrapTxt` / `clampCX`)**
   - **ブロック枠からはみ出す**: `loop` / `alt` 等の複合フラグメント枠の横幅計算 (`touch(a, b)`) にはメッセージラベル幅 (`tw(txt)`) を含めず、矢印の端点座標のみを渡す。
   - **全体図の範囲内に収める**:
     - 全体図の左端 `dL = x[0] - bw[0]/2` 〜 右端 `dR = x[n-1] + bw[n-1]/2`（最大幅 `maxW = dR - dL`）を基準とする。
     - `maxW` を超える長いメッセージラベルは `wrapTxt`（`ctx.measureText` ベース）で自動的に複数行へ折り返す。
     - 矢印中心を基本としつつ、`clampCX` で `[dL + w/2, dR - w/2]` に中心座標をクランプして全体図の左右端からはみ出さないようにする。

4. **矢印間の縦間隔**
   - 通常メッセージ: `y = cursor + Ln * LHT + 4`、次要素への `cursor = y + 10`（ラベルベースラインは `y - 5`）。
   - 自己呼び出し: `y = cursor + Ln * LHT + 4`、次要素への `cursor = y + 16`。

5. **グループ囲み (`box [Color] [Title] ... end`) と途中生成・消滅 (`create` / `destroy`)**
   - `box`: `isCssCol` + `parseBox` で `mermaid.js` (`sequenceDb.ts` の `parseBoxData`) と同等に `CSS.supports('color', c)`（ただし本家 Mermaid / Obsidian 互換のため `#hex` は除外）で先頭トークンを判定（CSS 標準 148 色名、`transparent`、`rgb()` / `rgba()` / `hsl()` / `hsla()`、CSS Color 4 の `rgb(r g b / a)` 形式に対応）。色指定なら背景色として `pboxBg` 最背面レイヤに描画し、残りをタイトルとして解釈。🤖 通常状態では `.pbox{stroke:none}` で枠線なし描画（8px 透明ヒット枠により外周クリック・選択・右クリック可能、選択時は `.sel .pbox` でアクセント色の実線枠を表示）。
   - 🤖 参加者 (`actor` / `participant`) 右クリック「グループ (box) を作成」(`createBoxFor(i)`, 2026-12-09): `box` 未所属かつ非 `create` の参加者のみ表示。`reorderParts(L,i,i)` で宣言を先頭へ正規化後、対象行を `box rgba(59, 130, 246, 0.14) グループ` ... `end`（PlantUML: `box "グループ" #3B82F624` ... `end box`）で包み、box 行を選択・インライン編集開始。
   - 🤖 box 範囲変更・グループ間移動 (2026-12-09): `layout` が `geo.boxes=[{idx,x0,x1}]` を返し、box 左右端に `.bedge` ハンドル (幅 10px, `ew-resize`, 最前面 `edgeS`) を描画。端ドラッグ (`drag.mode='bedge'`) は `boxRangeFor(bi,side,x)` で新メンバー (先頭宣言参加者の連続範囲、他 box 所属者の手前で停止、途中生成は読み飛ばし、最低1名) を求め `reorderParts(L,i,i,false,{boxOf})` で宣言部を再構築。参加者の横ドラッグは `boxAtX(x)` で落とし先 box を判定 (プレビュー破線枠) し `reorderParts(...,{box})` で所属変更 (box 外へ落とすと脱退、最後の1名が抜けた box は消滅)。
   - 🤖 ドラッグ中プレビュー (2026-12-09): `endDrag` の処理本体を `applyDrop(p,L,dry)` に分離。`pointermove` 毎 (rAF) に `dragPreview(p)` が `dryRun` を立てて `applyDrop(...,true)` を実行し、`edit()` が実編集せず結果テキストを記録 (`flash` も抑止、create の互換性確認ダイアログ経路はスキップ)。結果を `parse`→`layout` して `#dragPv` (stage 内 absolute、元図を覆う、破線枠) に描画し、移動対象行 (`pendingSel`) に `.sel` を付与。変化なし・構文エラー増加時はプレビュー非表示 (元図とガイド線を表示)。結果テキストが前回と同じなら再描画しない。描画時は FLIP アニメーション: `animKeys(svg,L,parts)` が `.el` / `line.life[data-pid]` を「種別+ソース行内容+出現順」(参加者は ID) で対応付け、直前表示 (前回プレビュー or 元図) との画面位置差を `translate` (CTM 倍率で除算) で与えて `transition: transform .3s` で新位置へ移動、対応なし要素はフェードイン (box 背景の伸縮はアニメなし)。位置計測は `animRect(el)`: 選択時のみ表示される端点ハンドル `.mh` を除いた子要素の外接矩形 (含めると元図=非選択 / プレビュー=`.sel` で矩形が変わり、矢印ラベルが横に数百 px ずれた位置から斜めに移動する不具合になる、2026-12-09 契約手順.md で再現・修正)。
   - 🤖 Ctrl (mac: ⌘)+ドラッグでコピー (2026-12-09): `COPY_MODES=['move','note','to','from']` で `drag.copy` を立て、`move` は `copyRange(L,a,b,y)` (元を残して複製、範囲内ドロップは直後へ)、`note` は複製後に対象参加者をずらす (縦移動 12px 以下なら直後へ複製)、矢印端 `to`/`from` は端を変えたメッセージを直後行に追加。ドラッグ中の Ctrl 押下/解放 (`keydown`/`keyup`) で即プレビュー更新、カーソル `copy`。参加者・box 端ドラッグはコピー対象外。
   - `create participant|actor ...`: 直後にその参加者が関わるメッセージがあれば生成メッセージの Y 位置にボックスを配置し、矢印をボックス側面に接続。直後に宛先メッセージが存在しない場合は `validateCreateDestroy` で構文エラーを警告（大文字小文字違いも検出）。
   - `destroy <id>`: 本家 Mermaid / Obsidian 準拠で、直後にその参加者が関わるメッセージがある場合はそのメッセージの直後（`dy = Math.max(cursor + 6, my + 18)`）に `✕` マークを描画してライフラインを停止し（単独行時もフォールバック描画）、開いている活性バーを閉じて末尾の参加者ボックスを非表示化。直後に関与メッセージが無い場合や大文字小文字の不一致がある場合は `validateCreateDestroy` で Mermaid 互換性エラーを警告。
   - **途中生成参加者の横位置移動 (ドラッグ並べ替え)**: `create` 参加者を左右ドラッグで他の参加者の前後に移動した際、Mermaid 記法では公式の事前宣言制限（重複 ID エラー）を説明する互換性警告モーダルを表示し、同意を得てから先頭宣言を追加して並べ替える。一方 **PlantUML 記法**では先頭宣言を追加するとプラグイン側で途中生成にならず上部配置となるため左右移動を禁止し（上下ドラッグで生成順を変更）、既に先頭事前宣言と `create` が共存している場合は `parsePuml` / `validateCreateDestroy` で警告しつつ描画位置も実挙動（上部配置）と一致させ、`reorderParts` / `toPlantUml` では先頭宣言を出力・維持しない。上下ドラッグは出現行（生成タイミング）の変更としてそのまま動作。

6. **背景ハイライト (`rect`) と `box` の色・透過仕様・描画順**
   - `rect` は `pboxBg` の前面・ライフライン/メッセージの背面に描画される。🤖 通常状態では `.rblk{stroke:none}` で枠線なし描画（8px 透明ヒット枠により外周クリック・色変更・右クリック・ドラッグ可能、選択時は `.sel .blk` でアクセント色の実線枠を表示）。
   - `bg`（`rect` および `alt`/`loop` 等の複合フラグメントブロック）はネスト深度昇順・面積降順（`a.depth - b.depth || b.area - a.area`）でソートして描画し、外側・大きいブロックほど背面（下層）、内側・小さいブロックほど前面（上層）に重なるようにする。
   - CSS 標準 148 色名、`transparent`、`rgb()` / `rgba()` / `hsl()` / `hsla()`、CSS Color 4 `/` 区切り α 指定に対応（`#hex` は廃止・非対応）。
   - `rgba()` / `hsla()` / `/` 付き α 指定時は `fill-opacity: 1` で指定 α をそのまま適用、`rgb()` / `hsl()` / CSS 色名など不透明色を指定した場合は自動で半透明（`rect`: `0.35`, `box`: `0.22`）にする。

7. **参加者 (`participant` / `actor`) のカスケード削除**
   - `deleteLine(n)` で参加者宣言行を削除した際も `deletePart(i)` に委譲する。
   - `deletePart(i)` は該当参加者の宣言行（および単独メンバーだった `box ... end`）に加え、接続する全メッセージ矢印 (`it.k === 'msg'`)、活性制御 (`it.k === 'act'`)、`destroy` (`it.k === 'destroy'`)、および `Note` の対象リスト（単独対象なら Note 行ごと）を一括削除する。

8. **デフォルトソース (`SAMPLE`) とサンプル読込ボタン (`#bSample`)**
   - `SAMPLE` 定数は **Mermaid コードブロック (` ```mermaid `)** と **PlantUML コードブロック (` ```plantuml `)** の2つを含む Markdown ドキュメント形式。ヘッダーの図選択ドロップダウン (`#sBlk`、表示 `1 [Mermaid]: <タイトル>`) で `1 [Mermaid]` と `2 [PlantUML]` を切り替えて比較・編集できる。
   - **ブロック1 (` ```mermaid `)**: `title`、`autonumber`、`box ... end` (`rgba`)、`actor` / `participant` と `<br/>` 改行、`U->W` / `W-->U` / `U->>U` / `U<-U` を含む矢印各種、`create` / `destroy`、`+`/`-` および `activate`/`deactivate` によるネスト活性区間、長文自動折り返し、Note 3種 `left of` / `right of` / `over`、複合フラグメント・背景ハイライト全7種 `rect` (淡色 `rgba(..., 1)` + ネスト `rgba(..., 1)`) / `alt`+`else` / `loop` / `opt` / `break` / `par`+`and` / `critical`+`option`、`%%` コメントを網羅。
   - **ブロック2 (` ```plantuml `)**: `@startuml`〜`@enduml`、`title` (`\n` 改行)、`autonumber`、`box "Title" #RRGGBBaa ... end box`、`actor` / `participant` (`"表示名" as ID`・`\n` 改行)、`create` / `destroy`、`++`/`--` 活性制御、`note left/right/over`、`group #ECF3FEFF` 背景ハイライト、`alt`+`else` / `loop` / `opt`、PlantUML 矢印 (`->`, `-->`, `->>`, `-->>`, `<-`)、`'` コメントを網羅。
   - ヘッダーの「Demo」ボタン (`#bSample`) でいつでも `SAMPLE` を再読込可能。`loadText` ではなく `edit(0, ta.value.length, newVal)` (`execCommand('insertText')`) 経由で全文置換し、変更前後のテキストと `doc`/`savedSrc` メタデータを `docSnaps` に記録するため、Demo 読込後や追編集後も `Ctrl+Z` / `Ctrl+Y`（`#src` 非フォーカス時・フォーカス時共通）でテキスト・`doc.md`・`doc.name`・`#sBlk` を元の状態へ復元/再適用可能。

9. **`box` / `rect` カラーピッカー (`#colPop`・右クリッククイックスウォッチ)**
   - **起動方法**:
     - `rect`（または PlantUML の `group #Hex`）枠のダブルクリック、タイトルなし `box` のダブルクリック、または `box` インライン編集横の `🎨 色` ボタン (`#editCol`)。
     - `box` / `rect` 右クリックメニューの「🎨 カラーピッカーで色変更...」および「色 (クイック選択)」スウォッチ行。
   - **機能**: Figma / Chrome DevTools 風のカスタム HSV カラーピッカーを採用。2D 彩度・明度スペクトラム面 (`#cpSV`、無彩色時も色相/彩度を保持)、Hue / Alpha カスタムトラック (`#cpH` / `#cpA`)、変更前/現在の比較スウォッチ (`#cpPv`・クリックで元の色にリセット)、`EyeDropper` スポイト (`#cpEye`・対応ブラウザのみ)、RGBA ⇄ HSLA 出力形式切替 (`#cpFmt`) 付きチャンネル数値入力 (`#cpN0..3`)・任意 CSS 色文字列入力 (`#cpTxt`)、および16色パレットスウォッチ (8列×2段) を双方向同期。ヘッダードラッグ移動・矢印キー微調整に対応し、変更中は Undo 履歴を汚さず SVG のみライブプレビュー、`適用`/外側クリック/`Enter` で 1 ステップとして確定、`キャンセル`/`Esc` で元に戻す。PlantUML モード時は自動で `#RRGGBB` / `#RRGGBBaa` 形式に変換して書き戻す。

10. **Markdown コードブロックの記法切替 (`#sLang`: Mermaid ⇄ PlantUML)・同意モーダル (`#pumlPop`)・ブロック設定に合わせた保存 (`#bSave`)**
    - **デュアルパーサ & GUI 編集 (`parse` / `parsePuml`)**:
      - Markdown 内の ```` ```mermaid ```` と ```` ```plantuml ```` (```` ```puml ````) コードブロック、および単体の Mermaid / PlantUML (`@startuml`〜`@enduml`) を自動判別して同一 SVG キャンバス上でレンダリング・GUI 直接編集（インライン編集、ドラッグ移動、矢印・活性変更、カラーピッカー、参加者追加/削除/並替、右クリックメニュー）可能。
    - **コードブロック記法切替 (`#sLang` / `switchBlockSyntax`)**:
      - ヘッダーの「記法: Mermaid / PlantUML」セレクタ (`#sLang`) で現在選択中のコードブロック（または単体ドキュメント）の記法を双方向変換（```` ```mermaid ```` ⇄ ```` ```plantuml ````）可能。
      - Mermaid → PlantUML 切替時に PlantUML で直接表現できない要素が含まれる場合、確認モーダル (`#pumlPop` / `confirmPlantUmlIssues`) を表示し、該当行番号・機能名・代替表現と変換後の PlantUML コードプレビューを明示してユーザーの同意を得てから変換する：
        - **矢じり無し線 (`->`, `-->`, `<-`, `<--`)**: PlantUML には矢じり無しメッセージ線が無いため塗り矢印 (`->`, `-->`, `<-`, `<--`) に変換。
        - **左折返し自己呼び出し (`A<-A`, `A<--A`, `A<<-A`, `A<<--A`, `A(-A`, `A(--A`)**: PlantUML の左折返し自己呼び出しは左端や隣接ライフラインと重なる場合がある旨を通知。
        - **背景ハイライト (`rect`)**: PlantUML にはヘッダ枠なし `rect` が無いため `group #RRGGBBaa` で代替出力。
        - **`critical` 内の `option` 分岐**: PlantUML の `critical` には `option` 区切り構文が無いため `else [option] ...` に変換。
        - **`box` の半透明色 (`rgba` / `hsla`)・複数行タイトル**: `rgba`/`hsla` は 8桁Hex (`#RRGGBBaa`) に変換、複数行タイトルは1行化。
        - **構文エラー行**: 解釈できないエラー行がある場合は出力から除外される旨を警告。
    - **ブロック設定に合わせた保存 (`saveAsBlockSetting` / `#bSave`)**:
      - `Ctrl+S`・保存メニュー先頭項目は現在のブロック設定に合わせて保存を行う。🤖 保存ボタン (`#bSave`) 左クリックは直接保存せず保存メニューを表示 (2026-12-10 動作検証で確認)（Markdown モードでは各ブロックの ```` ```mermaid ```` / ```` ```plantuml ```` 設定をそのまま保持して `.md` 保存、単体モードでは PlantUML なら `.puml`、Mermaid なら `.md`/`.mmd` で保存）。

11. **複合フラグメント (`alt` / `par` / `critical`) の解除・削除とセパレータ検証 (`unwrapBlock` / `parsePuml`)**
    - **`unwrapBlock(L, n)`**: ブロック先頭行での削除 (`deleteLine`) や右クリック「囲みを解除」実行時、開始行と終了行 (`end`) を消すだけでなく、直下（深さ1）の内部セパレータ (`else`, `and`, `option`) も同時に削除して孤立セパレータの発生を防ぐ（ネストされた子ブロック内の `else` は保護）。
    - **ブロック種別変更**: `alt` から `opt` や `loop` などセパレータ不可ブロックへ変更した際、直下のセパレータ行を自動除去。
    - **構文検証 (`parsePuml`)**: PlantUML において `alt` / `par` / `critical` 外に孤立した `else` / `and` / `option` がある場合、構文エラー（Obsidian PlantUML plugin の `Cannot create group` クラッシュ要因）として検知しエディタ上で赤線警告する。
    - **変換出力ガード (`toPlantUml` / `toMermaid`)**: 万一構文内に孤立したセパレータが存在しても、変換時に自動でスキップし壊れたコードの出力を防止する。

12. **要素のキーボード削除と右クリック「囲む」** <!-- 🤖 2026-12-05 実コード確認 -->
    - 図上で要素を選択中に `Delete` キーで `deleteLine(sel)` により削除（`Escape` で選択解除）。入力欄フォーカス時は無効。
    - メッセージ・Note・ブロックの右クリックメニュー `wrapRow`（「囲む」行）から `BLOCKS` 7種で囲み追加（🤖 `Ctrl/Cmd+X` は 2026-12-09 に再追加 (図側フォーカス時、選択要素を `Delete` と同じ `deleteLine(sel)` で削除、クリップボードには入れない。テキストエリア内では通常の切り取り)。空き領域「ここにブロックを追加」は現行 `seqedit.html` には存在しない）。

13. **SVG 描画順（ライフライン前後関係）とテキスト縁取り** <!-- 🤖 2026-12-09 実装・検証 -->
    - 描画順 (`layout`): `pboxBg` → `bgS` → `life` → `msgLines`（矢印本体＋`.hit`）→ `barS`（`level` 昇順・高さ降順でソートし、ネスト活性バーを外側の手前に描画）→ `blkLbl`（複合フラグメントの `.tab`・種別/条件テキスト）→ `fg`（`Note` / `destroy ✕`）→ `lbl`（通常テキスト `textLines` (`y - 7`、🤖 2026-12-09 矢印との干渉回避で 2px 上げ) + `numBadge` + 端点ハンドル `.mh`）→ `boxes`。
    - 全図テキスト (`.t`: `title`, `box` タイトル, `participant`/`actor`, メッセージラベル, `Note`, 複合フラグメントタブ・条件ラベル) に `paint-order:stroke fill;stroke:${C.panel};stroke-width:4;stroke-linejoin:round;stroke-linecap:round` を適用して背景色縁取り（ライト `#ffffff` 白縁取り / ダーク `--panel`）を描画（`.nbt` 連番バッジ文字は対象外）。
    - `lbl` グループおよび `blkLbl` グループにも `data-kind` / `data-line` を付与し、`startEdit` は `.el[data-line="${n}"] text.t` を参照、`pointerdown` は `data-lbl` ドラッグを `'move'` 扱いにして選択・インライン編集・右クリック・ドラッグ移動・`.sel` 強調を維持。

14. **下部 `<footer>` バー廃止と `#st` フローティングトースト化** <!-- 🤖 2026-12-09 実装・検証 -->
    - 常駐の `<footer>`（参加者/要素数・構文エラー一覧・操作ガイド文）を削除し、`<main>` を画面下端まで拡張。
    - 構文エラー表示はガター (`#lnI .e`) とソース行オーバーレイ (`#errs .errl`) を維持し、一時通知 (`flash(msg)`) は非占有・既定非表示のフローティングトースト `<div id="st">`（`#st.on` を 2.2 秒付与）で表示（初期読込時は `silent` 指定で非表示）。
    - 🤖 `title` は `<br/>` / `\n` を `tL = lines(m.title)`（`TLH = 18`）で複数行 `<text class="t">` として中央揃え描画し、`top` 計算 (`22 + tL.length * TLH`) に反映、`#sBlk` のブロック名からは `<br/>` / `\n` を空白置換して整形。

15. **クエリパラメタ `?e` による view / edit モード切替** <!-- 🤖 2026-12-10 実装・検証 -->
    - `URLSearchParams(location.search).has('e')` が偽（`?e` 未付与）の場合のみ **view モード** (`VIEW_MODE = true`, `body.view-only`) とし、`?e` 付与時のみ **edit モード** (`VIEW_MODE = false`) として動作。
    - view モードではソース欄 (`.src`)・スプリッタ (`#split`)・編集系 UI（`autonumber` / ファイル名 / 記法切替 / Demo / 開く / 再読込 / 保存）を非表示化し、`#src` を `readOnly` に設定、SVG 上のクリック選択・ダブルクリック編集・ドラッグ・右クリックメニュー・D&D 読込・ショートカットキー・`save()` による `localStorage` / `#z=` 書換を無効化（ズーム・`#sBlk` ブロック切替のみ許可）。
    - view モード時の `<header>` は外枠なしの右上固定ボタン群（`position: fixed; top: 6px; right: 20px; border: 0; background: transparent`・各要素 `height: 22px`・`#sBlk` 最大幅 `110px`）として `<main>` を画面上端から全高展開。図の水平中央配置 (`#view svg`, `#stickyBody svg`, `#dragPv svg` に `margin: 0 auto`) は **edit / view 両モード共通** で適用（`Ctrl+ホイール` ズームは拡大前後の SVG 実オフセット `ox0` / `ox1` を基準にカーソル追従）。🤖 edit モード側には保存ボタン右に目アイコンの `#bView` (`.edit-only`、2026-12-10 追加) を配置し、クリックで未反映の編集内容を `localStorage` (`EMBEDDED_DATA` 時は除く) と URL ハッシュ (`#z=` / `#src=`) へ書き出してから `?e` を外した URL へ遷移 (編集内容・選択ブロック維持)。倍率表示 `#zv` はクリックで `100%` → 全体表示 (`fitZoom`, `min 0.1`) → 元の倍率をループする `<button>`、右端 `#bEdit` は鉛筆 SVG アイコンボタン（クリックで `#hash` 維持のまま `?e` 付与 URL へ遷移）。

16. **スクロール時の上部アクター固定表示 (`#stickyWrap` / `#stickyHdr`)** <!-- 🤖 2026-12-10 実装・検証 -->
    - `#stage` 内で `#view` の兄弟要素として高さ 0・`position:sticky; top:-12px` の `#stickyWrap` → `#stickyHdr` を配置（`view.querySelector('svg')` を汚さず、トグル時のレイアウトずれ 0px・横スクロール・ズーム (`40%`–`300%`) に 1:1 追従）。
    - `layout(m)` で上部 `box` 見出し (`stickyPbox`)・上部配置アクター/参加者ボックス (`createY[i] == null` の `stickyBoxes`)・接続用ライフライン片 (`stickyLife`) のみを `[hdrY0, hdrY1]` (`hdrY1 = top + BH + 10`) で切り出した `stickySvg` を生成し、`stage.scrollTop > 12 + geo.hdrY0 * zoom - 4` で `.on` 表示。
    - 下端境界は `#stickyBody`＋`<svg id="stickyWave">`（`24×13` の C1 連続 `<pattern id="stickyWavePat">`）による 2 本の平行波線セパレータとし、2 本の波線の間を `.sw-gap{fill:var(--panel)}` で空白塗り潰し（ライト/ダーク自動追従）。
    - `applySel()` は `#view` と `#stickyBody` の両方に `.sel` を同期。

17. **ブロック上辺ドラッグ開始位置変更・選択中ブロック内部移動・削除メニュー分割** <!-- 🤖 2026-12-10 実装・検証 -->
    - `closeBlock` で全ブロック (`rect` / `alt` / `loop` / `opt` / `par` / `critical` / `break` / `group`) の `bstart` `<g>` 内に `<rect class="bbody">`（非選択時は `pointer-events: none`、`.sel .bbody` のみ `pointer-events: all; cursor: move`）と `<line class="btop">`（`cursor: ns-resize`、`stroke-width="10"`）を追加。
    - `.btop` ドラッグ (`D.mode = 'btop'`) は `moveRange` によりブロック開始行のみ移動（初回直下 `else`/`and`/`option` または `blockEnd` を超える移動および他ブロック境界と交差する移動を拒否）。上方向拡大時は境界を跨いだ行へ `+2` 空白インデント付与、下方向縮小時は `-2` 空白デデントを行い、ブロック終端 `end` は変更しない。
    - 🤖 `moveRange` はトップレベル (深さ 0) のブロック開始行の直前に空行を自動挿入。下方向縮小時は開始行の直前にあった区切り空行 (深さ 0・ヘッダ直後以外) を除去してから新位置の直前に再挿入するため、上→下と往復しても跨いだ行の間に空行は残らない (2026-12-10 修正、修正前は `m1` と `m2` の間に空行が残存)。往復後も `loop` 直前の空行 1 行は自動挿入規約により残る。
    - 🤖 ドラッグ中プレビュー (`dragPreview` の FLIP) の移動量は、軸ごとに「移動量が小さい側の辺」を基準にする (`least(o.left-r.left, o.right-r.right)` / 上下も同様。大きさが同じ要素は従来どおり)。大きさが変わる要素を左上基準で旧位置から滑らせると、動かしていない側の辺まで動いて見えるため: 上辺ドラッグで下辺が最大約 27px (2026-12-10 ユーザー指摘・修正)、box の左辺ドラッグで右辺が約 96px 右へ飛んでから戻る (2026-12-11 ユーザー指摘「ブロックの左辺をドラッグした場合右辺が不自然に動く」・修正)。動かしていない辺は周囲の要素 (box ならその側のメンバー) と同じ量だけ動く。
    - 🤖 上辺を下げて中身 (最初の区切り `else`/`and`/`option` または `end` まで) が空になる移動は `moveRange` で拒否 (2026-12-10 修正)。修正前は空ブロックの最小高さ 24px 確保により下辺位置が変化 (サンプルの入れ子 `rect` で +16px)。
    - 🤖 `.btop` / `.bbody` はライフライン交差部では掴めない (ライフラインのヒット領域 `.lh` が前面)。ライフライン上から内部ドラッグを開始するとメッセージ追加になる (2026-12-10 動作検証で確認)。
    - ブロック選択中は `.sel .bbody` によりブロック内の空白領域ドラッグで `rangeOf(D.line)`（開始行〜`end` のブロック全体）を移動。`bgS` の描画順が内側要素より背面のため、内側ブロック・メッセージ・Note 等が前面優先でヒット。
    - ブロック (`bstart`) 右クリックメニューでは従来の「囲みを解除」＋「削除」を **「削除」**（`unwrapBlock` により囲み行のみ解除し内容は保持）と **「削除(内容含む)」**（`rangeOf(n)` 全行削除）へ分割。

18. **アクター/参加者 0 件時のブロック・タイトル描画** <!-- 🤖 2026-12-10 実装・検証 -->
    - `layout(m)` で `n === 0`（アクター/参加者なし）でもブロック (`bstart`/`bsep`/`bend`) または `title` が存在する場合は SVG を描画（空白・空図のみ従来どおり案内文を表示）。
    - `BH = 0`・基準幅 `W = 240`・`stickySvg = ''` とし、`closeBlock` でタブ幅＋条件/セパレータラベル幅に収まる最小幅（160px 以上）で中央配置・入れ子拡張して描画（空 `rect` も最小高さ 24px を確保）。Mermaid / PlantUML 両対応。

19. **単体 HTML (`.html`) 保存 (`buildStandaloneHtml` / `saveAsHtml`)** <!-- 🤖 2026-12-10 実装・検証 -->
    - 「保存 ▾」(`#bSave`) メニューに **「🌐 単体 HTML (.html) で保存...」** を追加（`showSaveFilePicker` 対応時は `.html`/`.htm` 保存、非対応時は `dl()`）。`doc.handle` や編集元ファイル名は上書きしない。
    - `buildStandaloneHtml(saveName)` で `document.documentElement.cloneNode(true)` を複製し、実行時要素 (`#menu`, `#colPop`, `#pumlPop`, `#edit*`, `#dragPv`, `#view`, `#stickyBody`, `.view-only` 等) を初期化の上、`<head>` に `<script id="embedded-data" type="application/json">`（`{src, name, md, lang, idx, crlf}`、`</>` を `\u003c`/`\u003e` エスケープ）を埋め込んで自己完結 HTML を出力。
    - `init()` の読込優先順を URL `#z=`/`#src=` ＞ `EMBEDDED_DATA` ＞ `localStorage` ＞ `SAMPLE` とし、`EMBEDDED_DATA` 存在時は `localStorage` 書換・IDB ハンドル自動復元をスキップ。出力 HTML 単体で view モード初期表示・複数ブロック切替・`#bEdit` (`?e`) による編集モード切替と再エクスポートが可能。

20. **メッセージ右クリックメニューの矢印行: 実描画に沿ったアイコン表示** <!-- 🤖 2026-12-10 実装・検証。ユーザー指示「ASCIIコードでは実際の表示が分からない。グラフィカル表示に沿った表示を」 -->
    - 矢印ボタンは記法文字列 (`->>` 等) ではなく SVG アイコンで表示 (`arrowIcon(a,self,dir)`)。線種 (実線 / 破線 `6 4`)・矢じり (塗り / 開 / ✕ / 無し / 両端) は図の marker (`mF` / `mO` / `mX`) と同寸、色は `currentColor` (選択中 `.on`・ダークテーマに追従)。
    - 向きは対象メッセージの実描画に合わせる: 通常メッセージは送信元→宛先の左右関係 (`dir`) と逆向き種別で矢じりの左右が決まり、自己呼び出しはライフライン付きの折返し (右 / 左) で描く。
    - 描画スタイルの判定は `arrowStyle(a)` (`{bi,rev,dash,head}`) に一本化し、`drawMsg` とアイコンで共有 (表示の食い違い防止。図の描画は変更前と画素単位で同一であることを確認)。
    - ツールチップ (`title` / `aria-label`、`arrowTip`): 「実線・塗り矢印（同期呼出）  記法: ->>」の形式 (線種・矢じり・用途・向き + 現在の記法での表記)。用途の語は `SAMPLE` の説明に合わせる (塗り: 同期呼出 / 応答、開: 非同期送信 / 非同期応答、✕: 失敗/破棄 / エラー通知、双方向: 双方向同期 / 双方向ストリーム)。
    - レイアウト: `.row.arr` を 4 列グリッド (実線・破線が交互に並ぶ)。`mbtn` は `html` (内部生成 SVG) と `tip`、`showMenu` の行は `cls` に対応。
    - PlantUML 記法では 12 個のみ表示: 同じ表記になる 4 個 (内部 `->` / `-->` / `<-` / `<--`。PlantUML の `->` / `-->` / `<-` / `<--` は塗り矢印として読み戻される) を重複表示しない。
    - 🤖 確認した事実: `<-` / `<--` は `<<-` / `<<--` と同じ描画 (塗り矢じりの逆向き) で、Mermaid 記法のメニューでは同じアイコンが 2 組並ぶ。一方 `REV_PAIR` と PlantUML 変換の警告は `<-` / `<--` を矢じり無し `->` / `-->` の逆向きとして扱っており、扱いが食い違う (2026-12-10 確認、未変更)。

21. **マウスカーソルはドラッグ時の動きに合わせる** <!-- 🤖 2026-12-10 実装・検証。ユーザー指示「上下移動をするオブジェクトは上下移動のマウスカーソルに」 -->
    - 上下移動のみ = `ns-resize`: メッセージの線の中央部とラベル、ブロックの枠・タブ (`bstart`)、選択中ブロックの内部 (`.sel .bbody`)、区切り (`bsep`)、ブロック上辺 (`.btop`)・下辺 (`bend`)、`destroy` ✕、PlantUML の途中生成参加者 (`data-vonly`。左右移動は不可のため)。以前はメッセージ・ブロック枠・区切り・`destroy` が 4 方向の `move` だった。
    - 左右のみ = `ew-resize`: メッセージの線の両端 (接続先変更。通常は端から `MSG_END_HIT = 18`、自己呼び出しは折返し先端から `SELF_END_HIT = 12`)、Note の左右端の内側 `NOTE_EDGE_HIT = 10` (範囲変更。非選択時も対象、2026-12-11 追加)、端点ハンドル `.mh`、Note ハンドル `.nh`、box 端 `.bedge`。メッセージ端と Note 端はカーソル表示用の透明ゾーン `.hz` を `.hit` / Note の上に描く。ドラッグ種別の判定自体は従来どおり `pointerdown` の x 距離で行い、判定幅の定数を `.hz` の描画と共有 (境界ちょうどの点でも一致するよう判定は境界を含む `<=` / `>=`)。
    - 上下左右 = `move`: Note 本体、参加者 (左右の並べ替え + 下方向ドラッグで途中生成化、Mermaid の途中生成参加者も同じ)。
    - ドラッグ中 (pointer capture 中は `#view` のカーソルが使われる): `dragCursor(p)` が動きの向きに合わせて設定 (2026-12-11 ユーザー指示「横移動の場合も縦移動と同様になるように」で左右にも対応)。上下移動 (`move` / `btop` / PlantUML の途中生成参加者) = `ns-resize`、左右 (`to` / `from` / `nL` / `nR` / `bedge`) = `ew-resize`、Note 本体 = `move`、新規メッセージ = `crosshair`、参加者はその時点の向き (`isPartVert`) で並べ替え = `ew-resize` / 生成位置の変更 = `ns-resize`、Ctrl 押下中のコピーは `copy`。
    - view モードは従来どおり全て `default`。
    - 🤖 box の端を動かして図の幅が変わると、参加者の間隔の再計算と中央寄せにより動かしていない側の辺も周囲の参加者と一緒に動く (例: 左辺を左へ広げて A を追加 → 右辺とメンバー C が同じく 9px 左へ。2026-12-11 計測、レイアウト由来のため未変更)。
    - 検証 (Playwright): 図全体を 7px 格子で走査し、各点で「ホバー時のカーソル」と「その場で押下したときの `drag.mode`」を照合。Mermaid 1618 点・PlantUML 399 点・box / Note 入りの図 1182 点で例外なく一致。ドラッグ中カーソルは 9 種のドラッグで確認。box の左右端ドラッグ 4 通りで、プレビュー中に動かしていない側の辺がその側のメンバーから離れないことを確認。図の描画は変更前と画素単位で同一。

## シーケンス図レンダラ比較 (`seq_renderers_comparison.html`)

比較対象9レンダラ: `mermaid.js (公式)`, `Obsidian (Mermaid)`, `seqedit.html`, `PlantUML`, `SequenceDiagram.org`, `WebSequenceDiagrams`, `D2 (sequence)`, `Swimlanes.io`, `js-sequence-diagrams`

- **セクション1（メッセージ・矢印表現 全18項目）**:
  - 実線/破線 × 矢じり無し/塗り/開/半矢じり(上下)/✕終端/●終端/双方向、自己呼び出し(右折返し `A->A` / 左逆折返し `A<-A`)、外部ゲート (`[->A`)。
- **セクション2（矢印ラベル表現 全7項目）**:
  - 基本付与・省略、複数行・改行、文字装飾、文字色・矢印色変更、リンク/アイコン/数式（Obsidian は `link A: Label @ obsidian://...` に対応、`class internal-link` は非対応）、配置揃え、番号書式 (`Autonumber` 連携)。
- **セクション3（参加者・活性区間・複合フラグメント・注釈 全11項目）**:
  - 矩形/人型/別名、特殊形状 (DB/Queue、Obsidian は v1.8+ / Mermaid 11.10+ で `A@{type:database}` 対応)、グループ囲み (`box`) と色指定方式（`mermaid.js` / `Obsidian` / `seqedit.html`: `rgb()` / `rgba()` / `hsl()` / `hsla()` / CSS色名 / `transparent` 対応・`#hex` 不可、`PlantUML`: `#色名` / `#Hex` / `#RRGGBBaa`、`SequenceDiagram.org`: `#色名` / `#Hex`、`D2`: `style.fill`）、途中生成・消滅 (`create`/`destroy`)、活性バー、時間遅延、複合フラグメント (`alt`/`loop` 等)、背景ハイライト (`rect`)、ノート、区切り線/参照 (`==` / `ref`)、自動採番。
- **セクション4（背景ハイライト・Box の色指定 & 透過仕様サンプル）**:
  - 対応6レンダラ（`mermaid.js`, `Obsidian (内蔵 Mermaid)`, `seqedit.html`, `PlantUML`, `SequenceDiagram.org`, `D2`）の具体的な色指定・透過サンプルコードを収録。

## アプリモードでの起動 <!-- 🤖 AI 追記: 2026-12-02 / 2026-12-05 確認 -->

- `seqedit` で `mise run app` → `node launch-app.mjs` が Chrome を `--app=file:///…/seqedit.html --window-size=1400,900` で起動。
- Chrome のパスは `CHROME` 環境変数 → 各 OS の標準パスの順に探す。引数で別の HTML も指定できる (`node launch-app.mjs ../mdedit.html`)。
- file:// で開くため PWA としてのインストールは不可 (manifest/Service Worker は http(s) が必要)。
- file:// で開いたページでは Chrome メニューの「ショートカットを作成」がグレーで使えない (2026-12-02 ユーザー確認)。ブラウザの操作でアプリ化するには http(s) で配信する必要がある。
- `mise run shortcut` (`launch-app.mjs --shortcut`) でショートカットを作成: Windows はデスクトップ ([Environment]::GetFolderPath('Desktop')) の `seqedit.lnk` (WScript.Shell)、Linux は `~/.local/share/applications/seqedit.desktop`、mac は `~/Desktop/seqedit.command`。Windows のみ動作確認済み (2026-12-02)。

## 動作検証 <!-- 🤖 AI 追記: 2026-12-10 -->
- Edge headless + Playwright (playwright-core 1.64.1、`file://` 直接、`TEMP`/`TMP` を Temp 外へ変更) で 109 項目 PASS・pageerror なし。
- 検証済み: view / edit モード、`#sBlk` 切替、`#zv` 循環、上部アクター固定、Delete / Ctrl+X / Ctrl+Z、Mermaid→PlantUML 同意モーダル、Demo、ブロック上辺・内部ドラッグ、削除メニュー分割、アクター 0 件描画、単体 HTML 保存 (`dl()` 経路) と出力 HTML の再表示・再エクスポート、メッセージ移動・Ctrl+ドラッグ複製・`#dragPv`、box 作成・端ドラッグ、ダーク / ライト配色と実行中切替、上辺ドラッグ中プレビューの下辺固定、`#bView` / `#bEdit` 往復、矢印メニューのアイコンと実描画の一致 (通常 2 方向・自己呼び出し・PlantUML、全矢印種)、カーソルとドラッグ動作の一致 (全域走査・ドラッグ中・view モード)、box 左右端ドラッグ時に反対側の辺が不自然に動かないこと、`.md` / 図なし `.md` / `.puml` のドロップ読込。
- 未検証: `showSaveFilePicker` 経由の保存、`EyeDropper`。
- テスト作成時の注意: 線の端を狙うときは `boundingBox()` (stroke 幅ぶん左右にも広がる) でなく `x1`/`x2` を `getScreenCTM()` で画面座標へ変換して使う。
- テスト作成時の注意: 参加者ボックス `.el[data-kind=part]` は上下 2 個ずつ描画 (参加者 2 名で 4 個)。ドラッグ開始点は `elementFromPoint` で対象クラスに当たる座標を走査して決める。

## 図ブロックの無い Markdown を開く <!-- 🤖 AI 追記: 2026-12-09 ユーザー指示「mermaid 図がなくてもファイルを開けるとする (md 形式として)」 -->
- `loadText`: 拡張子 `.md` / `.markdown` は図ブロックが無くても `doc.md = true` で全文を開く (以前は「シーケンス図ブロックが無いため開けません」で拒否)。トースト「Markdown として開きました…」、ファイル名表示 `[Markdown・図なし]`
- `update`: `doc.md && !curBlk` のときは空文字を `parse` (Markdown 本文を図として解釈しない)。図の欄は「シーケンス図ブロックなし (図の欄を右クリック →「参加者を追加」で末尾に図ブロックを追加)」
- `addParticipant`: 図なし Markdown では末尾に ```` ```mermaid ```` (記法 PlantUML 選択時は ```` ```plantuml ````) ブロックを追加し参加者 1 名を編集状態に
- `reloadFromExternal`: 外部更新で図ブロックが無くなっても中止せず Markdown のまま反映 (`md: doc.md || d.md`)
- 検証 (Edge、Playwright `scratchpad/seqmd/t.cjs`): 図なし md (CRLF) → 全文表示・エラー 0・図欄に案内 → 右クリック「参加者を追加」で ```` ```mermaid ```` ブロック追加・参加者 1・CRLF 維持 → 外部更新で図なしに戻しても `[Markdown・図なし]` → 図ありの .md・.mmd は従来どおり。pageerror なし。スクリーンショット `1_nodiagram.png` / `2_added.png`
