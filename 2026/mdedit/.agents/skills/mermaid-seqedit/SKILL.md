---
name: mermaid-seqedit
description: Mermaid sequenceDiagram / PlantUML シーケンス図の単一HTMLエディタ (seqedit.html) の設計・SVGレイアウト仕様と、主要9シーケンス図レンダラ比較表 (seq_renderers_comparison.html) のリファレンス。シーケンス図エディタの改修やレンダラ比較時に参照。
generated: AI
update: 2026-12-23 # 🤖 2026-12-19 Specification.md・Mermaid 公式照合・MDEDIT_QS/MDEDIT_HASH 削除・fileDrag 通知、2026-12-23 スキル同期 (前回 2026-12-17)
---

<!-- 🤖 AI 生成: 2026-11-20 作成、2026-12-16 更新（seqedit.html・launch-app.mjs 実コードおよび Chrome 実機確認に基づく） -->

# mermaid-seqedit — Mermaid シーケンス図エディタ & レンダラ比較

## 対象ファイル

- エディタ本体: `seqedit/seqedit.html`（`2026/mdedit/` からの相対パス）
- 9レンダラ比較表: `seqedit/seq_renderers_comparison.html`（`2026/mdedit/` からの相対パス）
- 🤖 仕様書: `seqedit/Specification.md`（🤖 AI 生成。`seqedit_c.html` から起こした仕様書。seqedit_g の元、以後の変更も一部追記）
- 🤖 仕様メモ (2026-12-13 時点で作業フォルダに無し): `seqedit/Readme.md`（ユーザーが書く文書。見出し「概要」「基本デザイン」「詳細仕様」。2026-12-11 時点の基本デザインは「背景色は白」「マウスカーソルは操作可能な場合はかならず内容に応じて変更」の 2 項目。実装とスタイル案はこの内容に合わせる。AI が本文を書き込んだ直後にユーザー側の内容で置き換わった経緯があるため、指示なしに上書き・追記しない）
- 🤖 派生版 (2026-12-12 に作業フォルダから削除済、ユーザー操作。h の最新版が `seqedit.html` に置換。以下 3 行と項目 27・28・末尾節は経緯として残す)
- 🤖 スタイル案: `seqedit/seqedit_a.html`（A: Aurora）、`seqedit/seqedit_b.html`（B: Ink）。項目 27 を参照
- 🤖 コンパクト表示版: `seqedit/seqedit_c.html`（`seqedit.html` + コンパクト表示。項目 28 を参照）
- 🤖 仕様書ベース再実装版: `seqedit/seqedit_g.html`（`seqedit/Specification.md` から実装）、GUI 変更版: `seqedit/seqedit_h.html`（g と同一スクリプト）。末尾「仕様書ベース再実装版」節を参照
- 🤖 アプリ起動・タスク定義: `seqedit/launch-app.mjs`, `seqedit/mise.toml`
- 🤖 スナップショット: `seqedit.261211.html`（95a04c37 (2026-12-11) の `seqedit.html` と同一 (git hash-object 一致、2026-12-13 確認)。h 系 GUI への置換前の本体）、`seqedit.261210.html`（95a04c37 で削除済。`2026-12-10` 時点の `seqedit.html` スナップショット。現行との差分は上辺ドラッグ往復時の空行残存修正 (`moveRange`)・プレビューのブロック枠アニメ抑止 (`dragPreview`、後に移動基準変更へ一般化)・`#bView` 追加・中身が空になる上辺ドラッグの拒否・矢印メニューのアイコン化・カーソルをドラッグの向きに合わせる変更 (上下 / 左右)・プレビューの移動基準変更 (動かしていない辺を固定)・向きスイッチ・右クリックメニューのピン留め・Mermaid メッセージ行の空白維持・メニュー上の呼び名 Group と参加者メニューの整理・選択系 GUI の不具合 5 件の修正・`<-` / `<--` の矢じり無し化・PlantUML の種別ごとの絵の 14 点、単体 HTML 保存・アクター 0 件ブロック描画・ブロック上辺/内部ドラッグ・削除メニュー分割・view モード対応込み）、`seqedit.261202.html`（CRLF。7621587 (2026-12-09) 直前の版。現行とは footer 廃止・描画順・title 複数行化の差分あり、2026-12-09 確認）、`seqedit.261127.html`（PlantUML 対応前の旧版）

## `seqedit.html` の主要仕様・レイアウト規約

