---
name: chrome-doodle
description: >-
  Chrome 拡張 ChromeDoodle: Webページ上への直接描画・テキスト直接編集・スポイト・文字スタンプ/Label・暗転クロップ・
  ページ全範囲スクロール撮影・Desktop/Window採取を行う MV3 拡張機能の構成、実装規約、落とし穴、検証手順。
  ChromeDoodle の修正・機能追加・デバッグ時に使用する。
---
<!-- 🤖[AI 生成・編集を含む (Claude)] -->

# ChromeDoodle 運用・開発スキル

Webページ上に Shadow DOM で隔離された Canvas / ツールバーを重ねて注釈・編集・撮影を行う Manifest V3 Chrome 拡張機能の開発ガイド。

## ファイル構成
- [manifest.json](~/projs/samples/2026/ChromeExt/ChromeDoodle/manifest.json): MV3 定義（`activeTab`, `scripting`, `storage`, `clipboardWrite`, `clipboardRead`、ショートカット `Alt+Shift+D`）
- [background.js](~/projs/samples/2026/ChromeExt/ChromeDoodle/background.js):
  - アイコンクリック時のトグル／未注入タブへの動的 `executeScript`
  - `CHROME_DOODLE_CAPTURE_TAB`（`chrome.tabs.captureVisibleTab`）
  - `CHROME_DOODLE_GET_ZOOM` / `chrome.tabs.onZoomChange` → `CHROME_DOODLE_ZOOM_CHANGED`（タブのズーム倍率同期）
  - `CHROME_DOODLE_OPEN_DESKTOP_CAPTURE` / `CHROME_DOODLE_DESKTOP_RESULT`（フォールバック用ポップアップウィンドウ連携）
  - `CHROME_DOODLE_CLIPBOARD_WRITE_IMAGE` / `CHROME_DOODLE_CLIPBOARD_GET_DATA` / `CHROME_DOODLE_CLIPBOARD_RESULT`（画像のクリップボード書き込み用ポップアップ `clipboard_helper.html` 連携。ウィンドウを閉じると `cancelled`）
  - `CHROME_DOODLE_STATE_CHANGED`（バッジ `ON` 表示の同期）
- [page_lock.js](~/projs/samples/2026/ChromeExt/ChromeDoodle/page_lock.js): 🤖 `document_start` で `window` キャプチャ段階へ先行リスナーを登録し、表示中のイベントを `content.js` のロック処理へ渡す（§1.5）
- [content.js](~/projs/samples/2026/ChromeExt/ChromeDoodle/content.js): Shadow DOM UI・Canvas 描画エンジン・図形ハンドル・スポイト・編集モード・文字スタンプ/Label・クロップ・スクロール撮影・Undo/Redo・ズーム非連動 UI 制御
- [desktop_capture.html](~/projs/samples/2026/ChromeExt/ChromeDoodle/desktop_capture.html) / [desktop_capture.js](~/projs/samples/2026/ChromeExt/ChromeDoodle/desktop_capture.js): HTTP ページや `Permissions-Policy` で `getDisplayMedia` が拒否された場合に拡張機能オリジン上で画面採取を行うポップアップ
- [clipboard_helper.html](~/projs/samples/2026/ChromeExt/ChromeDoodle/clipboard_helper.html) / [clipboard_helper.js](~/projs/samples/2026/ChromeExt/ChromeDoodle/clipboard_helper.js): 拡張機能オリジンのポップアップで画像（PNG）を `navigator.clipboard.write` する。自動書き込みが拒否された場合はワンクリックコピーのボタンを出す
- [demo.html](~/projs/samples/2026/ChromeExt/ChromeDoodle/demo.html): 拡張未導入環境向けの単体テストページ
- [README.md](~/projs/samples/2026/ChromeExt/ChromeDoodle/README.md): 機能・ショートカット・利用手順

## 設計上の重要ポイント・規約

