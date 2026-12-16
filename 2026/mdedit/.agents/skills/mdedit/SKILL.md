---
name: mdedit
description: Markdown エディタ mdedit.html と、seqedit (シーケンス図)・table (表) を組み込んだ再構成 3 案 (mdedit_a/b/c.html, build-b.mjs) の構成・連携プロトコル・検証手順のリファレンス。mdedit の改修や案の比較時に参照。
generated: AI
update: 2026-12-17 (再構成 3 案の作成・Chrome 実機検証、全幅表示・画面外 iframe の高さ通知修正)
---

<!-- 🤖 AI 生成: 2026-12-17 作成。mdedit.html / mdedit_a.html / mdedit_c.html / build-b.mjs の実装と Playwright + Chrome の操作結果に基づく -->

# mdedit — Markdown エディタと再構成 3 案

## 対象ファイル (`2026/mdedit/` からの相対パス)

- `mdedit.html`: 現行版。表・シーケンス図はモーダル内 iframe で `table/table.html` / `seqedit/seqedit.html` を開く (2026-12-15)。DOCTYPE も charset meta も無い (quirks モード)。改行 CRLF
- `Memo.md`: ユーザーの使い方メモ (操作仕様の出典)。指示なしに書き換えない
- 2026-12-17 ユーザー指示「mdedit を再構成せよ。seqedit と table を組み込むように」→ 方式の選択肢 a/b/c に「a,b,c すべて試せ」。3 案を別ファイルで作成 (mdedit.html は変更なし)
  - `mdedit_a.html` 案 a「インライン埋め込み」
  - `mdedit_b.html` 案 b「1 ファイル統合」(生成物。`node build-b.mjs` で mdedit_a + 両エディタから作る。直接編集しない)
  - `mdedit_c.html` 案 c「構成整理」(モーダル維持)
- 3 案とも先頭に `<meta charset="utf-8">` を追加。localStorage キー (`mdedit:*`) は mdedit.html と共用

## 案 a: インライン埋め込み (`mdedit_a.html`)