1. **対応矢印 (`ARROWS` / `MSG` 正規表現)**
   - 前向き・双方向10種: `->>`, `-->>`, `->`, `-->`, `-x`, `--x`, `-)`, `--)`, `<<->>`, `<<-->>`
   - 逆向き・左折返し6種: `<-`, `<--`, `<<-`, `<<--`, `(-`, `(--`（自己呼び出しでは左側ループ描画、参加者間では逆向き矢印として描画。🤖 矢じりは `<<-` / `<<--` が塗り、`<-` / `<--` が無し、`(-` / `(--` が開、2026-12-11 修正・項目 25）
   - 双方向矢印（`<<->>`, `<<-->>`）は `marker-start="url(#mF)"` と `orient="auto-start-reverse"` で両端塗り矢じりを描画。

   - 🤖 アクター名と矢印の間の空白 (2026-12-11 公式情報で確認): Mermaid は空白ありでも受け付ける。公式リポジトリの構文定義 (`packages/diagram-sequence/grammar/sequence.ebnf`、develop ブランチ) に、空白を読み飛ばす規則 `- /\s+/`、「A participant id and an invalid id lose the blanks around them.」、矢印直後について「A run of blanks is skipped first」の記載。公式ドキュメント (https://mermaid.js.org/syntax/sequenceDiagram.html) の例は大半が空白なし (`Alice->>John: Hello John, how are you?`) で、Background Highlighting の例のみ空白あり (`Alice ->>+ John: ...`)。空白に関する明文の規則はドキュメントには無い。`seqedit.html` は `MSG` 正規表現が矢印前後の `\s*` を許すため両方読める。
   - 🤖 書き出しの空白 (2026-12-11 ユーザー指示「Mermaid では空白無しで。ただし、もともと空白を入れていればそれを維持するように」): Mermaid で新しく作る行 (追加・ライフラインのドラッグ・PlantUML からの変換・サンプル) は空白なし (`A->>B: msg`)。既存の行を編集する場合 (矢印・活性化・方向スイッチ・端のドラッグ・ID 変更) は元の行の空白をそのまま維持: `msgP` が `MSG_SP` (`MSG` と同じ矢印の並びで区切りの空白も捕捉) で `sp = {b, sa, st, bc, ac}` (送信元と矢印の間 / 矢印と活性化記号の間 / 宛先の前 / コロンの前 / コロンの後) を記録し、`msgS` がそれを使って書き出す。活性化記号を新たに付ける場合は矢印の直後に置き、空白は宛先の前に残す (`Alice ->> John` → `Alice ->>+ John`、公式ドキュメントの例と同じ形)。文言のインライン編集 (`setText`) は最初の `:` より前を元のまま残す。PlantUML 記法は従来どおり空白あり (`A -> B : msg`) で書き出す。`MSG` の矢印の並びを変えるときは `MSG_SP` も同じにする。

2. **自己呼び出し (`a === b`) の描画**
   - 右折返し（通常）: `M${x1} ${y}H${x1+32}A4 4 0 0 1 ${x1+36} ${y+4}V${y+6}A4 4 0 0 1 ${x1+32} ${y+10}H${x1+2}`（角は半径 4 の丸め）、ラベル中心 `x1 + 18`（`data-self="1"`）。
   - 左折返し（`<-`, `<--`, `<<-`, `<<--`, `(-`, `(--`）: `M${x1} ${y}H${x1-32}A4 4 0 0 0 ${x1-36} ${y+4}V${y+6}A4 4 0 0 0 ${x1-32} ${y+10}H${x1-2}`、ラベル中心 `x1 - 18`（`data-self="-1"`）。右クリックメニューの「折返し」スイッチ (左折返し / 右折返し、項目 22) で左右反転（`#bFlip` ボタンは無い、2026-12-09 確認。2026-12-11 に「⇄ 折返し左右を反転」ボタンからスイッチへ変更）。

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
   - 🤖 参加者 (`actor` / `participant`) 右クリック「Group を作成」(`createBoxFor(i)`, 2026-12-09。2026-12-11 に「グループ (box) を作成」から改名し常時表示へ、項目 24): 作成できるのは `box` 未所属かつ非 `create` の参加者のみ。`reorderParts(L,i,i)` で宣言を先頭へ正規化後、対象行を `box rgba(59, 130, 246, 0.14) グループ` ... `end`（PlantUML: `box "グループ" #3B82F624` ... `end box`）で包み、box 行を選択・インライン編集開始。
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
    - `layout(m)` で上部 `box` 見出し (`stickyPbox`)・上部配置アクター/参加者ボックス (`createY[i] == null` の `stickyBoxes`)・接続用ライフライン片 (`stickyLife`) のみを `[hdrY0, hdrY1]`（🤖 2026-12-13 修正: `hdrY0 = hasBox ? top - boxHeaderH - 2 : top - 6` で選択中 `.sel .pbox` 上辺 2px 枠線および `.sel .box` 上側光彩のクリップを防止、`hdrY1 = top + BH + 10 + 6 / zoom` で波線との重なり 6px 分を補填し低ズーム時の参加者箱欠けを防止）で切り出した `stickySvg` を生成し、`stage.scrollTop > 12 + geo.hdrY0 * zoom - 4` で `.on` 表示。
    - 下端境界は `#stickyBody`＋`<svg id="stickyWave">`（`position:relative; margin-top:-6px` で `#stickyBody` 下端に 6px 重ね、`24×13` の C1 連続 `<pattern id="stickyWavePat">`）による 2 本の平行波線セパレータとし、2 本の波線の間のみ (`M0 3Q6 .5 12 3T24 3V9Q18 11.5 12 9Q6 6.5 0 9Z`) を `.sw-gap{fill:var(--panel)}` で塗り潰し、上の波線より上は透過させてグループ背景・ライフラインが上の波線輪郭まで白欠けなく接する（ライト/ダーク自動追従、🤖 2026-12-13 修正）。
    - `applySel()` は `#view` と `#stickyBody` の両方に `.sel` を同期。🤖 `VIEW_MODE` 時は `body.view-only #stickyHdr *` に `cursor:default!important; pointer-events:none!important` を適用し、固定 Group ヘッダの `<title>` も出力しない（2026-12-13 修正）。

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
    - 🤖 `<-` / `<--` が `<<-` / `<<--` と同じ描画 (塗り矢じり) になり `REV_PAIR`・PlantUML 変換の扱い (矢じり無し) と食い違っていた件は 2026-12-11 に修正 (項目 25)。修正後、通常メッセージでは `<-` / `<--` のアイコンは `->` / `-->` と同じ絵 (向きの無い線) になる。

21. **マウスカーソルはドラッグ時の動きに合わせる** <!-- 🤖 2026-12-10 実装・検証。ユーザー指示「上下移動をするオブジェクトは上下移動のマウスカーソルに」 -->
    - 上下移動のみ = `ns-resize`: メッセージの線の中央部とラベル、ブロックの枠・タブ (`bstart`)、選択中ブロックの内部 (`.sel .bbody`)、区切り (`bsep`)、ブロック上辺 (`.btop`)・下辺 (`bend`)、`destroy` ✕、PlantUML の途中生成参加者 (`data-vonly`。左右移動は不可のため)。以前はメッセージ・ブロック枠・区切り・`destroy` が 4 方向の `move` だった。
    - 左右のみ = `ew-resize`: メッセージの線の両端 (接続先変更。通常は端から `MSG_END_HIT = 18`、自己呼び出しは折返し先端から `SELF_END_HIT = 12`)、Note の左右端の内側 `NOTE_EDGE_HIT = 10` (範囲変更。非選択時も対象、2026-12-11 追加)、端点ハンドル `.mh`、Note ハンドル `.nh`、box 端 `.bedge`。メッセージ端と Note 端はカーソル表示用の透明ゾーン `.hz` を `.hit` / Note の上に描く。ドラッグ種別の判定自体は従来どおり `pointerdown` の x 距離で行い、判定幅の定数を `.hz` の描画と共有 (境界ちょうどの点でも一致するよう判定は境界を含む `<=` / `>=`)。
    - 上下左右 = `move`: Note 本体、参加者 (左右の並べ替え + 下方向ドラッグで途中生成化、Mermaid の途中生成参加者も同じ)。
    - ドラッグ中 (pointer capture 中は `#view` のカーソルが使われる): `dragCursor(p)` が動きの向きに合わせて設定 (2026-12-11 ユーザー指示「横移動の場合も縦移動と同様になるように」で左右にも対応)。上下移動 (`move` / `btop` / PlantUML の途中生成参加者) = `ns-resize`、左右 (`to` / `from` / `nL` / `nR` / `bedge`) = `ew-resize`、Note 本体 = `move`、新規メッセージ = `crosshair`、参加者はその時点の向き (`isPartVert`) で並べ替え = `ew-resize` / 生成位置の変更 = `ns-resize`、Ctrl 押下中のコピーは `copy`。
    - view モードは従来どおり全て `default`。
    - 🤖 box の端を動かして図の幅が変わると、参加者の間隔の再計算と中央寄せにより動かしていない側の辺も周囲の参加者と一緒に動く (例: 左辺を左へ広げて A を追加 → 右辺とメンバー C が同じく 9px 左へ。2026-12-11 計測、レイアウト由来のため未変更)。
    - 検証 (Playwright): 図全体を 7px 格子で走査し、各点で「ホバー時のカーソル」と「その場で押下したときの `drag.mode`」を照合。Mermaid 1618 点・PlantUML 399 点・box / Note 入りの図 1182 点で例外なく一致。ドラッグ中カーソルは 9 種のドラッグで確認。box の左右端ドラッグ 4 通りで、プレビュー中に動かしていない側の辺がその側のメンバーから離れないことを確認。図の描画は変更前と画素単位で同一。

22. **メッセージ右クリックメニューの向きスイッチ** <!-- 🤖 2026-12-11 実装・検証。ユーザー指示「"方向を反転"について、"逆方向" ( 〇) "順方向" のようにスイッチUIにして」 -->
    - 旧「⇄ 方向を反転」/「⇄ 折返し左右を反転」ボタンを、状態が見えるスイッチ行 (`.row.dirsw`、`showMenu` の `sw2` 項目) に変更。通常メッセージ: 見出し「方向」、「← 逆方向」― つまみ ―「順方向 →」。自己呼び出し: 見出し「折返し」、「左折返し」― つまみ ―「右折返し」。
    - つまみの位置 = 実際の描画の向き: 右 = 矢じりが右向き (順方向) / 右折返し、左 = 左向き (逆方向) / 左折返し。判定は矢印メニューのアイコンと同じ (`(arrowStyle(a).rev ? -1 : 1) * dir`、`dir` は送信元と宛先の左右関係)。逆向き記法 (`A<<-B`) や送信元が右にある場合 (`B->>A`) も描画どおりに「逆方向」と表示。
    - 操作: つまみ部分 (`.swt`、`role="switch"` / `aria-checked`) のクリックで切替、左右のラベル (`.swl`、現在側は `.cur` で強調) のクリックでその向きへ (すでにその向きなら変化なし)。いずれもメニューは閉じる (他の行と同じ)。
    - 切替の動作は従来と同じ: 通常メッセージは送信元と宛先の入替、自己呼び出しは `REV_PAIR` による記法の入替。左折返しの記法が無い矢印 (`-x` / `--x` / `<<->>` / `<<-->>` の自己呼び出し) はスイッチを無効表示 (従来はクリックしても変化なし)。

23. **右クリックメニューのピン留め (項目を選んでもメニューを閉じない)** <!-- 🤖 2026-12-11 実装・検証。ユーザー指示「右クリックメニューでは要素選択でメニューを消さない方法を選択可能に」「メニュー右上にピンアイコンで指定」 -->
    - 図の右クリックメニュー (要素・空き領域) の右上にピンボタン (`#menu>button.pin`、`aria-pressed`)。オフ = 斜めの輪郭、オン = 直立の塗り (アクセント色)。状態は `menuKeep` に保持し `localStorage` の `seqedit.menuPin` (`'1'` / `'0'`) に保存。保存メニュー (`#bSave`) にはピンなし (`showMenu` の第 4 引数 `ctx` がある場合のみ表示)。
    - ピンがオンの間、メニュー項目は `menuRun(f)` 経由で実行後もメニューを閉じず、`reopenMenu(ctx)` が「実行後に選択されている要素」のメニューを同じ位置に作り直す (選択表示・矢印アイコンの向き・スイッチが追従)。対象: 矢印・活性化・方向スイッチ・種別・位置・並び・クイック色・自動採番・複製 など。
    - 従来どおり閉じるもの: インライン編集が開く操作 (文言を編集・囲む・追加系)、カラーピッカー、確認ダイアログを伴う非同期処理 (記法変換)、対象が無くなる操作 (削除)。Esc・メニュー外クリック・利用者のスクロールでも閉じる。
    - 作り直し直後 200ms (`menuHold`) は `#stage` のスクロールイベントで閉じない (図が短くなる操作でスクロール位置が詰められても開いたままにするため)。
    - メニュー表示中にメニュー以外の操作 (Delete キー・取り消しなど) で図が変わった場合は、`update()` が古い内容のメニューを閉じる (ピンの有無によらない。以前は古い行番号のままのメニューが残った)。
    - テスト作成時の注意: 背景ハイライト (`rect`) の左端付近はライフラインの当たり判定 `.lh` が前面に来ることがある。右クリック位置は `elementFromPoint` で対象グループに当たる点を走査して決める。

24. **メニュー上の呼び名は「Group」(記法上は `box`)** <!-- 🤖 2026-12-11 実装・検証。ユーザー指示「コードでは "group" ではなく "box" だが、利用者としては、Actor を Group する用途で使用するのでメニュー上 "Group" とせよ」「メニューに "group" を追加」「"参加者" を削除」(選択肢 a) -->
    - 利用者向けの表示 (メニュー項目・ツールチップ) では参加者の囲みを「Group」と呼ぶ。記法・コード上の識別子 (`box` / `pbox` / `createBoxFor` / `unwrapBox` / `.bedge`) はそのまま。
    - 参加者メニュー: 「Group を作成」を常に表示。作れない場合は理由付きで無効表示 (`dis` + `tip`): 途中生成の参加者は「Group を作成（途中生成は不可）」、所属済みは「Group を作成（所属済み）」。「参加者を追加」は参加者メニューから外し、空き領域のメニューにのみ残す。
    - Group (`pbox`) のメニュー: 「Group 名・色を編集」「Group を解除」(旧「グループ名・色を編集」「Box を解除」)。端のドラッグのツールチップは「ドラッグで Group の範囲を変更」。
    - 新規 Group の既定の名前 (図に表示される文字列) は従来どおり「グループ」。
    - 🤖 途中生成の参加者を Group に入れられない根拠 (2026-12-11 公式リポジトリの構文定義で確認): `Box @Box = box restOfLine { Participant nl | nl } end` で、`box` の中身は `Participant` (participant / actor / destroy の宣言) のみ。`Create` (`create participant`) は含まれない。
    - 🤖 クイック色の行で選択中の色見本 (`.sw.on`) がアクセント色の塗りで表示されていた件は 2026-12-11 に修正 (「選択系 GUI の一括検査」の NG 2)。

25. **`<-` / `<--` は矢じり無し** <!-- 🤖 2026-12-11 実装・検証。ユーザー選択「`<-` / `<--` の描画を矢じり無しに修正」 -->
    - `arrowStyle` の逆向きの判定を `(` で始まる = 開 / `<<` で始まる = 塗り / それ以外 (`<-` `<--`) = 無し に変更。`REV_PAIR` (`->` ⇄ `<-`) と PlantUML 変換の通知 (矢じり無し線) の扱いに一致。
    - 図もメニューのアイコンも `arrowStyle` を共有するため同時に変わる。自己呼び出しの `A->A` (右折返し・矢じり無し) の折返しを反転すると `A<-A` (左折返し・矢じり無し) になる。
    - `<-` / `<<-` / `(-` 系は Mermaid 公式の構文定義 (`sequence.ebnf` の矢印トークン) には無い、このエディタ独自の記法。

26. **PlantUML の参加者の種別ごとの絵** <!-- 🤖 2026-12-11 実装・検証。ユーザー選択「PlantUML の database などを、種別ごとの絵で描画」 -->
    - `partKind(m,p)` (PlantUML は宣言キーワード `p.kw`、Mermaid は participant / actor) と `partIcon(kind,ix,iy,ink)` で、参加者の箱の左に種別の絵 (`<g class="pico" data-kind-ico>`) を描く: actor = 人型 (従来と同じ形)、database = 円柱、queue = 横向きの円柱、boundary = 縦棒につながる円、control = 上に矢じりの付いた円、entity = 下線の付いた円、collections = 重なった四角。participant は絵なし。
    - 絵のある参加者は箱の幅を 18px 広げ、文字を 8px 右へ寄せる (従来の actor と同じ扱い)。
    - PlantUML で表示名や ID を変えて宣言を書き直すとき (`setText` / `setPart`) も `p.kw` を使い、種別を保つ (以前は database などが participant に変わっていた)。
    - Mermaid へ変換すると database などは `participant` として出力する (従来どおり)。
    - テスト作成時の注意: 参加者は上下 2 個ずつ描かれるため、種別の絵を数えるときは `data-pi` ごとに 1 個を取る。人型の判定を `circle` の有無で行うと boundary / control / entity も該当する。

27. **スタイル案 (`seqedit_a.html` / `seqedit_b.html`)** <!-- 🤖 2026-12-11 作成・検証。ユーザー指示「いかしたGUIスタイルで２案作成。seqedit_a.html, seqedit_b.html」「Web動作検証し問題点はあらかじめ指摘」 -->
    - 作り: `seqedit.html` の写しの `</head>` 直前に `<style id="skin" data-skin="A|B">` を足しただけ (2 行目に生成元の注記、`<title>` に案の名前)。スクリプトと機能は本体と同一。生成スクリプトは `scratchpad/skins/build.cjs` (`node build.cjs <seqedit.html> <出力先>`)。本体を変更したら再生成が必要。
    - 案 A「Aurora」: 寒色 (藍〜水色) のグラデーション、丸いボタン、浮いたガラス板風のメニュー、参加者の箱は角丸 + 影、ライフラインは点線。
    - 案 B「Ink」: 白地に墨色の罫線と朱色のアクセント、角の立った直線的な部品、段差の影、メニューは墨色の枠、Note は付箋風。当初は生成り色の地 (名前は Kraft) だったが、Readme の「背景色は白」に合わせてライトの地色 (`--panel`) を白に変更。
    - Readme の「背景色は白」との関係: ライトでは本体・A・B とも図の欄・ソース欄・ヘッダーが白。OS がダーク設定のときは `prefers-color-scheme` により本体・A・B とも暗い配色になる (2026-12-11 時点、ユーザーへ確認中)。
    - 図の色は CSS のトークン (`--ink` `--panel` `--line-2` `--muted` `--accent` `--note` `--box` `--bar` `--tab`) を `cv()` で読んで決まるため、スタイル案はトークンの上書きで図の配色も変わる。図の文字のフォントは定数 `FONT` (幅の計測と共有) のため変えていない。
    - 図の文字の縁取りは `--panel` の色で描くため、図の欄の背景は `--panel` の単色 (不透明) のままにする。
    - SVG 内の `<style>` は本文側にあり後勝ちになる。図の部品を上書きするセレクタは `#view` / `#dragPv` / `#stickyBody` を前置する。選択時の強調 (`.sel …` の stroke / stroke-width / fill) と競合する性質は上書きしない (上書きしているのは `rx` / `filter` / `stroke-dasharray` のみ)。
    - 作成時に見つけて対処した点: (1) 等幅フォントに Cascadia Code を使うとソース欄の `->` `-->` `->>` が合字で矢印の字形になる → Cascadia Mono を使い、さらに `font-variant-ligatures:none` を指定。(2) 選択表示をグラデーションにすると水色側で白文字のコントラストが不足 → 濃い色のグラデーションに変更 (全色で 4.5 以上)。(3) `color-mix()` の計算値は `color(srgb r g b / a)` 形式になるため、検査スクリプトの色の解析を対応。(4) ヘッダーが 2 段に折り返す → 図の選択欄 `#sBlk` に `max-width:250px` (一覧を開けば全文が見える)。
    - Readme の「マウスカーソルは操作可能な場合はかならず内容に応じて変更」の検査 (`scratchpad/skins/cursoraudit.cjs`): 編集画面・各メニュー・カラーピッカー・インライン編集・確認ダイアログ・view モードで操作できる部品 360 個のカーソルを確認。本体に既定カーソルのままの箇所が 2 点あり修正 (autonumber のチェックボックス本体 → `input[type=checkbox]{cursor:pointer}`、カラーピッカーの数値ラベル → `#colPop .cp-num{cursor:pointer}`)。修正後は本体・A・B とも 0 件。
    - 検証時の注意: Playwright (Edge headless) を 3〜4 本同時に走らせると、操作回数の多い全域走査 (`t6`) が「Target crashed」で中断することがある。単独では A・B とも全 PASS。同時実行は 2 本までにする。
    - 検証 (`scratchpad/skins/skincheck.cjs`、本体 / A / B × ライト / ダーク): 文字と背景のコントラスト、メニューの幅と収まり、ヘッダーの横あふれ、カラーピッカーと確認ダイアログの収まり、view モードのボタン、再描画の所要時間、単体 HTML 保存にスタイルが含まれること。A・B は全項目 OK。本体は参加者の枠線 (`--line-2`) と背景のコントラストが 3 未満 (ライト 2.54 / ダーク 2.88、文字以外の部品の目安 3)。

28. **コンパクト表示 (`seqedit_c.html`)** <!-- 🤖 2026-12-11 実装・検証。ユーザー指示「seqedit_c.html コンパクトview表示機能を追加。矢印ラベルを可能な範囲で矢印の横(右か左)に配置。折り返しが必要な場合のみ矢印の上にラベルを表示するモード」 -->
    - 作り: `seqedit.html` の写し + コンパクト表示 + ラベル幅・行幅均等化 (ON / OFF 共通) (2 行目に生成元の注記、`<title>` は「(C: コンパクト表示)」)。本体・A・B には未反映。
    - 切替: query パラメタ `?c` 付与時のみ ON (`compactLbl`、`?e` と同じ扱い。ユーザー指示「queryに?cでコンパクトモードとして」)。ヘッダーの倍率ボタン右の `#bCompact` (`aria-pressed`、edit / view 両モードで表示) で切り替えると `history.replaceState` で URL の `?c` を付け外し (`setQueryFlag`、`?c=` ではなく `?c` と書く)。`#bEdit` / `#bView` の遷移でも `?c` を維持。localStorage には保存しない。OFF (既定) の図はラベル幅・行幅均等化・番号バッジ回避の分だけ本体と異なる。
    - 配置 (`layout` 内 `sideLbl` / `sideHalf` / `sideText`): 通常メッセージは線の右、入らなければ左に、矢印の高さを中心として置く。条件は折り返さずに画像の幅いっぱいの範囲に収まること。収まらなければ矢印の上 (`wrapTxt` で折り返し)。自己呼び出しは折返しの外側 (右折返し = 右、左折返し = 左) を優先し、入らなければライフラインの反対側。
    - ラベルの範囲 (ON / OFF 共通): `dL = 6`, `dR = W - 6` (画像の幅いっぱい、左右余白 6px。本体は先頭・末尾参加者の箱の外端)。横置き・上置き・`clampCX` 共通。ユーザー指示「ラベルは画像の幅いっぱいまで広げてよい。ただし複数行になる場合は各行の文字数が同じぐらいになるように調整せよ」 (2026-12-11)。
    - 行幅の均等化 (ON / OFF 共通。当初 ON 時のみとしたのは AI の独断で、ユーザー指摘「誰がそういった？」により共通化 2026-12-11): `wrapTxt` で必要行数 k を求めた後、k 行に収まる最小の折り返し幅を二分探索 (`brk(l, lim)`) して各行の幅をそろえる。サンプルの長文: 355 / 357px の 2 行。
    - 番号バッジ (ON / OFF 共通): 矢印の上のラベルは番号バッジがあれば 4px 上げる (`bU`)。
    - 間隔: ラベルと線の間 8px、番号バッジのある端は 12px。両端の活性バーの外側から置く。途中生成の参加者の箱がある側には置かない。複数行 (`<br/>`) も横に入れば横置き (縦中央揃え)。
    - 行間: 横置きの行は `y = cursor + 半高 + 3`、次は `y + 半高 + 3` (半高 = `(行数-1)*LHT/2 + 7`)。1 行のラベルで 1 メッセージ 20px (通常 30px)。サンプルの高さ: Mermaid 1802 → 1520、PlantUML 952 → 852。
    - ブロック枠: 横置きラベルは `touch` に含め、alt / loop 等の枠がラベルを囲む (枠線をまたがない)。矢印の上のラベルは従来どおり含めない (項目 3)。
    - 選択・ダブルクリック編集・右クリック・ドラッグ (`data-lbl` = `move`、カーソル `ns-resize`) は従来と同じ要素構造のまま動作。
    - 検証 (Playwright、`scratchpad/compact/tc.cjs` 55 項目 PASS): OFF 時の横置きなし・画像幅内・行幅、横置き・上置きラベルが画像幅の範囲内、上置き複数行の行幅がそろう (最短 ≥ 最長の 85%)、番号バッジとラベル文字の非重複、横置きラベルが矢印の高さ・線と非重複・活性バー/番号バッジ/ブロック枠と非重複、ラベル同士の重なりなし、上置きは横に入らない場合のみ、自己呼び出し (右 / 左 / 右端)・逆向き記法・右から左・途中生成・長文・複数行、view モード・ダーク、`?c` の付け外しと `#bEdit` / `#bView` 往復での維持、単体 HTML。既存の回帰テスト (quick 9 本・drag 2 本) を OFF / ON (既定 ON にした写し) で実行し全 PASS。
    - 本体 `seqedit.html` は未変更 (折り返しは箱の外端まで・行幅不均等・番号バッジと重なることがある)。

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

## mdedit.html (2026-12-18 から mdedit.261218.html) からの呼び出し (`?e&mdedit`) <!-- 🤖 AI 追記: 2026-12-15 ユーザー指示「mdedit.html fix, seqedit/table機能を呼び出して使えるように」 --> <!-- 🤖 2026-12-18 改名を反映 -->

- mdedit.html (現 mdedit.261218.html) がモーダル内 iframe で `<editor>?e&mdedit#src=<ブロック本文 encodeURIComponent>` を開く。対象: seqedit = フェンス付きの ```` ```mermaid ```` (sequenceDiagram) / ```` ```plantuml ```` / ```` ```puml ```` ブロック全体、table = 表の行。 <!-- 🤖 2026-12-18 改名を反映 -->
- 子側 (`IN_MDEDIT` = iframe 内かつ `mdedit` クエリあり) の差分: localStorage (`seqedit.*` / `mdtable.*`) を読み書きしない、開く/再読込/保存/Demo/表示ボタン非表示、ファイルのドロップ無効、変更毎に `parent.postMessage({mdedit:1,type:'src',src})`、Ctrl+S で `{type:'commit',src}`、親の `{mdedit:1,type:'get',id}` に未確定入力を確定して `{type:'src',id,src}` で応答。file:// では origin が null のため targetOrigin は `'*'`、受信側は `e.source` で相手を確認。
- 親 (mdedit.html、現 mdedit.261218.html) 側: `blocks(lines, map)` が最上位ブロックの行範囲 `{l0,l1,ed}` を返し、表・シーケンス図要素に `data-ed` を付ける。呼び出し口 = プレビューのホバーボタン「✎ … で編集」、ダブルクリック (直接編集 OFF 時)、ツールバー「GUI編集」(カーソル位置) / 「図」(新規 Mermaid ブロック挿入)。反映は元の行範囲を置換 (ソース欄表示中は execCommand insertText で Undo 可)、範囲がずれていれば元本文で検索。 <!-- 🤖 2026-12-18 改名を反映 -->
- 確認 (2026-12-15、Playwright + Chrome、file://): 表/図/PlantUML の起動・反映、iframe 内 Ctrl+S、セル入力直後の反映、直接編集中の呼び出し、カーソル外での通知、localStorage 非汚染、単体起動の回帰 (localStorage・`#z=` 保存) で JS エラー無し。

## mdedit 再構成案からのインライン埋め込み (`?mdedit&inline`) <!-- 🤖 AI 追記: 2026-12-17 ユーザー指示「mdedit を再構成せよ。seqedit と table を組み込むように」(a,b,c すべて試せ) -->

- mdedit_a.html (2026-12-18 にユーザーが mdedit.html へ改名) がプレビュー内に `?mdedit&inline` (編集状態は `?e` 付き) で埋め込む (mdedit_b.html は 2026-12-18 削除)。詳細・プロトコル・検証は `.agents/skills/mdedit/SKILL.md` <!-- 🤖 2026-12-18 更新 -->
- seqedit.html 側の変更 (追加・既存行の書換え。各箇所に 🤖 コメント): `mdInline()` (レール・ソース欄・分割バーを隠す、表示モードはヘッダー非表示、編集モードは文書バー (記法) とドックをホバー時に図の下へ、`size` 通知に `#menu` / `#colPop` / `#pumlPop .pm-card` の高さを含める、`set` → `loadText(src,,null,null,true)`、`theme` → `data-theme` を付けて `render()`)、旧 mdedit_b srcdoc 用の `window.MDEDIT_QS` / `window.MDEDIT_HASH` は 2026-12-19 に削除済 (`location.search` / `location.hash` のみ参照。🤖 2026-12-23 訂正)、`IN_MDEDIT` 時は `dragenter`/`dragover` でファイルドラッグを `{type:'fileDrag'}` 通知 (🤖 2026-12-19)
- 注意: 図の色は描画時に `cv()` (getComputedStyle の CSS 変数) で SVG に書き込む。`data-theme` を後から変えたら `render()` が要る (変えないと OS ライト + data-theme=dark で参加者の箱が白・ラベルが崩れる。2026-12-17 単体でも再現・確認)
- 2026-12-17 追加 (mdedit 全幅表示に伴う): 高さ通知を `requestAnimationFrame` → `setTimeout` に変更、親からの `{type:'measure'}` で再計測 (画面外の iframe では rAF・ResizeObserver が呼ばれないため。file:// で開く mdedit_a で確認。詳細は `.agents/skills/mdedit/SKILL.md`)。図は原寸・中央寄せのまま (拡大縮小なし)

## アプリモードでの起動 <!-- 🤖 AI 追記: 2026-12-02 / 2026-12-05 確認 -->

- `seqedit` で `mise run app` → `node launch-app.mjs` が Chrome を `--app=file:///…/seqedit.html --window-size=1400,900` で起動。
- Chrome のパスは `CHROME` 環境変数 → 各 OS の標準パスの順に探す。引数で別の HTML も指定できる (`node launch-app.mjs ../mdedit.html`)。
- file:// で開くため PWA としてのインストールは不可 (manifest/Service Worker は http(s) が必要)。
- file:// で開いたページでは Chrome メニューの「ショートカットを作成」がグレーで使えない (2026-12-02 ユーザー確認)。ブラウザの操作でアプリ化するには http(s) で配信する必要がある。
- `mise run shortcut` (`launch-app.mjs --shortcut`) でショートカットを作成: Windows はデスクトップ ([Environment]::GetFolderPath('Desktop')) の `seqedit.lnk` (WScript.Shell)、Linux は `~/.local/share/applications/seqedit.desktop`、mac は `~/Desktop/seqedit.command`。Windows のみ動作確認済み (2026-12-02)。
- 🤖 ファイル記憶・上書き保存 (2026-12-13 Chrome 158 実機確認): `file://` でも `isSecureContext === true` で `showOpenFilePicker` / `showSaveFilePicker` / `IndexedDB` (`keepHandle` / `loadHandle`) が動作し、同一セッション内は `Ctrl+S` で元ファイルへ直接上書き可能（再起動後の初回書込は権限再確認あり。永続権限やファイル関連付けには `http://localhost` + インストール済み PWA が必要）。現行 `launch-app.mjs` は `?e` 未付与で起動するため初期状態は view モード (`loadHandle()` スキップ)。

## 動作検証 <!-- 🤖 AI 追記: 2026-12-10 -->
- Edge headless + Playwright (playwright-core 1.64.1、`file://` 直接、`TEMP`/`TMP` を Temp 外へ変更) で 196 項目 PASS・pageerror なし (ほかに選択系 GUI の一括検査 65 項目 OK)。2026-12-11 の最終版では、本体・スタイル案 A・B のそれぞれで同じ 196 項目 + 65 項目を実行し全 OK (実行は `scratchpad/skins/runreg.sh <base|a|b> <quick|drag|audit>`)。
- 検証済み: view / edit モード、`#sBlk` 切替、`#zv` 循環、上部アクター固定、Delete / Ctrl+X / Ctrl+Z、Mermaid→PlantUML 同意モーダル、Demo、ブロック上辺・内部ドラッグ、削除メニュー分割、アクター 0 件描画、単体 HTML 保存 (`dl()` 経路) と出力 HTML の再表示・再エクスポート、メッセージ移動・Ctrl+ドラッグ複製・`#dragPv`、box 作成・端ドラッグ、ダーク / ライト配色と実行中切替、上辺ドラッグ中プレビューの下辺固定、`#bView` / `#bEdit` 往復、矢印メニューのアイコンと実描画の一致 (通常 2 方向・自己呼び出し・PlantUML、全矢印種)、カーソルとドラッグ動作の一致 (全域走査・ドラッグ中・view モード)、box 左右端ドラッグ時に反対側の辺が不自然に動かないこと、向きスイッチ (通常 / 逆向き記法 / 自己呼び出し / PlantUML)、右クリックメニューのピン留め (各種メニュー・閉じる条件・設定の保存)、Mermaid メッセージ行の空白 (既存行は維持・新規行は空白なし)、Group 表記と参加者メニュー (通常 / 所属済み / 途中生成 / PlantUML)、`.md` / 図なし `.md` / `.puml` のドロップ読込。
- 未検証: `showSaveFilePicker` 経由の保存、`EyeDropper`。
- テスト作成時の注意: 線の端を狙うときは `boundingBox()` (stroke 幅ぶん左右にも広がる) でなく `x1`/`x2` を `getScreenCTM()` で画面座標へ変換して使う。
- テスト作成時の注意: 参加者ボックス `.el[data-kind=part]` は上下 2 個ずつ描画 (参加者 2 名で 4 個)。ドラッグ開始点は `elementFromPoint` で対象クラスに当たる座標を走査して決める。

## 選択系 GUI の一括検査 <!-- 🤖 AI 追記: 2026-12-11 ユーザー指示「アイテムセレクトに関して全GUIチェック」 -->
- 方法 (Playwright `scratchpad/itemsel/audit.cjs`): 選択肢を 1 つずつ選び、「選択表示 (`.on` / 色見本 / スイッチ)」「ソース」「図 (`model`)」「構文エラー数」が一致するかを照合。ピン留めオフ (開き直して確認) とオン (その場で確認) の両方。初回は 63 項目中 54 OK・9 NG (不具合 5 種)。ユーザー選択「5 件すべて修正」で同日修正し、再検査は 65 項目すべて OK。
- OK だった範囲: メッセージの活性化 (通常 / 自己呼び出し)、Note の位置 (1 参加者 / 2 参加者)、ブロックの種別 (alt / rect / PlantUML の group・group #色)、rect / Group のクイック色の選択ロジック、参加者の種別 (participant 宣言 / actor 宣言 / Group 内 / 途中生成 / 宣言なし)、自動採番 (空き領域メニュー ⇔ `#cAuto` ⇔ ソース ⇔ 番号バッジ)、記法 `#sLang` (キャンセルで表示が戻る / 同意で切替)、カラーピッカーの色見本 16 個 (選択表示の追従・数値変更で解除・適用後のクイック色との一致)、図の要素選択 (pbox / bstart / bsep / bend / msg / note / part: 図の強調と行番号欄の一致、Esc で解除、ソース行クリックとの連動)、文字ボタンの選択表示のコントラスト (ライト 6.3 / ダーク 8.0)。矢印 (全種)・方向スイッチ・ピンは既存テスト (`t5` / `t8` / `t9`) で確認済み。
- NG 1 (修正済み): 途中生成かつ先頭宣言もある参加者 (横位置の指定に同意した後の状態。例: `participant P6 as 新規` + `create participant P6 as 新規`) は「種別」を選んでも変化なしだった。`setPartType` が `p.line` (先頭宣言の行) に `create …` 用の正規表現を当てていたため。修正: 途中生成の参加者は create 行と先頭宣言の行の両方を `PART_KW_RE` で書き換える。
- NG 2 (修正済み): クイック色で選択中の色見本 (`.sw.on`) がその色ではなくアクセント色の塗りで表示されていた (ライト / ダーク、rect / Group)。`#menu button.on{background:var(--accent)}` が色見本にも掛かり、市松模様の背景画像も消えていたため。修正: セレクタを `#menu button.on:not(.sw)` にし、色見本は自色 + 枠 (`#menu .sw.on` の outline) で示す。カラーピッカー側の色見本 (`.cp-sw.on`) は元から枠表示。
- NG 3 (修正済み): 複数ブロックの Markdown で、Demo 読込後にブロック 2 を選んで編集 → Ctrl+Z すると `#sBlk` がブロック 1 へ戻っていた。取り消しで復元する文書情報 (`docSnaps`、Demo 読込の前後のみ記録) が「その文面になった時点の選択ブロック」を持ち、`#sBlk` の切替だけでは更新されなかったため。修正: `switchBlock` が、現在の文面に対応する `docSnaps` の `doc.idx` も更新する。
- NG 4 (修正済み): 区切りのあるブロックで「種別」を alt / par / critical の間で変えると、6 通りとも「⚠ その操作は構文が崩れるため中止」で変化なしだった。修正: 変更先が alt / par / critical のとき、直下 (深さ 0) の区切りの語を変更先に合わせて書き換える (Mermaid: alt=else / par=and / critical=option、PlantUML はすべて else)。区切りの無い種別 (loop など) への変更は従来どおり区切りを除去。
- NG 5 (修正済み): PlantUML の `database` / `queue` などの参加者は「種別」で participant が選択表示になり、actor を選んでも変化なしだった。修正: `parsePuml` が宣言キーワードを `p.kw` に記録し、PlantUML の「種別」行は `PART_KINDS` の 8 種 (participant / actor / boundary / control / entity / database / collections / queue) を並べて宣言キーワードを選択表示。`setPartType` は `PART_KW_RE` で 8 種すべてを書き換える。図は従来どおり actor 以外すべて箱で描画。Mermaid の「種別」行は participant / actor の 2 種のまま。
- テスト作成時の注意: 横線だけの `<g>` (通常メッセージ・区切り・ブロック下辺) は `getBoundingClientRect()` の高さが 0。クリック位置の走査は上下に数 px 広げる。

## 図ブロックの無い Markdown を開く <!-- 🤖 AI 追記: 2026-12-09 ユーザー指示「mermaid 図がなくてもファイルを開けるとする (md 形式として)」 -->
- `loadText`: 拡張子 `.md` / `.markdown` は図ブロックが無くても `doc.md = true` で全文を開く (以前は「シーケンス図ブロックが無いため開けません」で拒否)。トースト「Markdown として開きました…」、ファイル名表示 `[Markdown・図なし]`
- `update`: `doc.md && !curBlk` のときは空文字を `parse` (Markdown 本文を図として解釈しない)。図の欄は「シーケンス図ブロックなし (図の欄を右クリック →「参加者を追加」で末尾に図ブロックを追加)」
- `addParticipant`: 図なし Markdown では末尾に ```` ```mermaid ```` (記法 PlantUML 選択時は ```` ```plantuml ````) ブロックを追加し参加者 1 名を編集状態に
- `reloadFromExternal`: 外部更新で図ブロックが無くなっても中止せず Markdown のまま反映 (`md: doc.md || d.md`)
- 検証 (Edge、Playwright `scratchpad/seqmd/t.cjs`): 図なし md (CRLF) → 全文表示・エラー 0・図欄に案内 → 右クリック「参加者を追加」で ```` ```mermaid ```` ブロック追加・参加者 1・CRLF 維持 → 外部更新で図なしに戻しても `[Markdown・図なし]` → 図ありの .md・.mmd は従来どおり。pageerror なし。スクリーンショット `1_nodiagram.png` / `2_added.png`

## 仕様書ベース再実装版 `seqedit_g.html` / GUI 変更版 `seqedit_h.html` <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「Specification.md 参照し、 seqedit_g.html を作成せよ」「GUIを変更しseqedit_h.htmlを作成せよ」 -->

- `seqedit/seqedit_g.html`: `seqedit/Specification.md` (🤖 `seqedit_c.html` から起こした仕様書) を基に書き直した版。`seqedit_c.html` のコードは読まず、ブラウザ上の挙動比較 (ブラックボックス) にのみ使用。仕様書に書かれていない細部は c の実測に合わせた
- `seqedit/seqedit_h.html`: g の GUI 変更版。`<script>` は g と同一 + ステータスバー表示用の即時関数 1 個 (`init();` の直前)。差分は `<style>`・`<body>` マークアップのみ
  - 画面構成: 左=操作レール (開く / 再読込 / 保存 / Demo / 表示)、上=文書バー (ファイル名 / ブロック選択 / 記法)、中央=図 (左) + ソース (右)、図の左下=表示ドック (倍率 / コンパクト / autonumber)、下=ステータスバー (通知・要素数・キャレット位置)。幅が狭い時はソースが上
  - スクリプトが参照する ID・クラス (`header` `main` `.src` `#split` `#stage` `.edit-only` ほか) は g と同じ名前で残してある。g を直した場合は h の `<script>` 部を g のものに置き換え、ステータスバーの即時関数を戻す
- g のスクリプトが配置に依存しない箇所: 分割バーは実配置から左右 / 上下と向きを判定 (高さは `seqedit.h` に保存)、全体表示の倍率は `#stage` の padding 実測値、保存メニューはツールバーが縦並びならボタン右横
- 仕様書に無い / 仕様書と c が食い違う点 (c の実測)
  - カラーピッカーをポップ外クリックで閉じた後の抑止 (`justClosedColPop`) は「閉じた操作 1 回分」: 次の pointerdown で解除 (仕様書は「400ms」とだけ記載)。g は c に合わせた
  - 旧デモ破棄 (`sequenceDiagram` + `title 注文フロー` で始まる保存内容): 仕様書は破棄、c は試した 20 通りの入力をどれも破棄しない。g は仕様書どおり
  - 色見本のツールチップは「名前: 値」(ブルー (ソフト) … 透明 (枠のみ))。仕様書は値のみ記載
  - メニューの「削除」「削除(内容含む)」は行配列から除いて `rewrite` (最小差分。キャレットは差分位置)。Delete キーは行単位の直接削除
  - ブロック一覧 (`#sBlk`) は `update()` では更新しない。読込・切替・取消/やり直し・外部変更反映・記法変換・Demo で更新 (入力中のタイトル変更は次の契機まで旧表示)
  - Demo 読込時の doc は SAMPLE 先頭ブロック基準の pre/post を持つ
  - `parseColRGBA`: css は `rgba(r, g, b, Number(a.toFixed(2)))`、透明・空 (rect) は `transparent`。`rgb(a)(整数, …, 小数)` 以外 (% や空白区切り・hsl・色名) は canvas 1px の画素値 (半透明は 8bit 乗算済み値の丸めが乗る)。`rgb(300,…)` は丸めない (PlantUML Hex 化時に 255)
  - ピッカー出力の alpha は生値で判定 (≤0 → `transparent`、≥1 → 1、他 `Number(a.toFixed(2))`)。HSLA の色相は RGB から算出 (無彩色は 0)
  - ブロック種別行で現在の種別を押しても書換え (rect → 既定色 `rgba(45, 91, 185, 0.15)` / `#2D5BB926`)
  - メッセージ端点ドラッグ (to / from、Ctrl 複製含む) の確定も行配列 + `rewrite` (キャレットは最小差分の末尾)。仕様書は「行置換」とだけ記載
  - 確認ダイアログ `#pumlPop` の中身: `.pm-card[role=dialog][aria-modal]` > `.pm-hd#pmTitle` / `.pm-desc#pmDesc` (改行は pre-line) / `ul.pm-list#pmList` / `div.pm-prev#pmPrev[title=変換後の PlantUML プレビュー]` / `.pm-ft` > `#pmCancel` + `#pmOk.pri`。リスト・プレビューは空でも要素を置き `display:none`
  - create 参加者の横移動確認 (Mermaid) の文言: 説明「Mermaid 公式 (mermaid.js / Obsidian / GitHub) では、… 重複 ID エラーになる制限があります。」+ 空行 +「先頭に事前宣言 (participant <id>) を追加して指定位置に移動しますか？」、リスト 2 行「対象参加者: <b>表示名 (id)</b>」「※ 同意して移動すると当エディタ上では指定位置に配置されますが、Obsidian 等の公式 Mermaid では重複 ID エラーとなる可能性があります。」
- c と意図的に変えた点 (g / h 共通。c で操作が失敗・表示が崩れる箇所)
  - 色相 0 (赤系) の色: c はピッカー内部の色相が既定 217 のまま → 不透明度変更や形式切替で青系に化ける。g は色相 0 を保持
  - 名前を付けて保存 (図を .md に包む / Markdown から .mmd・.puml) の直後: c はファイル種別表示・行番号の図ブロック帯が直前状態のまま。g は再描画
  - 図ブロックの無い Markdown: c は行番号 1 行目を図ブロック帯で表示。g は帯なし (仕様書「図ブロック範囲内」どおり)
  - PlantUML の複数行 Note (`note … / end note`) を 1 要素として移動・複製・削除・文言変更 (c は先頭行のみ処理しエラー行が残る)
  - 事前宣言つき create 参加者の ID 変更で `create participant` 行も同時に書き換え (c は構文チェックで中止)
  - 先頭宣言を新規生成する際、表示名の改行を `<br/>` (Mermaid) / `\n` (PlantUML) に変換 (c は生の改行を出力し中止)
  - PlantUML 参加者の ID のみ変更時、表示名の `\n` 表記を維持 (c は `<br/>` に変化)
  - 外部変更の自動確認はドラッグ中・カラーピッカー表示中・確認ダイアログ表示中も保留
- ユーザー指示による追加 (g / h 共通、c には無い) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「カラーパレットに不透明色も用意して。メニューのピンアイコンが有効状態が分かりにくい。メニューをドラッグできないと対象が隠されたてみえない」 -->
  - 不透明色: カラーピッカーの色見本に 8 色 (`rgba(…, 1)` の淡色。名前「ブルー (不透明)」等) を 3 段目として追加
  - 右クリックメニュー (rect / Group) の色: 「色 (クイック選択)」行 (末尾の 🎨... ボタン含む) は廃止。「色テキストを編集」(インライン編集) の代わりに行「色テキスト」= 入力欄 (最小幅 190px、メニュー最大幅 390px) + 🎨 (カラーピッカー)。メニュー項目「🎨 カラーピッカーで色変更...」は廃止 (2026-12-12 ユーザー指示「冗長すぎ。アイコンだけでわかる」「8 個分けずに置いて」)。行に書かれた色をそのまま表示し、Enter / 適用で確定、Esc で閉じる。解釈できない値は「⚠ 色として解釈できません: …」で欄を残す <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「”色(クイック選択)”、”色(不透明)”、は不要。”色テキスト選択”は単にテキストボックスとして、設定されている色テキストを編集できるようにせよ」 -->
  - Group メニュー: 「Group 名・色を編集」(インライン編集) は廃止し、行「Group 名」= 入力欄 (名前だけを表示・編集、色はそのまま)。色は「色テキスト」行で設定。Mermaid で色指定が無く名前の先頭語が色名に読める場合は `box transparent <名前>` と書く (名前が色に化けないように)。PlantUML は `box "名前" <元の色>` (`"` は `\"`)。入力欄の行見出しは幅 58px で欄の左端をそろえる。メニューヘッダの「ピン留め中」表示は廃止 (ピンボタンの塗りと枠色のみ) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「"ピン止め中"不要」「Group名のみテキストフィールドに表示し編集させよ」「色設定は"色テキスト"で設定」 -->
  - 入力欄 (Group 名・色テキスト) は「適用」ボタンを廃止し、入力のたびにソースへ反映 (IME 変換中は確定後)。色として解釈できない途中の値は反映せず欄を赤枠。Enter で閉じる、Esc は開いた時の値に戻して閉じる。反映中は menuBusy で update() がメニューを閉じないようにする <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「適用押すまでもなくソース更新せよ」 -->
  - 上端に固定表示された Group 帯 (見出し部 `.sph`、高さ boxHeaderH、`pointer-events:all`) を右クリックで元の Group を選択し Group メニュー。帯より下の固定表示は従来どおり素通し。c は固定帯からメニュー不可 (意図的差異) <!-- 🤖 AI 追記: 2026-12-12 ユーザー選択「a」 -->
  - 線幅: ライフライン `.life` と参加者枠 `.box` と矢印 `.msg` をすべて 1.5 に (c の実測: ライフライン 1 / 枠 1.2 / 矢印 1.5。矢印は c に一致、ライフラインと枠は意図的差異。矢じりは markerUnits=userSpaceOnUse で線幅に依存しない)。ライフラインは実線 (破線指定を削除、c も実線)。ライフラインと参加者枠の線色は変数 `--frame` (ライト #000000 黒、ダークは黒だと見えないため文字色 g #e5e9f2 / h #e6e9ee) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「太さ変えず、ライフライン破線は実線に」「線色は黒」 -->
  - 活性区間 `.bar`、ブロック枠 `.blk`・タブ `.tab`・区切り `.sep` の線幅も 1 → 1.5、線色は矢印と同じ C.ink (--ink)。rect ブロックの塗り .rblk は枠線なしのまま <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「activeライフラインを示す矩形枠の太さ、ブロック枠線のをほかの線と合わせて」「矢印の太さ色と合わせて」 -->
  - 性能 (2026-12-12 実測、headless Edge・Hyper-V VM、c/g/h): 1000 メッセージで update() c 94〜100ms / g 72〜78ms / h 76〜80ms、キー入力→描画 中央値 c 173〜191ms / g 88ms / h 86〜91ms。待機 5 秒の CPU 7〜11ms (layout/style 0)。大規模編集 30 回後 GC でメモリ増加なし。スクロールのフレーム間隔は 3 者とも約 31ms (3 者同値、原因未確認) <!-- 🤖 AI 追記 --> <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「ライフラインの線、オブジェクトの枠線を太く(矢印に合わせて)」 -->
  - 参加者メニュー: 「表示名を変更」「ID を変更 (…)」は廃止し、入力欄「表示名」(Mermaid は `<br/>`、PlantUML は `\n` で改行を表す原文表示) と「ID」を Group と同様に配置 (入力のたびに反映)。ID 変更はメッセージ・Note・activate 等の参照も追従 (setPart)。使えない語・重複 ID は赤枠で保留 (partIdErr)。宣言の無い暗黙の参加者は最初の編集で宣言を追加。上端に固定表示された参加者箱 (`#stickyHdr .el[data-kind="part"] rect.box`) も右クリックでメニュー <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「actor 名編集できない」「Group 同様に設定ダイアログ」 -->
  - rect ブロックの塗り `.rblk` は `pointer-events:none` (c と同じく素通し)。以前は塗りがクリックを受け、色付き rect 内の alt 等の空き領域クリックで外側の rect が選ばれていた (c は内側の alt)。素通し後は空き領域クリックを innerBlockAt (最小面積の .bbody) が判定 <!-- 🤖 AI 追記: 2026-12-12 ユーザー質問「Alt ブロック、クリックで選択できる?」の調査で発見・修正 -->
  - ブロックのカーソル: 上辺 (`.btop`)・下辺 (`bend`)・else 区切り (`bsep`) は上下矢印 `ns-resize` (範囲・区切りの変更)。それ以外のブロック領域 (タブ・条件文・左右辺・選択中の内側、ドラッグでブロックごと移動) は `grab`、移動ドラッグ中は `grabbing` (dragCursor)。c は全部 ns-resize (意図的差異)。`end` 選択時の下辺の半透明帯 (`.sel[data-kind=bend] .hit`) は廃止し c と同じ無表示 <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「a、上辺下辺は領域変更なので上下矢印カーソルでOK。それ以外のブロック領域（ブロックごと移動）はハンドマークとして」 -->
  - インデント整合性 (2026-12-12 再確認): g/h の JS・CSS はタブ・奇数字下げ・行末空白・CRLF なし。図ソースは「基準 + 2×ネスト深さ (else/and/option/end は開始行と同じ深さ)」を、Group 名・色テキスト・見本色・rect 色・参加者の表示名/ID (box 内含む)・上端固定帯からの編集・暗黙参加者の宣言追加の後に検査し全一致 (t18_indent 106 項目)。全編集操作の c 比較 t3g は 4204 操作で差異 39 件 (既知の意図的差異のみ、字下げ差なし)、t3h (g 比) 差異 0 <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「ソースcodeのインデント整合性再確認」 -->
  - Note: `left of` / `right of` は対象参加者のライフラインと Note の間に細線 `.nlink` (noteLine 色、幅 1、Note の `<g>` 内)。デモ (SAMPLE) に Mermaid `Note right of W` / `Note over A` / `Note left of D`、PlantUML `note right of D` / `note over A` / `note left of W` を追加 (c の SAMPLE と内容が異なるため、c との差分比較は同一テキストを読み込ませる必要あり) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「Note が Right/Left の場合は Actor に対して細線を引いて。また、Demo code に Over/Left/Right の例追加」 -->
  - Note の文字は上下中央 (baseline = y + h/2 + 5.5 + (行 - (行数-1)/2)×16、getBBox 実測で中心ずれ 0)。連続する Note (間に他の要素なし) は間隔 4px に詰める (lastNote) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「Note の文字が高さセンタリングせよ。また Note 間の余白を最小限に」 -->
  - Note の横ドラッグ: 単一参加者の Note は各参加者の left of / over / right of の位置 (隣との間隔を 3 等分、端の参加者の外側は 60) のうち最も近い所へ切替 (noteSlots / noteSlotTarget)。ドラッグ中は行き先の枠 (`#ov rect.gb`) を表示。複数参加者の over は従来どおり平行移動 <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「左右ドラッグで Left/Over/Right を切り替えられるよう」 -->
  - 右クリックメニューの本文入力欄は複数行 (textarea、inp.multi): メッセージ「文言」・Note「文言」・ブロック/else 等「条件」・「タイトル」・参加者「表示名」・「Group 名」。表示は `<br/>` / `\n` を改行に、反映は setText / setPart (Mermaid は `<br/>`、PlantUML は `\n`)。Ctrl+Enter は改行、Enter で閉じる、Esc は開いた時の値に戻して閉じる。旧項目「文言を編集」「条件を編集」「タイトルを編集」は廃止。PlantUML の複数行 Note (end note) は 1 行 `note over A : 行1\n行2` にまとまる (既存のインライン編集と同じ) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「右クリックメニューで Note のテキストを編集する Text Field を追加。改行含む複数行に対応する」「他のオブジェクトについても同様に」 -->
  - コード欄の開閉: セパレータ `#split` を端から 60px 未満まで寄せるとコード欄が 0 (`.src.zero`)、ダブルクリックで閉じる / 開く (ドラッグ開始時の大きさを seqedit.w0 / h0 に保持して復元)。横並びは幅、縦並び (狭い画面) は高さ。0 も seqedit.w / h に保存し再読込後も維持 <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「コードエリアはセパレータドラッグ (またはダブルクリック) でゼロ幅にできるように」 -->
  - Mermaid の Note の色: 公式ドキュメント (mermaid.js.org sequenceDiagram / theming、12.4.1 表記) に Note 個別の色指定構文の記載なし。色はテーマ変数 noteBkgColor / noteTextColor / noteBorderColor か CSS クラス .note / .noteText で図全体に一律。PlantUML は別仕様 <!-- 🤖 AI 追記: 2026-12-12 ユーザー質問「Note に着色は Mermaid 的に不可能か」 -->
  - Group 端のドラッグ領域 `.bedge` は SVG の層をライフラインの直上 (メッセージ・活性区間・ブロック見出し・Note・ラベル・参加者より下) に置く。メッセージ文字と重なる位置ではメッセージ側のメニュー・操作が優先 (c は最上層、意図的差異)。PlantUML の Note は `note … : 文` (コロン前に空白) で書く: noteS、および setText でコロンの無い複数行 Note を 1 行にする時 <!-- 🤖 AI 追記: 2026-12-12 ユーザー選択「a b」 -->
  - rect (PlantUML は色付き group) の上下の余白は 10px で同じ: bstart で cursor+=10、下端は次項の cb+10 (最小高さ 24 は従来どおり)。変更前の g は上 6 / 下 16、c は未計測 <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「rect のパディングが上下で異なる。あわせろ」「上下 10px にせよ」 -->
  - ブロックの余白 (全種類): 中身の下端 → 枠の下端 / else・and 等の区切り線は 10px。見出しタブ下端 (区切り線は線 +20) → 中身の上端も 10px。描画時に直前要素の実際の下端 cb を記録 (メッセージは矢印 +4、番号付きは +7.5、自己メッセージは弧の下端、Note は下端、create は箱の下端、destroy は ✕ の下端、入れ子ブロックは枠の下端)。bstart / bsep で cb=null、popBlock で endY=cb+10 (中身なしは従来どおり)、cursor=endY+14。区切りの先頭の Note は 4 下げない <!-- 🤖 AI 追記: 2026-12-12 ユーザー選択「a」(枠付きブロックの余白見直し) -->
  - ドラッグ中のガイド #ov は図と同じ位置・viewBox の別 SVG #ovTop (z-index 5) に描き、プレビュー #dragPv (z-index 3) の上に表示。Note 左右ドラッグの行き先の枠・縦ガイドもプレビュー上の Note と 0px で一致 <!-- 🤖 AI 追記: 2026-12-12 ユーザー選択「a」 -->
  - 選択中のブロック枠 (.blk)・見出しタブ (.tab)・矢印 (.msg、自己メッセージ含む)・参加者の箱 (.box)・Note (.note) は stroke-width 3 + drop-shadow(0 0 4px accent 55%) の光彩 (.pbox・.bar・.sep は 2 のまま)。矢じりは markerUnits=userSpaceOnUse なので大きさ不変、色は ink のまま <!-- 🤖 AI 追記: 2026-12-12 ユーザー指摘「block の選択画面でわかりにくい」→ 選択 b、「矢印も選択が見づらい。ブロック同様にわかりやすくして」「アクターや Note を選択した場合のハイライト、ブロックや矢印のハイライトと同じようにして」 -->
  - view モードの隠れツール (body.view-only header): 右上の丸いピル型 (枠 var(--line)、背景 var(--panel)、影 var(--shadow)、角丸 999px)。中のボタン・選択欄は高さ 28px・枠なし・透明、hover で var(--hover)。#sBlk の前に区切り線 .vsep (#sBlk が hidden なら非表示)。押下中の #bCompact は枠色を変えない <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「view mode deno 隠れツールの個のスタイルにあわせて」 (画像添付) -->
  - 上下ドラッグ (メッセージ・else・end・destroy・Note の上下) の水平ガイドはマウスの高さに HTML の #dropLine (z-index 6) で表示 (ブロック移動と同じ。SVG の #ov はプレビュー #dragPv (z-index 3、背景不透明) の下に隠れるため。挿入先はプレビューで表示)。以前は dropTarget の挿入位置 (tg.y-2) で、開始直後からマウスとずれていた <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「矢印をドラッグするとき、移動開始時の水平ガイド (破線) がマウス位置からずれている。マウス高さに応じてガイドも上下させよ」「矢印ドラッグ時、移動先の破線ガイドが見当たらない」 -->
  - 上下ドラッグの移動先 (dropTarget) は、ほかの矢印の線の高さ (ys の ay) を越えた時に切り替わる (ay の無い要素は y)。以前はブロック移動だけ ay、他は要素の上端 y で、矢印のラベル上で切り替わっていた <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「矢印 Drag 時ガイドとほかの矢印が重なった場合に移動となる」「矢印を超えたときだよ。コンポーネントの中央、ではないよ」 -->
  - 2026-12-12 時点: seqedit_c〜h は作業フォルダから削除され、h の最新版が `seqedit/seqedit.html` に置換済 (ユーザー操作)。以後の修正は seqedit.html を直接編集 (g の script と h のスタイルを内包、mk_h による生成は不可)。選択中の参加者箱 (.box)・Note (.note) もブロック・矢印と同じ 3px + 光彩。表示モードの上部ツール (header) は編集モードの表示操作ドックと同じ丸いピル (枠・var(--shadow)・枠なし 28px ボタン・区切り線 .sep / .vsep、ホバー var(--hover))、ブロック選択欄が無い時は .vsep を :has で非表示 <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「アクターや Note を選択した場合のハイライト、ブロックや矢印のハイライトと同じようにして」「view mode 隠れツールを (ドックの) スタイルに合わせて」 -->
  - 参加者の横ドラッグのガイドは縦破線 1 本のみ (帯 .gb と移動先 Group の枠を廃止。Group への出入りはプレビューで表示) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「Actor をドラッグするとき、ガイド多すぎ。縦破線のみでよいのでは?」 -->
  - 図中テキストの簡易 Markdown (layout の lines → mdLine): 各行の行頭の空白は NBSP で保持 (タブは 2)、`- ` (ダッシュ + 空白) で始まる行は `• ` の箇条書き (字下げで階層)。`-x` `--` 等は対象外。ソースは変えず表示だけ。PlantUML 複数行 Note (〜 end note) の本文は trim せず共通の字下げだけ除く。テキスト編集はすべて Ctrl(⌘)+Enter で改行、Enter で確定 (Shift/Alt+Enter も確定、右クリックメニュー入力欄は Enter で閉じる)。Specification.md の Enter / 改行の行も同内容に更新済み <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「Text は簡単な Markdown にして。'-' でリスト」「テキスト内の行頭スペースは無視しない」「テキスト編集はすべて Ctrl-Enter で改行挿入」、選択「a」「b」 -->
  - ドラッグ中の自動スクロール (autoScroll / autoScrollStep): ポインタが図の欄 #stage の端 40px 以内か外にある間、requestAnimationFrame で縦横にスクロール (端に近いほど速く、最大 24px/フレーム、上端は固定表示の参加者帯の下端を基準)。スクロールごとにガイド・プレビューをマウス位置で更新。Esc でドラッグ取り消し (capture の keydown、endDrag(…, 'esc')。指を離すまで moved を保持し、離した時のクリックを無視) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「ドラッグ中に画面から外れる場合自動でスクロール」「ESC でドラッグキャンセル」 -->
  - 見本 8 色: 色テキスト行の直下に見出し無しの 1 行 (8 色を等間隔、半透明 4 色 → 不透明 4 色の順。ブルー / エメラルド / アンバー / レッド、半透明は `rgba(…, 0.13〜0.16)`、不透明は淡色 `rgba(…, 1)`)。クリックで即適用、現在色と一致する見本は枠表示。🤖 PlantUML では `colToPumlHex` が明示 alpha 付き色 (`colHasAlpha(col)`) に対して `a >= 0.995` でも 8 桁 `#RRGGBBFF` を出力し、`pumlHexToRgba` 経由で `fill-opacity: 1` の不透明描画を維持する (2026-12-13 修正：旧 6 桁出力では `rgb()` 扱いとなり `0.35`/`0.22` の半透明になっていた不具合を解消) <!-- 🤖 AI 追記: 2026-12-12 ユーザー指示「サンプルカラーパレットを表示せよ(半透明不透明合わせ計8色)」 -->
  - 色テキスト欄 (PlantUML): Hex は入力どおり、alpha の無い色 (色名・rgb) は不透明の `#RRGGBB`、alpha 付きは 8 桁 Hex。`colToPumlHex` を通すと alpha 無し色に既定の半透明が付く (実測: rect `#00FF00` → `#00FF0059`、box `#AABBCC` → `#AABBCC38`)ため使わない
  - ピン: 有効時はボタンをアクセント色で塗り、アイコンも塗り、メニュー枠をアクセント色。無効時はアイコンを 45° 傾けた線画
  - メニュー移動: 先頭のヘッダ (`.mhd`、つまみ表示) と見出し・余白をドラッグで移動。ピン留め中に項目を実行して再表示する時はドラッグ後の位置を維持、新しく右クリックで開くと位置は元に戻る
  - 不透明の淡色はダーク配色で図の文字 (明色) が読みにくくなる (文字色は背景に追従しない)
  - <!-- 🤖 AI 追記: 2026-12-13 実装・検証 (7febb56c / 543e91e6) --> QA 検査・セキュリティ・構文エッジケース修正:
    - **SVG 色サニタイズ**: `isCssCol` / `isCssColVal` で `url(` / `var(` / `env(` を拒否し、`cleanCol` も `isCssCol(c)` 通過値のみ許可（`style="fill:..."` への外部 URL 注入を遮断）。
    - **`Esc` 選択維持 & 行頭空白編集**: `#menu`（入力欄非フォーカス時含む）または `#colPop` を `Esc` で閉じた 1 回目は要素選択 (`sel`) を維持し、2 回目の `Esc` で選択解除。メニュー複数行 `textarea` (`s.multi`) は `.trim()` 比較を行わず、箇条書き等の行頭空白編集と `Esc` 復元をそのまま反映。
    - **URL ハッシュ追従**: `readHashSrc()` を切り出し、初期読込 (`init()`) だけでなく同一タブの `hashchange` でも `#src=` / `#z=` を再読込（`save()` の `replaceState` は非発火）。
    - **PlantUML 変換・構文対応強化**: `toMermaid()` で PlantUML の `msg`+`destroy` を `destroy`+`msg` へ並び替え（無色 `box` の色語先頭タイトルも `box transparent ...` で保護）、`headEnd()` で `PART_KINDS` 全 8 種 (`database`/`queue` 等) と `pragma`/`!include`/`!theme` を認識、コロン無し複数行 Note (`note ... end note`) を `NOTE`/`noteP`/`noteS`・`blockEnd`/`unwrapBlock`/`depthAt`（内部スキップ）・EOF 未閉鎖エラーに対応、色先頭 `box #color "Title"` の `colRaw()` 色保持、参加者メニューでのライブ ID 変更後の `curIdx()`/`cid`/`ctx.pid` 追従。
    - **`buildStandaloneHtml()` 初期化補完**: `#ovTop` 除去、`.src.zero` 解除、`#bCompact` の `aria-pressed="false"` リセット、`#hInfo`/`#hPos` の内容・エラークラス消去を追加。
  - <!-- 🤖 AI 追記: 2026-12-14 実装・検証 --> コンパクト表示 (`?c`) の途中生成 (`create`) 箱スカイライン配置: `layout` に描画済み要素 `[左,右,下端]` を記録する `sky` / `skyFloor(l,r)` と `drawMsg(..., minY)` を追加。コンパクト表示時は `fl = max(top+BH+8, skyFloor(bx0-6,bx1+6)+6, 開いているブロックの fl+4)` を下限として `drawMsg(nx, undefined, c, fl+BH/2)` で配置し、他列が空いていれば上へ詰める (PlantUML デモ 2→3 間 41px→20px・Pay 箱 y 204→183、Mermaid デモ 11→12 間 41px→20px。非コンパクト表示は座標差分 0)。`Specification.md` B.4–B.7 同期済
  - <!-- 🤖 AI 追記: 2026-12-14 実装・検証 --> コンパクト表示 (`?c`) の `autonumber` 余白無効化: `compactLbl` 時は `bU = 0`、`sideLbl` 左右余白を `8` 固定、`cb` の番号バッジ下端拡張 (`7.5`) を無効化し、`autonumber` 有効/無効で全座標 (`msg`/`box`/`bar`/`text.t`) が完全一致 (Mermaid デモ #18: y=617→613、#29: 1495→1488。非コンパクト表示は座標差分 0)。`Specification.md` B.5 同期済
  - <!-- 🤖 AI 追記: 2026-12-14 実装・検証 --> 表示モード (`body.view-only`) で活性バーが消える不具合修正: `seqedit.html` L60・L150 の `.bar` セレクタが SVG の `<rect class="bar">` にも掛かり `display:contents` で非表示になっていたため、`div.bar` に限定 (表示モード 2x スクショで矢印 14〜18 周辺の活性バー表示を確認済)
- 検証方法 (Playwright + Edge、`TEMP` 退避は従来どおり)
  - c と g を別々に開き、同じ入力に対する結果を比較: 描画座標・モデル、編集関数の戻り値とテキスト、実マウス操作 (右クリックメニュー・メニュー項目実行・クリック・ダブルクリック・ドラッグ)、操作シナリオ (ツールバー・インライン編集・色・記法変換・保存・表示モード・復元・ファイル追従)。File System Access API は偽ハンドルを `addInitScript` で差し込んで比較
  - 2 ページを 1 ブラウザで交互に操作すると入力処理が次第に遅くなりページがクラッシュする (c / g とも同じ)。実装ごとに 1 ページずつ順に実行し、一定回数ごとにページを開き直す
  - Playwright を 2 本同時に走らせると `page.goto` が `Page crashed` で失敗することがある。重い比較は 1 本ずつ実行
  - c はカラーピッカー (`#colPop`) と確認ダイアログ (`#pumlPop`) の要素を閉じた後も非表示で残す。表示判定は存在でなく可視で行う
  - 保存は 300ms 遅延。localStorage を書き換えてから再読込する検査は 500ms 以上待ってから行う
  - c は `#pumlPop` 要素を使い回す。検査側で要素を `remove()` すると以後 c はダイアログを出せない (キャンセルボタンで閉じる)
  - 図の上下端ちょうど (例: 項目上端 y=496) や移動量ちょうど 5px (ドラッグ開始閾値) の点は、ページ配置の差による浮動小数誤差 (495.99999999999994 等) で結果が分かれる。比較対象から外すか点をずらす

## Specification.md・Mermaid 公式との照合 (2026-12-19 code ck) <!-- 🤖 AI 追記: ユーザー選択「seqedit 本体と仕様書を照合」。seqedit/seqedit.html と seqedit/Specification.md (AI 生成) を読み比べ、https://mermaid.js.org/syntax/sequenceDiagram.html を取得して照合 -->

- 🤖 一致: Mermaid パーサの中核 (`parse`)、矢印 16 種、相互変換表
- 🤖 仕様と異なる実装 (seqedit.html): PlantUML 複数行 Note の end note 不足をエラーにし相対字下げを残す (仕様はエラーなし・各行 trim。719-724・811)、`NOTE` 正規表現はコロン省略可 (854)、Note の横ドラッグはスロットに吸着し pos も変える (1497-1516)、右クリックメニューの編集項目はメニュー内の入力欄で即時反映 (3250 ほか)、色見本 24 種 (仕様 16)、画面構成 (図が左・ソースが右 36%。仕様はソース左 38%)、PlantUML 出力の `pumlId` による引用符 (1467・1481)、SAMPLE に付録 A に無い Note
- 🤖 仕様に無い実装: 図中テキストの簡易 Markdown (865-867)、ドラッグの Esc 取消・端 40px の自動スクロール、メニューのドラッグ移動・ピン留め、分割バー (localStorage `seqedit.h` / `w0` / `h0` は仕様の永続化表に無し)、hashchange で再読込、ステータスバー、toMermaid の destroy の並べ替え
- 🤖 仕様書の不整合: 対象 `seqedit_c.html` が存在せず行番号の参照も合わない、PlantUML の改行変換が B.1 (`\n` のみ) と §8.1 (`<br>` と `\n`) で矛盾、`NOTE` 定数 (コロン必須) と PlantUML パーサ規則 (コロン無しの複数行 Note 可) の関係が未記載
- 🤖 Mermaid 公式との矛盾: 公式の矢印表に無い逆向き 6 種 (`<-` `<--` `<<-` `<<--` `(-` `(--`) を解析・メニュー・変換で出力 (505-510・3315・4184)。未対応: 半矢印、`()` の central connection (ID の一部として誤解析)、`participant X@{...}`、`;` 区切りと entity code、`autonumber <start> <increment>` の引数 (無視)、`link` / `links` (解析エラー)。色なし box を塗る (公式は transparent。1165)。rect に rgb()/rgba() 以外 (transparent・hsla・色名) を書く
- 🤖 一致を確認: `+` / `-` の活性化 (公式例どおり。仕様 B.14 の「確認不可」は解消)、hex 色の box を色として扱わない (587)