### 1. Shadow DOM 隔離と 4行固定ダイアログ型ツールバー・UI統一規約
- `#chrome-doodle-host` に `attachShadow({ mode: 'open' })` で UI・スタイルを完全隔離する。
- **Top Layer 最前面化**: ページ側が `<dialog>.showModal()` や `[popover]` を開いていても常に最前面に表示・操作できるよう、Shadow DOM 内の全 UI を `<dialog class="cd-top-layer">` でラップする。通常モードは `.showModal()`、HTML 編集モード（`edit`）はページ側を `inert` にしないため `popover="manual"`＋`.showPopover()`（ページ側 `dialog:modal` 開帳中はその内部へ一時マウント）で Top Layer に載せ、`toggle` / `fullscreenchange` / `MutationObserver` で後発モーダル・Popover を検知して自動再昇格する。`::backdrop` は非表示、`visibility: inherit !important` で撮影時のUI非表示を維持する。
- ツールバー（`.cd-toolbar`）は 4行（1: ツール9種（スポイトは2行目のみ、編集は `</>` アイコン、選択ショートカットは `M`）、2: スポイト+9色+カスタム色、3: 太さ4種+塗り3種+フォントサイズ+スタンプ/Label プルダウン（§3.5）、4: 全消去/貼付/Undo/Redo/コピー/全範囲/Desk-Win/保存/閉じる）の固定カード形状（`flex-direction: column`、`flex-wrap: nowrap`）で表示し、ウィンドウ幅による崩れを防ぎつつレイアウトを勝手に作り変えない。
- 上部のドラッグハンドル要素は廃止し、ダイアログ全体のどこからでもドラッグ移動できる（`select` / `input[type="color"]` を除く。移動距離 4px 以上でドラッグ確定＋直後の `click` をキャプチャフェーズで抑止）。
- ダイアログ左側に上から下まで続く縦長の `.cd-toolbar-min`（グリップ SVG ハンドル。旧 `_` ボタンは廃止）を置く。`.cd-toolbar` は横並び（ハンドル + `.cd-toolbar-body` に 4 行を縦積み）。ハンドルをクリックすると最小化＝`.cd-toolbar-body` を隠してハンドルだけ残し、画面左端（`left:0`、`.minimized` は右側のみ角丸）へ移動。最小化中のハンドルは上下方向のみドラッグ移動可（`left:0` 固定、`clampToolbarToViewport` も同様）。再クリックで展開（左右は最小化前の位置、上下は最小化中に動かした高さを維持し、`clampToolbarToViewport` で画面内に収める）。ドラッグ移動は全面ドラッグと共通。
- **スタイル・配色を勝手に変えない**:
  - 下段アクションアイコンは全て同じ基本色（`#d4d4d8`）で統一し、`highlight` / `accent` などの個別色を付けない（選択状態 `.active` の `#6366f1`、`clear-btn` の赤 `#ef4444`（ホバー `#f87171`）、および `close-btn` のホバー赤のみ例外）。
  - `.cd-crop-actions` 等のフローティングUIも同じコンテナスタイル（`rgba(24, 24, 27, 0.92)`・`border-radius: 14px`・`backdrop-filter: blur(16px)`）・`.cd-action-icon-btn`・同一 SVG アイコンを共有し、独自デザインへ分岐させない。
  - **起動時トーストを出さない**: `setActive(true)` 時に「ChromeDoodleを起動しました」等の余計なトースト（`showToast`）を表示しない（ツールバーの表示自体で起動が自明であり、画面キャプチャや閲覧の邪魔になるため）。