- 最上位の表・seqedit 対象のコードブロック (```` ```mermaid ```` の sequenceDiagram / ```` ```plantuml ```` / ```` ```puml ````、閉じフェンスが開きと同じ字下げ・記号列) は `blocks()` が空の `<div class="emb" data-ed contenteditable="false">` を出し、`renderPreview` が iframe を入れる。リスト・引用の中の表は通常の HTML 表のまま
- **差分描画 `renderPreview`**: 最上位要素ごとの `_key` (埋め込み = `emb:種別:本文`、他 = outerHTML) で先頭・末尾の一致分を残し、中間の埋め込みは同種別を順に対応付けて使い回す (本文の変更は `set` で送る)。要素は動かさない (DOM 移動で iframe が再読込されるため)。直接編集で DOM が変わった後 (`domDirty`) は埋め込み以外の `_key` を無効にして作り直す
- **表示/編集**: 直接編集 ON = 全埋め込みが編集状態 (`?e`)、OFF = 表示状態。OFF 時はホバーの「✎ … を編集」/ 表示中のダブルクリック (`wantEdit`) で個別に編集状態 (`_emb.force`)。切替は iframe 再読込
- **書き戻し**: 子の `src` → `embFromChild` がその埋め込みの行範囲 (`mdToHtml` の map の ed 付き k 番目、本文一致を確認、ずれていれば本文検索) を `setRangeText` で置換 → `schedule()`。ソース欄の Undo には載らない (子の Undo を使う)。HTML→Markdown (`blockNode`) は埋め込みを `_emb.src` のまま返す
- 子の Ctrl+S (`commit`) は親の保存 (`download()`)。配色ボタンは全埋め込みへ `theme`
- ツールバー: 「図」= カーソルのブロックの後に Mermaid ブロックを挿入して編集状態・フォーカス、「GUI編集」= カーソル位置の埋め込みを編集状態・フォーカス (ソースのみ表示中は分割表示へ)、「表」= ソースはカーソル位置に Markdown の表 (既存動作)、直接編集中はカーソルのブロックの後に挿入して編集状態
- 撤去: モーダル、mdedit 独自の表編集 (行列メニュー・行/列/セル選択・ドラッグ移動・表の右への Tab/→/Enter 処理、約 870 行)。`.tmenu` の CSS は表示形式メニューが使うので残す (2026-12-17 一度消して表示メニューが崩れた)
- `schedule` の rAF コールバックで `raf = 0` に戻す (描画待ちの判定に使用)

## 案 b: 1 ファイル統合 (`mdedit_b.html`, `build-b.mjs`)

- `build-b.mjs` が mdedit_a.html の本体 `<script>` の直前に `<script type="text/html" id="ed-seq|ed-table">` (エディタ全文) を挿入。`</script` と `<!--` は `<` の直後に U+E0FF を入れて崩し、実行時に除去 (`edDoc`)。元に U+E0FF があれば中止。先頭コメントは生成物の注記に置換 (🤖 は付けない)
- 実行時は iframe の `srcdoc` (localStorage が使える)。blob URL は不採用: file:// のページが作った blob URL の iframe では `localStorage` 参照が `SecurityError: ... Access is denied for this document.` (2026-12-17 Chrome で確認。srcdoc は可)。table.html は `localStorage` を try 無しで読むため落ちる。クエリ・ハッシュの代わりに `window.MDEDIT_QS` / `window.MDEDIT_HASH` を先頭に注入
- 動作は案 a と同一。単体コピー (周辺ファイル無し) でも動作 (2026-12-17 確認)。エディタ・mdedit_a を直したら再生成

## 案 c: 構成整理 (`mdedit_c.html`)

- モーダル呼び出し (`guiOpen` 等の 6 章) は mdedit.html のまま。mdedit 独自の表の構造編集 (行列メニュー・行/列/セル選択・マーカー・ドラッグ移動、約 630 行) を撤去し table へ一本化
- 表・図の上の右クリック → `#tmenu` に「表エディタ (table) で編集…」/「図エディタ (seqedit) で編集…」の 1 項目
- 直接編集のセル内文字入力・Tab/Shift+Tab 移動・表の右への脱出 (Tab で行追加 / Enter で段落) は残す
- ディレクトリ・ファイルの移動は未実施 (スナップショット等はユーザーのファイル)

## 全幅表示 (2026-12-17、3 案共通) <!-- 🤖 AI 追記: ユーザー指示「画面幅すべてで描画せよ。a,b,cすべてそれぞれについて」 -->

- 発端: ユーザーのスクリーンショットで本文が狭い列に収まり、表が切れていた。計測 (1444×1072) では a・b・c とも本文が `.md{max-width:64ch; margin:0 auto}` で 595px に制限され、プレビュー領域 (分割 667px・プレビューのみ 1396px) の両脇が空いていた。a/b の表の埋め込みは自然幅 946〜997px が収まらず iframe 内で横スクロール
- 変更: mdedit_a / mdedit_c の `.md` から `max-width:64ch; margin:0 auto` を削除 (b は再生成)。本文 = プレビュー領域の全幅 (`.out` の左右 padding 24px のみ)。元の mdedit.html は 64ch のまま
- a/b の表: table.html の `mdInline()` で表を埋め込み幅いっぱいに描画 (`width:100%`、列幅は内容に応じて配分、長いセルは語の切れ目で折り返す。詳細は `.agents/skills/md-table/SKILL.md`)。c (と元の mdedit) の表は元から `width:100%`
- 図 (seqedit) は原寸・中央寄せのまま (枠は全幅、図が枠より広いと `#stage` が横スクロール)。拡大縮小はしない
- c の mermaid ブロックはコード表示 (全幅)。モーダル (`.mdx`) の大きさは変更なし

## 埋め込みプロトコル (`?mdedit&inline`、両エディタ共通の `mdInline()`)

- 子 → 親: `ready` / `size {h}` (内容の高さ。`#menu` 等のポップアップ表示中はその自然高さ + 余白を含める → 親が iframe を伸ばす) / `src {src}` (変更毎の全文) / `commit {src}` (Ctrl+S) / `wantEdit` (表示状態でのダブルクリック)
- 親 → 子: `set {src}` (seqedit = `loadText(...,true)`、table = `setSrc(src,'mdedit')`) / `theme {theme}` (seqedit は図の色を描画時に CSS 変数から読むので受信時に `render()`) / `measure` (2026-12-17 追加。親が `#md` の ResizeObserver で本文幅の変化を検知して送り、子は高さを再計測して `size` を返す)
- 画面外の iframe (2026-12-17 Chrome で確認): file:// の URL で開く案 a の iframe は、画面外にあると `requestAnimationFrame` が 1.5 秒以内に呼ばれず、ResizeObserver も呼ばれない (observe 直後・幅変更後とも 0 回、画面内に入ると 1 回)。`setTimeout` は即時に動く。srcdoc の案 b は画面外でも rAF 0ms・ResizeObserver 呼び出しあり。旧実装 (rAF で通知) では直接編集の切替・スプリッタ操作の後、画面外の表・図の iframe 高さが古いまま (表 312px に対し内容 944px 等) で、スクロールして画面内に入った時に変わっていた。子の通知を `setTimeout` に変え、幅の変化は親から `measure` で知らせる
- 子の画面: レール・ソース欄・分割バー・表名/キャプション非表示、背景透過。編集状態のみ文書バー (seqedit = 記法、table = 元に戻す/やり直し/整形) とドック (seqedit) をホバー時に内容の下へ浮かせる (そのため下に余白)。通知 (`#st`) は上中央に浮かせる
- モーダル用 (`?e&mdedit`、inline なし) の動作は従来どおり

## 動作確認 (2026-12-17、Playwright 1.65 + Chrome、file://、`TEMP`/`TMP` = `C:\Users\kyoya\.pwtmp`)

- 案 a・b (同一シナリオ 25 項目): 埋め込み生成、表セル入力→ソース反映、ソース編集→図反映、前への段落追加で iframe 維持 (再読込なし)、図ラベルのダブルクリック編集→ソース反映、行追加で iframe 伸長、表メニュー表示中の伸長と Esc で復帰、直接編集 OFF で表示状態・ボタン/ダブルクリックで個別編集、「図」「表」挿入、配色伝達 (ダーク表示の図の色も確認)、直接編集の段落変更と表 GUI 編集の両立、iframe 上のホイールでプレビューがスクロール。JS エラー無し
- 案 b を単体コピーで開き、表・PlantUML 図の srcdoc 埋め込みを確認
- 案 c (10 項目): ダブルクリック/右クリック/ホバーボタン/GUI編集ボタンでモーダル、反映して閉じる・iframe 内 Ctrl+S・キャンセル、直接編集のセル Tab 移動。JS エラー無し
- 回帰: seqedit / table 単体の編集・表示モード、既存 mdedit.html のモーダル編集・反映、3 案の表示メニュー
- 全幅表示 (2026-12-17、1444×1072 で表示メニュー・直接編集ボタン・スプリッタのドラッグ・ウィンドウ幅 1920 への変更を操作): a・b・c の 7 状態で本文幅 = プレビュー領域幅 (389〜1872px)、a/b は埋め込み幅 = 本文幅、表が埋め込み幅いっぱいで横はみ出しなし、時刻列 (15:10:00) が 1 行、iframe 高さが内容と一致、c は `.tablewrap` が本文幅ではみ出しなし。計 143 項目 PASS・JS エラー無し。横に広い図 (10 参加者、1132px) は枠 667px の中で横スクロール (a・b)
- 画面外 iframe の高さ (修正後): a・b とも、直接編集 OFF 後・スプリッタで縮小後の画面外の表・図の iframe 高さが内容と一致 (修正前の a は不一致)
- 全幅化・高さ通知修正後の回帰 (2026-12-17): a・b 25 項目、c 10 項目、回帰 12 項目すべて PASS。ただし a の 25 項目テストの 1 回目はステップ 2 で図の iframe が見つからず停止 (`page.$` が null)。再実行 4 回はすべて 25/25 PASS で再発なし、原因は未特定
- 未確認: 印刷、狭幅 (820px 未満) レイアウト、大量の図・表を含む文書の性能、IME 入力
