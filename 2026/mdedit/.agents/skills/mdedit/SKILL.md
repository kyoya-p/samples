---
name: mdedit
description: Markdown エディタ mdedit.html (seqedit (シーケンス図)・table (表) をプレビュー内に組み込んだ再構成案 a。2026-12-18 にユーザーが mdedit_a.html から改名、改名前の mdedit.html は mdedit.261218.html。案 b/c は同日削除) の構成・連携プロトコル・検証手順のリファレンス。mdedit の改修時に参照。 # 🤖 2026-12-18 更新
generated: AI
update: 2026-12-23 (2026-12-20: #bPedit・mdedit:pedit・.emb-btn 廃止/?e 常時編集化/下部余白クリック最終行キャレット/共通 Undo・Redo、2026-12-21: プレビュー・埋め込み表キャレット→ソース同期、2026-12-22: ファイル参照・自動追従のブラウザ制約確認、2026-12-23: 記述破損・MDEDIT_QS 残置記載・プロトコル齟齬を修正) # 🤖 2026-12-18〜2026-12-23
---

<!-- 🤖 AI 生成: 2026-12-17 作成。mdedit.html / mdedit_a.html / mdedit_c.html / build-b.mjs の実装と Playwright + Chrome の操作結果に基づく -->

# mdedit — Markdown エディタと再構成 3 案

## 対象ファイル (`2026/mdedit/` からの相対パス)

- `mdedit.html`: 現行版 = 下記「案 a」の実装 (2026-12-18 にユーザーが `mdedit_a.html` から改名) <!-- 🤖 2026-12-18 更新 -->
- `mdedit.261218.html`: 改名前の mdedit.html。2026-12-18 にユーザーが改名、内容は改名前のコミット済み mdedit.html と同一 (git hash-object で確認)。表・シーケンス図はモーダル内 iframe で `table/table.html` / `seqedit/seqedit.html` を開く (2026-12-15)。DOCTYPE も charset meta も無い (quirks モード)。改行 CRLF <!-- 🤖 2026-12-18 更新 (元は mdedit.html の項) -->
- 読み替え: 以下の 2026-12-17 以前の記述では「mdedit.html」= 現 `mdedit.261218.html`、「mdedit_a.html」「案 a」= 現 `mdedit.html` <!-- 🤖 2026-12-18 追記 -->
- `mdedit.md`: 構成ファイル配置・編集対象ファイルの入出力/保存仕様・URL パラメータ・基本操作・表の操作リファレンス <!-- 🤖 2026-12-19: ユーザー指示で作成し、旧 `Memo.md` のツール機能説明を転記して `Memo.md` を削除 -->
- 2026-12-17 ユーザー指示「mdedit を再構成せよ。seqedit と table を組み込むように」→ 方式の選択肢 a/b/c に「a,b,c すべて試せ」。3 案を別ファイルで作成 (mdedit.html は変更なし)
  - `mdedit_a.html` 案 a「インライン埋め込み」 — 🤖 2026-12-18 ユーザーが mdedit.html に改名
  - `mdedit_b.html` 案 b「1 ファイル統合」(生成物。`node build-b.mjs` で mdedit_a + 両エディタから作る。直接編集しない) — 🤖 2026-12-18 ユーザー指示「mdedit_a を残し他を削除」で build-b.mjs とともに削除 (git 管理下)
  - `mdedit_c.html` 案 c「構成整理」(モーダル維持) — 🤖 2026-12-18 同指示で削除 (git 管理下)。mdedit.html (現行版) と mdedit.260904.html は残置
- 3 案とも先頭に `<meta charset="utf-8">` を追加。localStorage キー (`mdedit:*`) は mdedit.html と共用

## 案 a: インライン埋め込み (`mdedit_a.html`、2026-12-18 から `mdedit.html`) <!-- 🤖 2026-12-18 改名を反映 -->

- 最上位の表・seqedit 対象のコードブロック (```` ```mermaid ```` の sequenceDiagram / ```` ```plantuml ```` / ```` ```puml ````、閉じフェンスが開きと同じ字下げ・記号列) は `blocks()` が空の `<div class="emb" data-ed contenteditable="false">` を出し、`renderPreview` が iframe を入れる。リスト・引用の中の表は通常の HTML 表のまま
- **差分描画 `renderPreview`**: 最上位要素ごとの `_key` (埋め込み = `emb:種別:本文`、他 = outerHTML) で先頭・末尾の一致分を残し、中間の埋め込みは同種別を順に対応付けて使い回す (本文の変更は `set` で送る)。要素は動かさない (DOM 移動で iframe が再読込されるため)。直接編集で DOM が変わった後 (`domDirty`) は埋め込み以外の `_key` を無効にして作り直す
- **表示/編集**: 直接編集 ON = 全埋め込みが編集状態 (`?e`)、OFF = 表示状態。OFF 時はホバーの「✎ … を編集」/ 表示中のダブルクリック (`wantEdit`) で個別に編集状態 (`_emb.force`)。切替は iframe 再読込
- **書き戻し**: 子の `src` → `embFromChild` がその埋め込みの行範囲 (`mdToHtml` の map の ed 付き k 番目、本文一致を確認、ずれていれば本文検索) を `setRangeText` で置換 → `schedule()`。ソース欄の Undo には載らない (子の Undo を使う)。HTML→Markdown (`blockNode`) は埋め込みを `_emb.src` のまま返す
- 子の Ctrl+S (`commit`) は親の保存 (`save()`。開いたファイルが無ければ `download()`。下記「上書き保存」)。配色ボタンは全埋め込みへ `theme` <!-- 🤖 2026-12-18 code ck: download() → save() に訂正 (mdedit.html:1777-1779) -->
- ツールバー: 「図」= カーソルのブロックの後に Mermaid ブロックを挿入して編集状態・フォーカス、「GUI編集」= カーソル位置の埋め込みを編集状態・フォーカス (ソースのみ表示中は分割表示へ)、「表」= ソースはカーソル位置に Markdown の表 (既存動作)、直接編集中はカーソルのブロックの後に挿入して編集状態
- 撤去: モーダル、mdedit 独自の表編集 (行列メニュー・行/列/セル選択・ドラッグ移動・表の右への Tab/→/Enter 処理、約 870 行)。`.tmenu` の CSS は表示形式メニューが使うので残す (2026-12-17 一度消して表示メニューが崩れた)
- `schedule` の rAF コールバックで `raf = 0` に戻す (描画待ちの判定に使用)

## mdedit_a (現 mdedit.html) の画面構成変更 (2026-12-18) <!-- 🤖 AI 追記: 2026-12-18 のユーザー指示 4 件に基づく実装と Playwright (channel: 'chrome') の操作結果 -->

- 🤖 「ソースコードは右側、Viewは左に配置」: `#wrap` 内の並びを プレビュー → セパレータ → ソース に入れ替え (並び順 = 画面の左から右)。`grid-template-columns:1fr 7px var(--split)`。`--split` (`mdedit:split`) はソース欄の幅のままなので保存値もそのまま使える。狭い画面 (820px 以下) は上 = プレビュー、下 = ソース
- 🤖 ドラッグ: ソース欄の幅 = 右端 (狭い画面は下端) からの距離 − つかんだ位置とソース欄の端の差 (動かし始めに跳ばない)。4px 動くまではドラッグにしない (ダブルクリックの手ぶれ対策)。キーは ← / ↑ でソース欄が広がる
- 🤖 「ソースをオープンクローズするボタン追加。またセパレータをダブルクリックでも開閉」: プレビュー欄見出しの「ソース」ボタン (`#btn-src`、`aria-pressed` = ソース欄表示中)、セパレータの dblclick → `toggleSrc()`。閉じた状態 = 表示形式「プレビュー」(`data-view="read"`) で、右端 (狭い画面は下端) にセパレータを残す。開くと「分割」。閉じた状態のセパレータをドラッグしても開く。状態は既存の `mdedit:view` で保存
- 🤖 「セパレータの中央にハンドラを描画して」: `.gutter::after` (3×36px、狭い画面は 36×3px、色 `--muted`、ホバー・ドラッグ中は `--accent-ink`)
- 🤖 狭い画面の不具合と修正: プレビューが上になったことで、`.out` の下余白 45vh (padding のため縮まない) と `position:relative` によりセパレータに重なり、ドラッグできなかった (elementFromPoint が `#md`)。下余白を `.out::after` へ移した。ソース欄は低い時に textarea (下余白 40vh) がはみ出さないよう `overflow:hidden`
- 🤖 単一ペインの行指定: 非表示のペインはグリッドから外れ、残る要素が 1 行目に入る。狭い画面のソースのみ表示は `grid-template-rows:1fr`、閉じた状態は `1fr 7px`
- 🤖 検証 (2026-12-18、Playwright channel chrome・ヘッドレス Chrome 159): 配置、ドラッグで幅、キー、ボタンで閉じる、ダブルクリックで開閉 (幅は保持)、閉じた状態からドラッグで開く、再読込で保持、表示メニュー、埋め込み描画、狭い画面の配置・ドラッグ・開閉・ソースのみの計 13 項目 OK。つまみはライト / ダーク / 狭い画面で表示とホバー色を確認。JS エラーなし

## 上書き保存 (2026-12-18、mdedit.html) <!-- 🤖 AI 追記: ユーザー指示「Ctrl-S で開いたファイルに上書き保存する」の実装と Playwright (channel: 'chrome') の操作結果 -->

- 🤖 「開く」は `showOpenFilePicker` (無いブラウザは従来の file input)。ドロップは `DataTransferItem.getAsFileSystemHandle()` を drop の処理中に同期で呼ぶ (await の後では取れない。2026-12-18 ユーザー指示「Dropしたファイルも上書き保存したい」)。得たハンドルが上書き保存の対象 (`file` = {h, bom, crlf, mtime, size})。ハンドルが取れないドロップ・file input で開いた時は対象から外す (前に開いたファイルへ別の本文を書かないため)
- 🤖 `save()` を呼ぶのは `window` capture フェーズの `Ctrl+S`（全画面・全モード・IME ON `code === "KeyS"` 含む。`embedded` / `asking > 0` は抑止のみ、`VIEW_MODE` は抑止して通知）、`保存` ボタン（`#btn-dl`）、および埋め込みエディタの `commit` (子の Ctrl+S。`VIEW_MODE` は抑止して通知)。`save()` は `seqedit.html` 方式（2026-12-19 統一）: ハンドル無し時は `showSaveFilePicker`（`pickFile`、`startIn` 付き）で初回保存してハンドルを保持し 2 回目以降は上書き（非対応ブラウザのみ `download()`）。上書き失敗時は `download()` へ落とさず `保存失敗: …` を通知。ヘッダー `#filestate` に `[上書き]` / `[要許可]`（クリックで `requestPermission`）を表示
- 🤖 drop 改善 (2026-12-19、ユーザー指示「dropして開いたファイルはそのままCtrlSで保存したい」): `body.file-drag .emb iframe{pointer-events:none}` でファイルドラッグ中に埋め込み iframe 上のドロップを親へ透過し、子 3 ファイル（`table` / `seqedit` / `statediagram`）の `dragenter`/`dragover` から `{type:'fileDrag'}` を親へ通知して直接 iframe 上への進入時も透過。`dragend` で解除、`e.dataTransfer.items` から `kind === "file"` の項目を同期検索して `getAsFileSystemHandle()`、`openText()` で `LS.draft` を即時保存、`init()` で `await fileLoad()`。表示モード (`?e` 無し) でのドロップは `enterEditMode()` で再読込なしに `?e` 編集モードへ移行しハンドルを保持
- 🤖 拡張子一致フォーマット保存 (2026-12-19、ユーザー指示「Ctrl-Sで保存する場合、Openしたファイルの拡張子と同じフォーマットで保存する。デフォルトは.mdフォーマット」): `saveFile()` が `fileExt((doc.handle && doc.handle.name) || doc.name) || 'md'` でフォーマットを決定。`.html`/`.htm` は `buildStandaloneHtml(h.name)` でスタンドアロン HTML 保存（読込・外部再読込時も `extractEmbeddedHtml` で `#embedded-data` の `src` を抽出し、埋め込み `name` と直接起動時の `location.pathname` で拡張子を維持）。その他拡張子は `saveTypesForExt(ext)` でピッカー先頭形式を合わせテキスト保存。`#bOpen` / `#file` に `.html`/`.htm` を追加。メニュー「HTML形式 *.html」は未オープン時のみハンドルを紐付け（`.md` ハンドルを奪わない）
- 🤖 `save()` の手順: 直接編集の書き戻し待ち (`pRaf`) を反映 → `requestPermission({mode:"readwrite"})` → `getFile()` の lastModified / size が読込・前回保存時と違えば confirm → `createWritable()` で書く。BOM と CRLF は開いた時の形式に戻して書く。書けない時は `download()` で残す
- 🤖 タイトルバー・上部バー表示 (2026-12-19、`seqedit.html` 準拠): アプリタイトルを `MarkDraw` へ変更。`showName()` で `document.title = t + ' - MarkDraw'` とし、自動追従中（`doc.handle` 有りかつ `granted`）はファビコンのリンクバッジで判別できるためタイトルから `[自動追従]` を省く（`prompt`/`denied` 等は `[要許可:クリック]`、`!doc.handle` は `[追従不可]`、未保存 `*` は維持、`#fn` は現行どおり全状態を表示）。`#favicon`（SVG ファビコン）は通常 = M アイコン、自動追従中 = リンクバッジ付き M アイコン（`buildStandaloneHtml` では通常アイコンへリセット）
- 🤖 ピッカー即閉じ対策 (2026-12-19、`mdedit.html`): `pick()` 中は `picking` / `asking` を加算して `saveT` / `urlSeq` を止め、`syncUrl()` の `history.replaceState`・`schedule()` の 300ms タイマー予約・`mdEl` の `blur` 再描画・`Ctrl+S` の `e.repeat` / 再実行・`commit` の再実行を抑止し、終了後に保留分を `storeLocal()` / `syncUrl()` へ復帰
- 🤖 対象は IndexedDB (DB `mdedit` / store `kv` / key `file`) に保存。起動時、本文 (URL または下書き) が前回の下書きと同じなら復元し、違えば消す。hashchange で別の本文 (`p.text !== src.value`) に替わったら外す
- 🤖 file:// (2026-12-18、ヘッドレス Chrome 159): `isSecureContext` = true、`showOpenFilePicker` あり、IndexedDB 可、OPFS (`navigator.storage.getDirectory()`) は SecurityError。テストは 127.0.0.1 の一時サーバーで開き、OPFS のファイルハンドルを `showOpenFilePicker` の代わりに渡す (12 項目 OK)。file:// は偽ハンドルで書き込み内容 (BOM・CRLF) を確認
- 🤖 子の Ctrl+S で届く `commit` の処理中も、親の `navigator.userActivation.isActive` は true (2026-12-18 確認)。そのため親で `requestPermission` を呼べる
- 🤖 実ファイル (2026-12-18、file://): CDP `Input.dispatchDragEvent` の `data.files` に実パスを渡してドロップするとハンドルが取れる (read = granted、readwrite = prompt)。ヘッドレスでは書き込み許可を出せず、`requestPermission` が granted にならないため `download()` に落ちる。実ファイルへの書き込みは自動テストでは確かめられない
- 🤖 ファイルの絶対パスは取得できない: `FileSystemHandle` のプロパティは kind と name だけ (MDN https://developer.mozilla.org/en-US/docs/Web/API/FileSystemHandle)。`--app` のウィンドウでは `(display-mode: standalone)` が真、通常のタブでは偽 (2026-12-18、`--headless=new` の Chrome 159 で確認)
- 🤖 既存の動作 (変更前の版でも同じ、2026-12-18 確認): `syncUrl` の `location.replace("#md=…")` が hashchange を起こし、ハンドラが本文の 3 行以上続く改行を 2 行に詰めて「URL から読み込みました」と通知する。読み込みの約 1.5 秒後に本文が変わり、その内容が上書き保存される → 2026-12-19 解消: `#z=` 化と同時に `history.replaceState(null, "", h)` + `lastSelfHash` 判定へ変更し、自身の URL 反映で `hashchange` 通知・書き換えが起きないようにした (検証 2c で確認)

## 状態遷移図の組み込み (2026-12-18、mdedit.html) <!-- 🤖 AI 追記: ユーザー指示「statediagram.html を mdedit.html から呼び出せるようにして」の実装とヘッドレス Chrome の操作結果 -->

- 🤖 検出: `blocks()` のフェンス処理で `lang === "mermaid"` かつ `isStateDiagram(buf)` (空行・フロントマター・`%%` を飛ばした最初の行が `stateDiagram` / `stateDiagram-v2`。statediagram.html の `findBlocks` と同じ判定) → `ed = "state"`。閉じフェンスの条件 (開きと同じ字下げ・記号列) は seq と共通。state を先に判定し、seq は `!state` の時だけ
- 🤖 `EDITORS.state = { url: "statediagram/statediagram.html", name: "状態遷移図" }`。埋め込み・書き戻し・配色・Ctrl+S・`measure` は既存の共通処理のまま (種別ごとの分岐は追加なし) (2026-12-19: 案 b 用の `tpl` を削除)
- 🤖 ツールバー「状態図」(`data-act="state"`) = `insertEdBlock(STATE_NEW, "state")`。カーソルのブロックの後に `stateDiagram-v2` / `[*] --> State1` / `State1 --> [*]` のブロックを挿入して編集状態。「GUI編集」の title と該当なしの通知文に状態遷移図を追加
- 🤖 子 (statediagram.html) 側の修正 2 件 (ブロック選択欄、メニューが resize で閉じる) は mermaid-statediagram スキル参照
- 🤖 検証 (2026-12-18、この PC に Playwright が見当たらず、node 26.15.0 の WebSocket で Chrome 159.0.8154.59 の CDP (`--remote-debugging-port`) を直接操作、`--headless=new`、file://、1400×1000): 20 項目 PASS・JS エラーなし。検出 (state / seq / table、flowchart はコードのまま)、表示状態 (操作バーなし・高さ一致)、ホバーボタン / ダブルクリック / 「GUI編集」/ 直接編集 ON で編集状態、子のダブルクリック編集 → ソース反映、子の Ctrl+Z → ソースが戻る、ソース編集 → 図に反映、表示に戻す、配色、子の Ctrl+S → `save()`、「状態図」挿入、右クリックメニューが開いたまま収まる
- 🤖 未確認: 印刷、狭い画面 (820px 以下) での図の操作、mdedit.261218.html (モーダル版) からの呼び出し (未組み込み)

## URL パラメータ (?e / #z= 圧縮のみ、2026-12-19、mdedit.html) <!-- 🤖 AI 追記: ユーザー指示「urlパラメタはseqeditのものを参照。データはz（圧縮）のみに」の実装とヘッドレス Chrome 検証結果 -->

- 🤖 `?e` クエリ: 無し = 表示モード (`VIEW_MODE = !QS.has("e")`、`body.view-only`、編集 UI / `.emb-btn` 非表示、`src.readOnly = true`、`previewEdit = false`、`LS.pedit`・`localStorage`・`IndexedDB`・URL ハッシュ未書換、チェックボックス・埋め込み `wantEdit` 無効、右上 60px 以内ホバーで `#viewbar` / `#btn-editmode` 表示。ファイルドロップ時は `enterEditMode()` で編集モードへ移行しハンドルを保持)。有り = 編集モード（上部 `#btn-viewmode` で `?e` 無し + `#z=` へ遷移）
- 🤖 データハッシュは `#z=`（`deflate-raw` 圧縮 + Base64URL、`seqedit.html` と同一の `pack`/`unpack`）のみ対応。`#md=` / `#t=` / `#src=` は非対応、非圧縮フォールバックなし。`MAX_URL = 60000` 超で停止、`CompressionStream` 非対応時はステータスバーに「非対応」表示
- 🤖 編集モードで入力停止 0.3 秒後に `history.replaceState(null, "", h)` で `#z=` 反映（`lastSelfHash` で自己 `hashchange` 無視）。`#btn-url` は `?e` 無しの閲覧用 URL（`...#z=...`）をコピー
- 🤖 起動処理は非同期 `async function init()` へ統合し、`hashchange` は `hashSeq` で展開レースを防止
- 🤖 検証 (2026-12-19、ヘッドレス Chrome CDP、`file://`): 26/26 PASS・JS エラー 0 件（表示モード UI/永続化保護・右上ホバー・編集モード初期 `#z=` 反映・圧縮往復・旧形式 `#md=`/`#t=`/`#src=` 拒否・モード遷移ボタン・`#btn-url` コピー・`hashchange`・狭幅 700×900）

## コード確認 (2026-12-18 code ck、mdedit.html) <!-- 🤖 AI 追記: ユーザー指示「code ck」でコードを読み、Memo.md・HTML 標準と照合した結果 -->

- 🤖 DOCTYPE 無し: 先頭は AI コメントと `<meta charset="utf-8">` のみ。`document.compatMode` = `BackCompat` (quirks モード。HTML 標準の initial 挿入モードの規定どおり。2026-12-18 ヘッドレス Chrome 159 の --dump-dom で確認) → 2026-12-19 対応: 2 行目に `<!DOCTYPE html>` を追加 (CSS1Compat)。標準モードで変わった 2 点は CSS で戻した: コードブロックが 1 行で +8px (pre 自身の字形・行高が行の高さに効く) → `.md pre.code code{display:block}`、リスト・引用内の表の行が高くなる (32.5→39.5px。quirks では表内が line-height:normal 相当) → `.md table{line-height:normal}`。検証 (ヘッドレス Chrome 159、1400×1000・700×1400、初期本文と見出し〜表〜コードを含む文書): 141 要素の位置・寸法を元の quirks 版と比べ、差は引用内の表のインラインコード 0.5px のみ
- 🤖 初期本文 SAMPLE (mdedit.html:618-675) が現行と不一致: 「1 ファイル完結」(621。現行は table / seqedit / statediagram の 3 ファイルを iframe で開く)、「右ペインで直接編集」「左のソースへ即反映」(633・636。現行は左 = プレビュー、右 = ソース)、表セルの Enter / Shift+Enter の説明 (637。最上位の表は table.html の埋め込みで、Enter = 確定して下へ、Shift/Alt+Enter = セル内改行、表の下への段落作成なし) → 2026-12-19 621・633・636・637 を現行に合わせて書換え、657 に状態遷移図を追記、さらに `?e` / `#z=` 仕様へ更新
- 🤖 Memo.md との差 (Memo.md はユーザー文書のため変更しない): 左右配置 (Memo: 左 = ソース)、「1ファイル完結」、狭い画面の閾値 (Memo: 820px 未満 / CSS・matchMedia: `max-width:820px` = 820px 以下)。「表の操作」節は、最上位の表では table.html の操作 (差は md-table スキル)。リスト・引用内の表 (埋め込みにしない) は mdedit 側の Enter = `<br>` のみで、Tab のセル移動・右クリックメニュー・選択は無い → 2026-12-19 Memo.md を現行動作に更新後、ユーザー指示で `mdedit.md` へ転記・統合し `Memo.md` は削除
- 🤖 案 b の残骸 (動作上は無害): `edDoc` / `EDITORS.*.tpl` / srcdoc 経路 (mdedit.html:1670-1677・1707-1711)、子 3 ファイルの `window.MDEDIT_QS` / `MDEDIT_HASH`。`<script type="text/html" id="ed-…">` が無いので常に URL で開く → 2026-12-19 mdedit.html 側 (`edCache` / `edDoc` / `tpl` / srcdoc 分岐) を削除。子 3 ファイル (table / seqedit / statediagram) の `MDEDIT_QS` / `MDEDIT_HASH` も 2026-12-19 に削除済 (`location.search` / `location.hash` のみ参照) <!-- 🤖 2026-12-23 訂正 -->
- 🤖 既存不具合 (未修正。mdedit.261218.html も同じコード): 直接編集 OFF のチェックボックス切替 (mdedit.html:1462-1473) は、プレビューの n 番目のチェックボックスをソースの正規表現の n 番目の一致へ対応付ける。正規表現はフェンス内の `- [ ]` と本文なしの `- [x]` を数え、引用内の `> - [ ]` を数えない (プレビューは逆) ため、別の行が切り替わる。node で `mdToHtml` を実行して数の不一致を確認 (フェンス: プレビュー 2 / 正規表現 3、引用: 2 / 1、本文なし: 1 / 2) → 2026-12-19 修正 (mdedit.html のみ): `toggleTaskInSource(cb)` = 押されたチェックボックスを含む最上位ブロックの行範囲 (map) で `[ ]` `[x]` の候補を 1 つずつ反転して `mdToHtml` で描画し、ブロック内で押された 1 個だけが変わる候補を書き換える。見つからなければチェックを戻して通知。検証 (ヘッドレス Chrome 159): フェンス・引用・本文なし・入れ子・番号付き・項目内フェンス・引用内の入れ子の 7 種 13 個すべて正しい行 (修正前は 7 個が別の行・無反応)
- 🤖 既存不具合 (2026-12-19 確認、未修正): インラインコード内の `<br>` が改行になる。`inline()` がコードスパンより先に `<br>` を置換するため (mdedit.html の `inline()` 冒頭)。旧 SAMPLE 637 行の「（`<br>`）」の描画で確認
- 🤖 「保存」ボタン (`#btn-dl`) の title は「Markdown を保存 (Ctrl+S)」だが、ボタンは常に `download()`、Ctrl+S は `save()` (開いたファイルへ上書き) → 2026-12-19 確認: 現行 `mdedit.html:323` で「Markdown をダウンロード (Ctrl+S は開いたファイルへ上書き保存)」に修正済み

## 案 b: 1 ファイル統合 (`mdedit_b.html`, `build-b.mjs`) — 2026-12-18 削除、経緯として残す <!-- 🤖 2026-12-18 -->

- `build-b.mjs` が mdedit_a.html の本体 `<script>` の直前に `<script type="text/html" id="ed-seq|ed-table">` (エディタ全文) を挿入。`</script` と `<!--` は `<` の直後に U+E0FF を入れて崩し、実行時に除去 (`edDoc`)。元に U+E0FF があれば中止。先頭コメントは生成物の注記に置換 (🤖 は付けない)
- 実行時は iframe の `srcdoc` (localStorage が使える)。blob URL は不採用: file:// のページが作った blob URL の iframe では `localStorage` 参照が `SecurityError: ... Access is denied for this document.` (2026-12-17 Chrome で確認。srcdoc は可)。table.html は `localStorage` を try 無しで読むため落ちる。クエリ・ハッシュの代わりに `window.MDEDIT_QS` / `window.MDEDIT_HASH` を先頭に注入
- 動作は案 a と同一。単体コピー (周辺ファイル無し) でも動作 (2026-12-17 確認)。エディタ・mdedit_a を直したら再生成

## 案 c: 構成整理 (`mdedit_c.html`) — 2026-12-18 削除、経緯として残す <!-- 🤖 2026-12-18 -->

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

- 子 → 親: `ready` / `size {h}` (内容の高さ。`#menu` 等のポップアップ表示中はその自然高さ + 余白を含める → 親が iframe を伸ばす) / `src {src}` (変更毎の全文) / `commit {src}` (Ctrl+S) / `wantEdit` (表示状態でのダブルクリック) / `fileDrag` (🤖 2026-12-19: iframe 上への直接ファイルドラッグ進入通知 → 親が `body.file-drag` を付与して透過) / `caret {r, c}` (🤖 2026-12-21: `table.html` 編集モードで選択セルを親へ通知し、ソース欄の該当行・列へキャレット移動とハイライト同期)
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
- 未確認: 印刷、大量の図・表を含む文書の性能、IME 入力 (狭幅 820px 以下は 2026-12-18 に mdedit_a で確認) <!-- 🤖 2026-12-18 更新 -->

## seqedit.html ベース再構築 (2026-12-19) <!-- 🤖 AI 追記 -->

- 発端: ユーザー指示「seqedit.htmlをベースにmdedit.htmlを作成しなおせ」。旧版は `mdedit.161219.html` のまま残し、新規 `mdedit.html` を作成 (子 3 エディタは無変更)。
- 画面構成 (`seqedit/seqedit.html` 準拠): 左 `.rail` (62px: 開く / 再読込 / 保存 / Demo / 配色 / 表示)、上 `div.bar` (`#fn` + Markdown 書式ツールバー + `#bPedit` / `#bSrc` / 表示モード時 `#bEdit`)、中央 `main` (`#stage > #md` 左 + `#split` + `.src` 右 `wrap="off"` / `#ln` / `#hl`)、下 `footer` (`#st` ピル通知 + `#hInfo` + `.hint` + `#hPos`)。Google Fonts CDN 撤去、システムフォント・白地 + ティール (`#0f766e` / ダーク `#2dd4bf`)。狭幅 `<=820px` は横レール + プレビュー上 / ソース下。
- 引き継ぎ機能 (`mdedit.161219.html`): `<!doctype html>` 標準モード、`.md pre.code code{display:block}`、`.md table{line-height:normal}`、`inline()` のコードスパン内 `<br>` 保護、`toggleTaskInSource(cb)`、直接編集 (`#bPedit`)・paste 正規化、3 種インライン埋め込み (`table` / `seq` / `state`, `?mdedit&inline`, `measure` 再計測, `body.file-drag .emb iframe{pointer-events:none}`)、`#z=` のみ (`deflate-raw` + Base64URL, `MAX_URL=60000`)。
- `seqedit.html` 由来機能: `#bSave` → `#menu` (上書き保存 / `*.md` / `*.html` / URL コピー / MD コピー / 印刷)、`buildStandaloneHtml` (`<script id="embedded-data">` 埋め込み・`</>` エスケープ)、`openFile` / `reloadFile` / `reloadFromExternal` (キャレット・スクロール維持) / `checkFileUpdate` (1.5秒間隔) / `saveFile` (BOM・CRLF 維持・失敗時ダウンロード非フォールバック)、IndexedDB (`mdedit` / `kv` / `handle`)、`#fn` の `[自動追従]` / `[要許可:クリック]` / `[追従不可]`、`#split` 60px 折畳み・dblclick・矢印キーと `#bSrc` 同期、全画面 `Ctrl+S` capture (`code==='KeyS'`)、起動優先順 `#z=` > `EMBEDDED_DATA` > `localStorage` (`mdedit:draft`) > `SAMPLE`。
- 検証 (2026-12-19、ヘッドレス Chrome CDP `test_mdedit.mjs`、`file://`): **10/10 PASS・JS エラー 0** — 編集モード (`CSS1Compat`・レール 62px・左右配置)、3 埋め込み iframe (`table` 164px / `seq` 246px / `state` 448px すべて `ready:true`)、ソース編集→プレビュー・`#ln`・`#z=` 更新、`#bPedit` OFF + `toggleTaskInSource`、`#split` dblclick 折畳み & `#bSrc` 同期、`#bSave` メニュー + `buildStandaloneHtml` (`#embedded-data`)、`#bTheme` 切替、`#z=` 往復復元、表示モード (編集 UI 非表示・右上近接 `#bEdit`・`localStorage` 非変更)、狭幅 `700×900` (横レール・プレビュー上 / ソース下)。
- 🤖 **2026-12-20 `#bPedit` 廃止・`?e` モード常時編集化**: `#bPedit` ボタン・`LS.pedit` (`mdedit:pedit`)・`.emb-btn`・`embForce` を削除し、`?e` モードは常に `#md.contentEditable="true"`・`#stage.editing`・全埋め込み `edit` (`?e&mdedit&inline`) とした（閲覧確認は `?e` 無しの View モード）。`syncFromPreview()` で `domDirty=true` を立て、`#md` の `blur` に `if(!domDirty&&!pRaf)return;` ガードを追加して未編集クリック→blur での不要な HTML→MD 再変換を抑止。`#md` の `input` ではチェックボックスを無視して `change` 時の `!domDirty&&!pRaf` 判定を維持し、未編集時は `toggleTaskInSource(cb)` で単一行のみ反転。`buildStandaloneHtml` は `#md` の `contenteditable` を除去。`mdedit.md`・`SAMPLE` 同期済。検証 (ヘッドレス Chrome CDP、`file://`): 9/9 PASS・JS エラー 0・残留 chrome プロセス 0。
- 🤖 **2026-12-20 プレビュー下部余白クリック時の最終行キャレット配置**: `stage` の `mousedown` で `#stage` / `#md` の最終要素より下の余白クリック時に `focusPreviewEnd()` を呼び、末尾編集可能ブロックの終端（空文書・`.emb`/`.tablewrap`/`hr`/`table` 末尾時は新規 `<p><br></p>`）にキャレットを配置。スクロールバーと View モードは除外。検証 (ヘッドレス Chrome CDP、`file://`): 6/6 PASS・JS エラー 0・残留 chrome プロセス 0。
- 🤖 **2026-12-20 アプリ共通 Undo/Redo 履歴実装**: `histStack` (`HIST_MAX=200`・`HIST_COALESCE_MS=600`) と全画面 capture `Ctrl+Z` / `Ctrl+Y` / `Ctrl+Shift+Z` フックを追加（IME 変換中・`.ask` ダイアログ `<input>`・View モード除外）。ソース手入力・書式 (`apply`/`eachLine`)・チェックボックス単一行反転・プレビュー直接編集 (`blur` 前後とも。`histApply` で `domDirty=true` として `_key` 一致による再描画スキップを防止)・埋め込み編集 (`embFromChild`/`insertEdBlock`)・外部変更反映 (`reloadFromExternal`) を統一管理。`loadText` / `init` で `histReset()`。フッター `.hint`・`mdedit.md`・`SAMPLE` 同期済。検証 (ヘッドレス Chrome CDP、`file://`): 9/9 PASS・JS エラー 0・残留 chrome プロセス 0。
- 🤖 **2026-12-21 プレビュー・埋め込み表のキャレット → ソース同期**: `#md` (フォーカス中) の `selectionchange` を rAF で間引き、`previewCaretToSource()` が最上位ブロック (`mdToHtml` の map で行範囲) から行を求め (`UL`/`OL` は `li` 順、`PRE` は改行数で行補正、列は直前テキスト末尾の一致位置。アンカー等の余分な文字を先頭から削って許容)、フォーカスを奪わず `ta.setSelectionRange` + `caretInfo()` で `#hl` ハイライトを更新。直接編集の反映待ちで map と子要素数が不一致の間はスキップ、`syncFromPreview` 後にも再同期。埋め込み表 (`table.html`) は選択セルを `{type:'caret',r,c}` で親へ通知 (`pointerup`/`keyup`/`focusin`) し、親が `b.l0 + (r===0 ? 0 : r+1)` 行の `c` 番目 `|` 直後 (空白除く) へキャレット移動・ハイライト。検証 (ヘッドレス Chrome): 見出し (`## 1. ファイル構成` の「ファ」直前 = 列 6)・箇条書き・コードブロック・埋め込み表 (14/15 行目) で一致、JS エラー 0。シーケンス図・状態遷移図の埋め込み内キャレットは未対応。

## 🤖 ローカルファイル参照・自動追従とブラウザ制約 (2026-12-22、Web 一次情報で確認)

- 🤖 mdedit の実装範囲 (ソース確認): 開く `showOpenFilePicker` (非対応は file input)・D&D `getAsFileSystemHandle`、上書き `createWritable`、自動追従 `checkFileUpdate` (1.5 秒・focus・visibilitychange、`lastModified`+`size` 比較、未保存変更ありなら保留通知)。**未実装**: フォルダを開く (`showDirectoryPicker` 不使用)、相対パスの画像・リンク解決 (`![alt](src)` をそのまま出力)
- 🤖 ブラウザ制約 (出典: developer.chrome.com File System Access / Persistent permissions、MDN requestPermission、caniuse):
  - Chromium 系のみ (Chrome/Edge 86+)。Firefox・Safari 非対応
  - ピッカーはセキュアコンテキスト + ユーザー操作必須。ユーザーが選んだファイル/フォルダのみ
  - 許可は永続しない。最後のタブを閉じるまで有効、バックグラウンド放置で自動失効 (時間は記述なし)。再訪時は `queryPermission` → `requestPermission`
  - `requestPermission` は transient activation 無しだと TypeError (MDN)、クロスオリジン iframe 不可。Chrome ブログ本文には要件の記述なし
  - Chrome 122+: 再要求時に三択プロンプト ("Allow on every visit" で無期限)、3 回拒否で通常プロンプトへ、インストール済みアプリは自動永続化
  - `getFile()` の File はディスク更新で無効化 → 毎回呼び直し
  - `FileSystemObserver`: Chrome 129–134 でオリジントライアル、仕様化されておらず安定版は未確認 → ポーリングが実用解
- 🤖 mdedit 側の挙動: `checkFileUpdate` は `queryPermission !== 'granted'` で何もしない → 失効中は追従停止、`#fn` クリックで再許可
- 🤖 **未確認**: システムディレクトリのブロックリスト、`file://` 起源での扱い、外部削除時の `getFile()`、放置失効の具体時間、実ディスクでの追従・失効・再許可の実測