### 1.5 表示中の元ページのロック
<!-- 🤖[AI 更新 (Claude) 2026-12-10: ユーザー指示「Doodle表示中すべてのイベントは背景のアプリに渡らないように」] -->
- ChromeDoodle 表示中は元の Web ページをロックし、イベントをページ側のリスナー（要素・`document`・`window`、キャプチャ段階を含む）へ渡さない。
- HTML 編集モード（`edit`）も同じくページのリスナーへは渡さない。`designMode` による編集・選択・スクロールなどの既定動作だけ残す（`<a>` 遷移は `ownOn('click')` で `preventDefault`）。
- 対象イベント（`LOCK_TYPES`、[page_lock.js](~/projs/samples/2026/ChromeExt/ChromeDoodle/page_lock.js) の `TYPES` と同一に保つ）: キー、マウス（`mouseover` / `mouseenter` 等のホバー系含む）、ポインタ、ホイール、タッチ、ドラッグ&ドロップ、`beforeinput` / `input` / `change`、IME 変換、選択、`focusin` / `focusout` / `focus` / `blur`、クリップボード。
- 対象外: `scroll` / `resize`、および `window` 自身宛ての `focus` / `blur`（全範囲撮影時の遅延読込や自身の処理に必要）。
- 実装（`setupPageLock` の `lockAtWindow`、`window` キャプチャ段階）:
  - ページ宛て: `runOwn`（`ownOn` 登録分を直接呼ぶ）→ `stopImmediatePropagation`。`edit` 以外ではホイール・タッチ移動・ドラッグ&ドロップ・修飾キーなしのキーを `preventDefault`（Ctrl/Alt 付きとファンクションキーはブラウザに残す）。
  - ChromeDoodle の UI 宛て（`composedPath()` に `hostEl` を含む）: 元イベントを `window` で止め、`composed: false` の複製（`cloneForShadow`）を Shadow DOM 内の元ターゲットへ `dispatchEvent`。複製は Shadow DOM の外へ伝播しない。既定動作（フォーカス・文字入力・`select`）は元イベント側で行われ、複製側の `preventDefault` は元イベントへ反映する。UI 側ハンドラが受け取るイベントは `isTrusted === false`。
  - 以前は UI 宛てを `hostEl` のバブリング段階で止めるだけで、ページの `window` / `document` キャプチャリスナーには届いていた（2026-12-10 Playwright で確認・修正）。`hostEl` のバブリング段階リスナーは複製に失敗したイベント用のフォールバックとして残す。
- `page_lock.js` は `manifest.json` で `document_start` に注入し、ページのスクリプトより先に `window` キャプチャリスナーを登録する。`window.__CHROME_DOODLE_EARLY_LOCK__.handler` に `lockAtWindow` を設定して使い、破棄時は `null` に戻す。無い場合（`demo.html` 等）は `content.js` が自分で登録する。
- ChromeDoodle 自身の `window` / `document` リスナーでロック対象イベントを扱うものは必ず `ownOn(type, fn)` で登録する。`addEventListener` を直接使うと、表示中は呼ばれない。
- 制限: `page_lock.js` が先に動いていないタブ（拡張機能の導入・更新前から開いていたタブへの動的注入）では、ページが先に `window` のキャプチャ段階へ登録したリスナーは先に動く。iframe 内は対象外（通常モードは modal `dialog` によりページ全体が `inert`）。
- 検証（2026-12-10、Edge headless + Playwright、`file://` の検証ページに `page_lock.js` → ページのリスナー → `content.js` の順で読込）: 表示中・編集モードともページ側リスナー受信 0、描画・ツールバーのクリック/ドラッグ/最小化・キーショートカット・Undo・テキスト入力・`select`・閉じる、編集モードの文字入力とリンク遷移抑止が動作。拡張機能として Chrome に読み込んだ状態は未検証。

### 2. ページズームと連動しないフローティング UI
- ページズーム倍率（Ctrl + `-`/`+`）は `background.js` の `chrome.tabs.getZoom` と `chrome.tabs.onZoomChange` で取得する（`window.devicePixelRatio` 単独では OS DPI 倍率と区別しづらいためタブズーム API を基準にする）。
- `content.js` の `applyPageZoom` で `#chrome-doodle-host` に CSS 変数 `--cd-inv-zoom: 1 / zoom` を設定し、`.cd-toolbar`, `.cd-crop-info`, `.cd-crop-actions`, `.cd-modal-card`, `.cd-toast` に `transform: scale(var(--cd-inv-zoom, 1))` を適用する。
- **ドラッグ・座標系**: 初期配置は上中央（`left: 50%; transform: translateX(-50%) scale(var(--cd-inv-zoom, 1)); transform-origin: top center`）。4px 以上のドラッグ開始時に `.positioned` クラスを付与して `left`/`top` 基準・`transform-origin: top left` へ切り替え、`getBoundingClientRect()`（スケール後寸法）と `clampToolbarToViewport()` でビューポート内に収める。

