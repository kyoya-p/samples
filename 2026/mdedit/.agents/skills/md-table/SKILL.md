---
name: md-table
description: Markdown (GFM) 表の単一HTMLエディタ (table/table.html) の構成・仕様リファレンス。表エディタの改修時に参照。
generated: AI
update: 2026-12-23 (2026-12-17: mdedit インライン埋め込み・data-theme・メニュー Esc 修正・埋め込み時の全幅描画、2026-12-18: Memo.md との差を追記、2026-12-19: mdedit.md 転記・MDEDIT_QS/MDEDIT_HASH 削除・fileDrag 通知、2026-12-21: 表示モード文字列フィルタ・mdInline 選択セル caret 通知・#menu pointerdown の input/select 除外) # 🤖 2026-12-18〜2026-12-23
---

<!-- 🤖 AI 生成: 2026-12-12 作成、2026-12-13 改訂。table/table.html の実装内容に基づく -->

# md-table — Markdown 表エディタ

## 対象ファイル

- 本体: `table/table.html`（`2026/mdedit/` からの相対パス）。`seqedit/seqedit.html` の画面構成（操作レール / 文書バー / 左=GUI・右=ソース / ステータスバー / 表示モード）を流用した新規実装
- 操作仕様の出典: `mdedit.md`「表の操作」（🤖 2026-12-19: 旧 `Memo.md` から転記し `Memo.md` は削除）。2026-12-12 のユーザー指示「実用的な設計」によりスプレッドシート式へ変更し、旧 Memo.md と次の点が異なっていた: Delete は行/列でも内容削除 (行/列削除は Ctrl+− / メニュー)、Ctrl+クリックは選択への追加
- 🤖 上記 2 点以外の旧 Memo.md との差 (2026-12-18 code ck でコードから確認。由来の指示は本スキルに記載なし): セル編集中の Enter (Memo: セル内改行 / table: 確定して下へ、table.html:1092)、Shift+Enter (Memo: 表を抜けて下に段落 / table: セル内改行、Alt+Enter も同じ、1090)、最終セルの Tab・→ (Memo: 表の右へ抜け、そこで Tab = 行追加・Enter = 下に段落 / table: Tab は即座に行追加して次行の先頭へ (636)、→ は最終列で止まる (627)、段落作成なし)、編集中セルの Ctrl+V (Memo: キャレットのセルを左上に複数セルへ展開 / table: 編集中は標準の貼り付けで 1 セルに文字列、展開はセル選択中のみ (1246・893-898)) → 2026-12-19 Memo.md を現行動作に合わせて更新後、`mdedit.md` へ転記し `Memo.md` を削除 (上記 2 点を含め差は解消)

## 主要仕様

1. **モード**: `?e` 無し = 表示モード（全表をインライン書式付きで描画。🤖 2026-12-21: 列見出し `th.vf` クリックで `#menu` に文字列フィルタを表示。条件 5 種: 含む/含まない/一致/で始まる/で終わる、大小文字無視、入力即時反映、複数列 AND、`VF[表][列]` で保持、`tr.hidden` で非表示、絞込中見出しに `flt` と見出し横に `・n / N 行` 表示、列/全列クリア・Enter/Esc 閉じ対応）、`?e` 有り = 編集モード（seqedit と同じ規約）
2. **表検出 `findTables`**: ヘッダー行 + 区切り行（両方 `|` を含み列数一致）。本文は空行・`|` 無し行・フェンス/見出し/引用で終了 (`isRowLine`)。フェンスコードブロック内は除外。直前の見出しを表名に使用
3. **セル値**: 表示値で保持（`<br>` ⇄ 改行、`\|` ⇄ `|`）。列数不足の行は空セルで補完。列数超過の行があると表全体をその列数へ拡張 (超過セルを捨てない)
4. **書き戻し `serialize`**: 整形 ON = `formatRows`。ソース欄と同じフォントで canvas 実測 (`mw`) し、列幅 = 最長セルの実測幅、縦線 c の理想 x を累積で決定。行ごとに縦線の実測 x が理想に最も近い空白数 (区切り行は `-` の数、既定配置は 3 以上) を選ぶ。整形 OFF = 内容が変わっていない行と区切り行は元の文字列を維持
5. **セルの状態 (スプレッドシート式)**: `mode` = ready (選択中: アクティブセルの textarea にフォーカス・全文選択、キャレット/選択色は透明) / edit (編集中) / none。textarea は `.edt` 以外 `pointer-events:none`。ready で文字入力 (beforeinput / compositionstart) → 内容を置換して edit (editKind=enter: 矢印で確定移動)。F2 / Enter / アクティブセルの 450ms 以内の 2 度目の押下 (`cellDown` で自前判定) → edit (editKind=edit: 矢印でキャレット移動、F2 で切替)
6. **キー**: ready = 矢印移動 / Shift+矢印 範囲 / Ctrl+矢印 端、Tab/Shift+Tab (最終セルで行追加)、Delete/Backspace 選択範囲の内容削除、Ctrl+A 全セル、Ctrl+D 下方向へコピー、Esc 範囲解除。edit = Enter 確定して下へ、Shift/Alt+Enter セル内改行、Ctrl+Enter 選択範囲全体へ入力、Tab 確定して右へ、Esc 取消 (編集前の値に戻す)。行/列選択中 = Delete 内容削除、Ctrl+− 削除、Ctrl++ 挿入。Ctrl+Z/Y = 独自 Undo (ソース全文スナップショット、同一セル/ソース入力は 1 秒以内で結合)
7. **選択**: クリック / ドラッグで範囲、Shift で拡張、Ctrl で追加 (Ctrl+クリックで選択済みは解除)、行/列見出しクリック (Shift 範囲・Ctrl トグル)、左上角で全セル
8. **ドラッグ・挿入**: 選択行/列の見出しドラッグで他の行/列が transform アニメで道を空け移動。矩形選択の枠 (`#selbox` の辺) ドラッグでセル移動 (Ctrl でコピー、表内にクランプ、移動先は上書き)。行/列見出しの境界の `.ins` (＋) クリックでその位置に行/列を挿入 (ホバーでガイド線、`--tw` / `--th`)。末尾への追加も最終行/最終列の境界の ＋ で行い、専用の末尾追加ボタンは置かない (2026-12-13 ユーザー指示で撤去)
9. **クリップボード**: copy/cut/paste イベントで TSV (Excel 互換の引用符) と内部クリップボード。貼り付けは「内部クリップボード一致 > Markdown 表 > TSV」。セル選択中は左上から上書き (表を自動拡張、1 値なら選択全体へ)、行/列選択中は先頭選択の前に挿入 (ヘッダー選択時は後)。編集中のセルは標準の貼り付け。メニューに「Markdown 表としてコピー」
10. **右クリックメニュー**: 切り取り/コピー/貼り付け/内容を削除/下方向へコピー、行/列 (選択範囲が含む行/列) の挿入・移動・削除、列配置、表の整形・削除。ヘッダー行の削除・上への挿入、全列削除は無効化
11. **ソース欄**: 行番号の表範囲を着色、フォーカス中のセル行を強調。キャレットのある表を編集対象に切替。CJK を `size-adjust:110%` で合成し Consolas と 1:2 幅に揃える
12. **永続化**: localStorage `mdtable.src` / `mdtable.doc` / `mdtable.w` / `mdtable.fmt`、URL ハッシュ `#z=`（deflate-raw + base64url）/ `#src=`、IndexedDB `mdtable`/`kv`/`handle`。File System Access で開く/保存/再読込/外部変更追従（1.5 秒ポーリング）

## GFM 仕様との差異 (https://github.github.com/gfm/#tables-extension- 0.29-gfm で確認)

- 列数超過の行: GFM は超過セルを無視 (Example 204)、本実装は表を拡張
- `|` を含まない非空行: GFM は表の行として続く (Example 202)、本実装は表の終端
- 区切り行の `-` 数: GFM は 1 個から可 (Example 199)。整形時の既定配置 3 個以上は表記上の選択で仕様違反ではない
- 一致点: ヘッダー行と区切り行の列数一致が必須 (Example 203)、`\|` はコードスパン内でも `|` (Example 200)、空行・ブロック開始で終端 (Example 201)

## コード構成 (script 内の番号付きセクション)

1. 定数・状態 (`mode` / `editKind` / `editOrig` / `sel={k,s,a,e}`) 2. 解析・書き戻し (`findTables` / `parseTable` / `serialize` / `formatRows` / `mw` / `setMeasureFont`) 3. 同期・Undo (`refresh` / `setSrc` / `writeT` / `pushUndo` / `restoreSnap`) 4. 描画 (`render` / `syncTableVars` / `renderView`) 5. 選択・状態遷移 (`setSel` / `ready` / `startEdit` / `cancelEdit` / `selCell` / `syncBox` / `cellAt`) 6. 表操作 (`insRows` / `insCols` / `delRows` / `delCols` / `reorder` / `clearContents` / `fillDown` / `moveCells` / `putItems`) 7. クリップボード (`tsv` / `parseTSV` / `pasteSel`) 8. マウス (`pend` ドラッグ管理 / 見出しドラッグ / `boxDown` / `cellDown`) 9. セル内キー 10. 右クリックメニュー 11. 全体キー・copy/cut/paste 12. ソース欄・行番号・ステータス 13. ダイアログ・ツールバー 14. ファイル I/O 15. 永続化・起動

## 実装上の注意

- セルの textarea は `pointer-events:none` のため、座標からのセル特定は `elementsFromPoint` (`cellAt`)
- セル内で処理したキーは `done()` (preventDefault + stopPropagation) で全体キー処理への伝播を止める。止めないと Esc 等が二重処理される
- `#menu`・Undo/Redo ボタンは pointerdown を preventDefault してセルのフォーカスを保持 (🤖 2026-12-21: フィルタメニュー内の `input` / `select` は除外)
- 行/列選択中 (フォーカスは `#view`) の Ctrl+C/X/V は copy/cut/paste イベントが来ない場合に備え 60ms のフォールバックタイマー
- `--tw` / `--th` (挿入ガイド線の長さ) は表の実寸と見出しセル寸法から `syncTableVars` で算出。表の外に要素を足すと長さがずれる
- 整形の実測前にソース欄フォントを `document.fonts.load` で読込 (800ms で打ち切り)。BIZ UDGothic を直接使うと `\` が ¥ 表示になるため Consolas + `SrcCJK` (@font-face、CJK のみ)
- ソース入力中の Undo は `followCaret` でキャレット位置の表へ切り替えてから復元

## mdedit.html (2026-12-18 から mdedit.261218.html) からの呼び出し (`?e&mdedit`) <!-- 🤖 AI 追記: 2026-12-15 ユーザー指示「mdedit.html fix, seqedit/table機能を呼び出して使えるように」 --> <!-- 🤖 2026-12-18 改名を反映 -->

- mdedit.html (現 mdedit.261218.html) がモーダル内 iframe で `<editor>?e&mdedit#src=<ブロック本文 encodeURIComponent>` を開く。対象: seqedit = フェンス付きの ```` ```mermaid ```` (sequenceDiagram) / ```` ```plantuml ```` / ```` ```puml ```` ブロック全体、table = 表の行。 <!-- 🤖 2026-12-18 改名を反映 -->
- 子側 (`IN_MDEDIT` = iframe 内かつ `mdedit` クエリあり) の差分: localStorage (`seqedit.*` / `mdtable.*`) を読み書きしない、開く/再読込/保存/Demo/表示ボタン非表示、ファイルのドロップ無効、変更毎に `parent.postMessage({mdedit:1,type:'src',src})`、Ctrl+S で `{type:'commit',src}`、親の `{mdedit:1,type:'get',id}` に未確定入力を確定して `{type:'src',id,src}` で応答。file:// では origin が null のため targetOrigin は `'*'`、受信側は `e.source` で相手を確認。
- 親 (mdedit.html、現 mdedit.261218.html) 側: `blocks(lines, map)` が最上位ブロックの行範囲 `{l0,l1,ed}` を返し、表・シーケンス図要素に `data-ed` を付ける。呼び出し口 = プレビューのホバーボタン「✎ … で編集」、ダブルクリック (直接編集 OFF 時)、ツールバー「GUI編集」(カーソル位置) / 「図」(新規 Mermaid ブロック挿入)。反映は元の行範囲を置換 (ソース欄表示中は execCommand insertText で Undo 可)、範囲がずれていれば元本文で検索。 <!-- 🤖 2026-12-18 改名を反映 -->
- 確認 (2026-12-15、Playwright + Chrome、file://): 表/図/PlantUML の起動・反映、iframe 内 Ctrl+S、セル入力直後の反映、直接編集中の呼び出し、カーソル外での通知、localStorage 非汚染、単体起動の回帰 (localStorage・`#z=` 保存) で JS エラー無し。

## mdedit 再構成案からのインライン埋め込み (`?mdedit&inline`) <!-- 🤖 AI 追記: 2026-12-17 ユーザー指示「mdedit を再構成せよ。seqedit と table を組み込むように」(a,b,c すべて試せ) -->

- mdedit_a.html (2026-12-18 にユーザーが mdedit.html へ改名) がプレビュー内に `?mdedit&inline` (編集状態は `?e` 付き) で埋め込む (mdedit_b.html は 2026-12-18 削除)。詳細・プロトコル・検証は `.agents/skills/mdedit/SKILL.md` <!-- 🤖 2026-12-18 更新 -->
- table.html 側の変更 (追加・既存行の書換え。各箇所に 🤖 コメント): `mdInline()` (レール・ソース欄・キャプション `#view .cap`・表示モードの表名 `.vt h3` を隠す、文書バーはホバー時に表の下へ、`size` 通知に `#menu` / `#dlg form` の高さを含める、`set` → `setSrc(src,mdedit)`、`theme` → `data-theme`)、旧 mdedit_b srcdoc 用の `window.MDEDIT_QS` / `window.MDEDIT_HASH` は 2026-12-19 に削除済 (`location.search` / `location.hash` のみ参照。🤖 2026-12-23 訂正)、`IN_MDEDIT` 時は `dragenter`/`dragover` でファイルドラッグを `{type:'fileDrag'}` 通知 (🤖 2026-12-19)、`mdInline()` の `!VIEW_MODE` 時は `pointerup`/`keyup`/`focusin` で選択セル (`sel.k==='cell'`) を `{type:'caret', r, c}` 通知 (🤖 2026-12-21)、CSS に `:root[data-theme="dark"]` を追加し OS ダーク時も `data-theme="light"` を優先
- 不具合修正 (2026-12-17): セルにフォーカスがあると右クリックメニューが Esc で閉じなかった (セルの keydown が Esc で伝播を止めるため)。セルの keydown 冒頭でメニューを閉じる
- 全幅描画 (2026-12-17、ユーザー指示「画面幅すべてで描画せよ。a,b,cすべてそれぞれについて」に伴う。`mdInline()` 内のみ・🤖 付き): `#view{min-width:0}`、`table.grid` / `table.md` に `width:100%`、セル `.ce` に `width:100%;max-width:none;min-width:max(5em,min-content);word-break:normal;overflow-wrap:break-word`。埋め込み幅が変わると `syncTableVars()` で挿入ガイド線の長さ (`--tw`/`--th`) を再計算。高さ通知は `requestAnimationFrame` → `setTimeout` に変更し、親からの `{type:'measure'}` でも再計測 (画面外の iframe では rAF・ResizeObserver が呼ばれないため。file:// で開く mdedit_a で確認。詳細は `.agents/skills/mdedit/SKILL.md`)。単体起動・モーダル用 (`?e&mdedit`) の表示は従来どおり (表は自然幅、セル最大 34em)
- 表の幅についての知見 (2026-12-17 Chrome で確認): `#view{min-width:max-content}` があると表は折り返さず自然幅になる (表示状態の `table.md` も)。セルの textarea (`field-sizing:content`) を `width:100%` にすると列幅の計算に最長語の幅が入らず「15:10:00」が語の途中で折り返す。`word-break:break-word` のままでは `min-width:min-content` を足しても効かない (計測で列幅 38〜45px まで縮み、「15:10:00」が 3 行)。`word-break:normal;overflow-wrap:break-word` にすると min-content = 最長語となり、`min-width:max(5em,min-content)` が列幅の下限として効く
- 注意: `localStorage` を try 無しで参照する箇所がある (`fmt` 初期化・`init` の `mdtable.w`)。file:// 由来の blob URL で開くと SecurityError で停止する (2026-12-17 確認)。埋め込みは srcdoc か通常 URL で

## 動作確認

- Playwright（npx キャッシュの `playwright` + `channel:'chrome'`）。`TEMP`/`TMP` を別ディレクトリにして実行（memory: temp-null-dacl-playwright-hang）
- 確認済み (2026-12-13): 選択・入力置換・F2 追記・セル内改行・Esc 取消、範囲コピー/貼り付け (表拡張)、外部 TSV、Delete、Ctrl+D、途中/末尾挿入、枠ドラッグ移動、実測整形 (縦線のずれ最大 0.04px)、JS エラー無し
- 未確認: File System Access による開く/保存/再読込/外部変更追従、改稿後の表示モード、`mdedit.html` 内の View 埋め込みでの文字列フィルタ動作
- 🤖 2026-12-21 確認済み (ヘッドレス Chrome、表示モード文字列フィルタ): 含む/含まない/で始まる/クリア の動作と JS エラー 0