### 3. 図形ハンドル・クロップ・編集モード・スポイト
- **直線・矢印（`line` / `arrow`）**: 選択時に破線枠は描かず、始点（`start`）・終点（`end`）の 2 点のみ円形ハンドルを表示して独立ドラッグする。
- **矩形・楕円・画像（`rect` / `ellipse` / `image`）**: 四隅（比率維持、`rect` は `Shift` で自由比率）と 4 辺中点（単軸伸縮）の計 8 点ハンドル（`getObjectResizeHandles`）。
- **クロップ（`crop`）**:
  - 領域外を `rgba(0, 0, 0, 0.62)` で暗転マスク（枠線なし）。
  - アクションバー（`.cd-crop-actions`）はツールバーと同じコンテナ配色・角丸・`.cd-action-icon-btn` スタイル・同じ SVG アイコン（コピー・保存・解除）で揃える（勝手に別デザイン・個別色・独自ボタンスタイルを作らない）。
  - `getCropHandleAt` が四隅・4 辺・内側を判定し、`getCropCursor` でホバー／ドラッグ中に `nwse-resize`, `nesw-resize`, `ns-resize`, `ew-resize`, `move`, `crosshair` へ動的切替する。ヒット閾値 `pad` / `edgePad` も `--cd-inv-zoom` 相当で補正済み。
- **貼付画像のフレーミング**: 画像選択中に `Ctrl`（Mac は Cmd）を押している間が**フレーミングモード**（`framingMode`、keydown/keyup/blur で切替）。このモード中はカーソルをクロップ同様の `crosshair` に切替（ハンドル上も含む）。また、このモードのときだけ `drawSelectionBox` がフレーム外の元画像を alpha 0.3 で表示（画面専用・エクスポート非含有）。モード中の操作は 2 通り: (a) 画像（隠れ部分含む `getImageFullRect`）上をドラッグ → 破線矩形（`framingRect`）が離した時点で新しいフレームになる（`applyFramingRect`、元画像範囲内にクランプ、8px 未満は無視）。(b) 8 ハンドルを `Ctrl+ドラッグ` → 拡縮せず辺ごとに表示範囲を増減（`isFraming`）。画像は `sx/sy/sw/sh`（元画像ピクセル）を常に保持し、`drawImageObject` が 9 引数 `drawImage` で描画。元画像の範囲内で戻すことも可。履歴は `MODIFY`。通常ドラッグは従来どおりリサイズ。
- **HTML編集モード（`edit`）**: `document.designMode = 'on'` + `.cd-canvas-wrap` / `canvas` の `pointerEvents = 'none'`。さらに `window` キャプチャフェーズの `click` で `<a>` 遷移を抑止する。マウスホバー中のブロック要素を Shadow DOM 内の `.cd-html-hover-box`（`pointer-events: none`、ホスト DOM/スタイル非改変）でボーダーハイライト表示し、`findHtmlBlockElement` + `mousemove` / `scroll` / `input` / `mouseleave` / `blur` で追従する。終了時は必ず `designMode = 'off'` とハイライト消去に戻す。
- **画像の反転**: 通常リサイズで反対側の辺（原点）を超えてドラッグすると `flipX` / `flipY` が切り替わり画像が左右/上下反転（`w`/`h` は常に正）。描画は `drawImageObject` / ゴースト表示とも自身の中心でミラー（`translate(2x+w)`+`scale(-1,1)`）。フレーミング時は反転に応じて辺の対応（w↔e, n↔s）を入れ替える。貼付時に `flipX/flipY:false` を明示（Undo の `Object.assign` 復元で状態が残らないように）。
- **貼付画像の Ctrl+C**: 選択中の `image` は `copyImageObjectAsFramed` で現在のフレーム（`sx/sy/sw/sh`・反転・表示サイズ×`devicePixelRatio`）のまま PNG としてクリップボードへコピー（`tryCopyBlobOrShowModal`）。内部コピー（`copiedDoodleObject`）も保持。他タイプは従来どおり内部 JSON コピー。
- **画像の情報ラベル**: 選択中の `image` の上（画面上端付近は下）に、フレーミング後の元画像 pixel サイズ（`sw×sh`）と元画像比の縦横倍率（`表示サイズ×devicePixelRatio ÷ sw/sh`、貼付直後は 100%）を `drawSelectionBox` 内で描画（スポイトの Hex バッジと同配色）。
- **矢印キー移動**: 選択ツールで選択中に `←↑→↓` で 1px、`Shift` 併用で 10px 移動（`moveObject` 流用、キー毎に `MODIFY` 履歴）。
- **オブジェクト削除**: 選択ツールで選択中に `Delete` / `Backspace`（`REMOVE` 履歴、Undo 可）。`Ctrl+X` は `Ctrl+C` と同じ内部クリップボード（`copiedDoodleObject` + JSON テキスト）へ保存してから削除（カット、`Ctrl+V` で貼付）。
- **スポイト（`eyedropper`）**: 起動時に `hostEl` を隠して `captureVisibleTab` の背景＋既存描画をオフスクリーン合成し、カーソルに十字クロスヘア＋拡大ルーペ＋Hex バッジを描画する（`Shift+クリック` で OS ネイティブ `EyeDropper` API）（🤖 2026-12-09 確認: `ctx.getImageData` フォールバックは廃止され、`hitTest(x, y)` の `hit.color` へ直接フォールバック）。

### 3.5 文字スタンプと Label
<!-- 🤖[AI 更新 (Claude) 2026-12-11: ユーザー指示「アイテム選択中、スタンプの代わりに "Label" とする」「Label では選択対象にラベル(任意の文字列)を付与できる」。同日の追加指示: 任意の文字列もスタンプ一覧へ保存 / ラベルをドラッグで移動可 (既定位置は変更なし) / ラベル部分のクリックでもアイテム選択 / 「Objectとラベルを細い線で接続せよ」 / 「Labelテキスト編集可能に」 / 「選択していなくても最後に操作した対象にたいしてラベルを付与するとする」] -->
- 3行目右端のプルダウン `#cd-stamp-select` は、状態によりスタンプ用と Label 用を兼ねる。切替は `render()` 末尾の `syncStampSelect()`（差分がある項目だけ書き換え）。
- **Label の付与先（`getLabelTarget()`）**: 選択ツールで選択中のアイテム。選択していない場合は最後に操作した対象（`lastOperatedId`）。付与先あり = Label 表示、なし（`null`）= スタンプ表示。スタンプツール中（`currentTool === 'stamp'`）は常に `null`。
  - `lastOperatedId` の更新箇所: `pushAction`（`ADD` = 追加したアイテム、`MODIFY` = 変更したアイテム、`REMOVE` / `CLEAR` = `null`）、`undo`（`REMOVE` の取り消し = 復元したアイテム、`MODIFY` = 対象、他は `null`）、`redo`（`ADD` / `MODIFY` = 対象、他は `null`）、選択ツールの mousedown（ヒットしたアイテム。空白クリックは `null`）。
  - スタンプ表示へ戻す操作: 選択ツールで空白をクリック（プルダウンの `title` にも記載）。対象の削除・全消去・追加の Undo でも戻る。
- **文字スタンプ（付与先なし、表示「スタンプ…」）**: 文字列を選ぶと `currentStamp` に設定して `setTool('stamp')`。クリック位置へ `type: 'text'` を現在の色・フォントサイズで連続配置。「+ 追加…」は `prompt` の入力を `addStampToList` で一覧へ追加し `localStorage['cd.stamps']` へ保存（`loadStamps` / `saveStamps`、`DEFAULT_STAMPS` は常に含む）。
- **Label（付与先あり、表示「Label…」）**: 選んだ文字列を `setObjectLabel` で付与先の `label` に設定する（`MODIFY` 履歴、選択・ツールは維持。描画ツールのまま、描いた直後のアイテムへ付与できる）。
  - 末尾の項目は「任意の文字列…」: `prompt` で入力（既定値は現在のラベル、空欄で解除、キャンセルは変更なし）。入力文字列は `addStampToList` でスタンプ一覧へも保存する。一覧に無いラベルを持つアイテムが付与先の間は、表示用の一時項目 `option[data-cd-label-current]` で出す。
  - 付与済みアイテムの先頭項目は「Label 解除」（空文字を設定）。
  - 描画: `drawObject` 末尾の `drawObjectLabel`（画面・コピー・保存・全範囲撮影で共通）。書体は `drawText` と同じ `bold {size}px sans-serif`。複数行（`\n` 区切り）は 1 行の高さ `round(labelFontSize * 1.15)` で行ごとに描く。
  - 接続線: ラベルがアイテムから離れている場合、`drawObjectLabel` がラベルとアイテムを 1.5px の実線（色はラベルと同じ）で結ぶ。両端は `getObjectLabelConnector`（ラベル矩形の 2px 外側とアイテムの最近点を、交互に 2 回求める）。アイテム側の最近点は `getNearestPointOnObject`（`line` / `arrow` = 線分上、`stroke` = 折れ線上、`ellipse` = 中心から見た方向の輪郭上、その他 = 外接矩形の辺上）。線の長さが 12px 未満（既定位置などの隣接時）と、ラベルが枠（`rect` / `ellipse` / `image` / `text`）の内側にある場合は描かない。
  - 位置（`getObjectLabelRect`）: 既定は自動配置で、`line` / `arrow` は始点の、終点と反対側。その他は外接矩形の左上の上側（上端からはみ出す場合は左下の下側）。
  - 位置変更: ラベルをドラッグするとラベルだけ移動し、`labelDx` / `labelDy`（基準点 `getObjectLabelAnchor` = `line` / `arrow` は始点、その他は外接矩形の左上、からのオフセット）へ保存。以後はアイテムの移動に追従。`null` は自動配置。Label 解除で破棄。
  - 色: アイテムの `strokeColor` / `color`。`image` は `labelColor`（付与時の `currentColor`、選択中の色変更で更新）。
  - 文字サイズ: `labelFontSize`（新規付与時の `currentFontSize`。ラベル付きアイテム選択中のフォントサイズ変更で更新）。
- **ラベルのクリック・ドラッグ（選択ツール）**:
  - `hitTest(x, y, includeLabel)`: 選択ツールの mousedown・ホバー、テキストツールの mousedown、ダブルクリックは `includeLabel = true` で呼び、ラベル部分（`isPointInObjectLabel`、周囲 3px 含む）もアイテムとして判定する。スポイトのフォールバックは従来どおり本体のみ。
  - ラベル上の mousedown はアイテムを選択して `isDraggingLabel` を立てる。3px 以上動かすとラベルの移動、未満はクリック（選択のみ）。mouseup で移動していれば `MODIFY` 履歴。選択中アイテムのリサイズハンドルの判定が先。
  - 選択中アイテムのラベルには破線枠を描く（`drawLabelSelectionBox`、画面表示専用）。
- **ラベルのテキスト編集**:
  - 開始: ラベル部分のダブルクリック（`onDoubleClick`）、またはテキストツールでラベル部分をクリック → `openLabelEditor`。テキスト用の入力欄 `textEditorEl` を共用し、`editingLabelObject` で区別する（位置はラベル矩形、文字サイズは `labelFontSize`、色はラベルの色、全選択状態で開く）。
  - 確定: Enter / Esc / キャンバス上の mousedown（テキスト入力と同じ `commitTextEditor`。先頭の `editingLabelObject` の分岐で `setObjectLabel`）。空欄は解除。Shift+Enter で改行。変更後の文字列は `addStampToList` でスタンプ一覧へも保存。
  - 編集中にプルダウンから選んだ場合は、入力中の内容を破棄してプルダウンの選択を適用する（`change` ハンドラで `closeTextEditor`。「任意の文字列…」のキャンセル時は入力欄を閉じない）。
- **落とし穴**:
  - Undo / Redo は `restoreDoodleObject` の `Object.assign` で復元するため、キーを消さない。`label` は空文字で「ラベルなし」、`labelDx` / `labelDy` は `null` で「自動配置」を表す（JSON スナップショットでもキーが残る値。`setObjectLabel` とラベルのドラッグ開始時に、変更前スナップショットへ必ず入れる）。
  - Label 表示中はプルダウンの `style.width` を切替前の幅に固定し、スタンプ表示へ戻すとき解除する（表示文字列が変わってもツールバー幅を変えない）。
  - ラベル設定後は `blur()` でプルダウンからフォーカスを外す（`select` 上の修飾キーなしキーは `lockAtWindow` が `preventDefault` しないため）。
  - `setTool` は `stamp` 以外でプルダウンの値を空に戻すが、Label 表示は直後の `render()` → `syncStampSelect()` が復元する。
  - `image` 選択時の情報ラベル（pixel サイズ・倍率）は、Label と重なる場合だけ Label の外側へ置く（`drawSelectionBox`）。
  - `isDraggingLabel` の解除は `onMouseUp` の先頭で行う（ドラッグ中にツールが変わってもフラグを残さない）。
  - 入力欄（`textEditorEl`）を閉じた直後は、非表示になった入力欄にフォーカスが残り、その間のショートカットは `isTypingInput` により無視される（テキスト入力・ラベル編集で共通）。Edge headless での実測: 閉じてから 2〜3ms 後のキーは無視、フォーカスが外れるのは 19〜22ms 後（次の `requestAnimationFrame` は 16〜20ms 後）。自動テストでは確定キーの後に待機を入れる（検証では 60ms）。
- 検証（2026-12-11、Edge headless + Playwright、`file://` の `demo.html` へ `page_lock.js` を先行注入）: Label 表示切替、一覧 / 任意文字列での付与とスタンプ一覧への保存、解除、Undo / Redo、移動・複製への追従、文字サイズ・色、矢印・画像・画面上端の配置、ラベルのクリック選択・ホバーカーソル、ラベルのドラッグ移動とアイテム移動への追従、接続線（離すと表示・既定位置と枠の内側は非表示）、ラベルのテキスト編集（ダブルクリック・テキストツール・複数行・空欄で解除・編集中のプルダウン選択）、未選択時の付与（描画直後・ツール切替後）と空白クリック / 削除 / 全消去 / 追加の Undo でのスタンプ表示復帰、PNG 保存への反映（ラベル・接続線）、スタンプの従来動作（配置・「+ 追加…」）、ツールバー幅不変の 64 項目と、種類別の接続線（楕円・直線・手書き・テキスト）5 項目が通過。拡張機能として Chrome に読み込んだ状態は未検証。

### 4. キャプチャ系（領域・全範囲スクロール・Desk/Win）
- **UI の一時非表示**: `captureVisibleTab` / `getDisplayMedia` のフレーム取得直前に `hostEl.style.visibility = 'hidden'` にし、取得後・`catch`/`finally` で必ず `'visible'` に戻す。
- **Chrome Quota 対策**: 全範囲スクロール撮影（`copyFullPageScrollToClipboard`）は `captureTabWithThrottle()` で最低 `560ms` 間隔を空け、`MAX_CAPTURE_VISIBLE_TAB` エラー時は `650ms` 待ってリトライする。
- **固定要素・スクロール対策**: 2 枚目以降のスクロール中に `position: fixed` / `sticky` 要素を一時非表示にし、完了後 `finally` で元に戻す。`html, body, * { scroll-behavior: auto !important; }` を一時挿入し、`canvas` 上限（`MAX_DIM=30000`, `MAX_AREA=180000000`）内に自動スケールダウンする。
- **Desktop/Window フォールバック**: `navigator.mediaDevices.getDisplayMedia` が非 HTTPS 環境や `Permissions-Policy`（350ms 未満の即時 `NotAllowedError`）でブロックされた場合は `CHROME_DOODLE_OPEN_DESKTOP_CAPTURE` で拡張機能ポップアップ（`desktop_capture.html`）を開く。
- **クリップボードフォールバック**: 自動 `navigator.clipboard.write` が拒否された場合は `showCaptureResultModal` でプレビュー・ワンクリックコピー・キャンバス貼付・PNG 保存ボタンを出す（🤖 2026-12-09 確認: 直接 `clipboard.write` 失敗時・モーダルフォールバック時は `console.warn` を出力せず静かにフォールバック）。

## 検証手順・落とし穴
- **構文チェック**: 変更後は必ず各 JS に構文チェックを実行する（ChromeDoodle フォルダで実行）。
  ```bash
  node --check content.js
  node --check background.js
  node --check page_lock.js
  node --check desktop_capture.js
  node --check clipboard_helper.js
  ```
- **拡張機能の反映**: `background.js` や `content.js` を更新したら、`chrome://extensions/` で「更新（リロード）」を押す。既注入タブで拡張コンテキストが失効（`wasExtensionEnv && !chrome.runtime?.id`）した場合、`content.js` は白紙撮影やエラー記録を避けて再起動案内トーストを出し、`Alt+Shift+D` / アイコンクリックによる動的再注入時に `__chrome_doodle_dispose__`（`AbortController`）で旧インスタンス（DOM・`setupPageLock`）を破棄して切り替える（ただし旧方式で注入済みの既存タブは初回のみリロード推奨）。
