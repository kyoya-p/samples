---
name: mermaid-statediagram
description: Mermaid stateDiagram / stateDiagram-v2 の単一HTML状態遷移図エディタ (statediagram/statediagram.html) の構成・対応構文・配置規則・mdedit 連携・検証手順のリファレンス。状態遷移図エディタの改修や mdedit への組み込み時に参照。
generated: AI
update: 2026-12-23 # 🤖 2026-12-18 (mdedit_b/c 削除・mdedit.html 組み込み)、2026-12-19 (Mermaid 構文照合・MDEDIT_QS/MDEDIT_HASH 削除・fileDrag 通知)、2026-12-23 (スキル同期)
---

<!-- 🤖 AI 生成: 2026-12-17 作成。statediagram.html の実装、Playwright + Chrome の操作結果、Mermaid 公式文書 (https://mermaid.js.org/syntax/stateDiagram.html、v13.0.0 表示) に基づく -->

# mermaid-statediagram — 状態遷移図エディタ

## 対象ファイル (`2026/mdedit/` からの相対パス)

- `statediagram/statediagram.html`: 2026-12-17 ユーザー指示「statediagram-v2 を実装して」で作成 (空ファイルはユーザーが用意)。単一 HTML、外部ライブラリなし、file:// で動く
- 形は `seqedit/seqedit.html`・`table/table.html` と同じ: 上=操作バー / 左=図 / 右=ソース (行番号・エラー帯) / 下=ステータスバー。背景白、操作できる所はカーソルを変える
- 🤖 mdedit.html に組み込み済み (2026-12-18、ユーザー指示「statediagram.html を mdedit.html から呼び出せるようにして」)。親側の変更点は mdedit スキル「状態遷移図の組み込み」の節

## モード

- `?e` で編集、無しは表示 (図だけ。右上に鉛筆ボタン)。`?mdedit` = mdedit のモーダル、`?mdedit&inline` = インライン (seqedit と同じ)
- 元データ: `#src=` (encodeURIComponent) → 無ければ localStorage `statediagram.src` / `name` → 無ければデモ。分割幅は `statediagram.w`
- `window.MDEDIT_QS` / `window.MDEDIT_HASH` (旧 mdedit_b srcdoc 用) は 2026-12-19 に削除済 (`location.search` / `location.hash` のみ参照)。`IN_MDEDIT` 時は `dragenter`/`dragover` でファイルドラッグを `{type:'fileDrag'}` 通知 <!-- 🤖 2026-12-23 更新 -->
- Markdown を開くと ```` ```mermaid ```` のうち stateDiagram で始まるブロックだけを対象にし、複数あれば `#sBlk` で切り替え

## 対応構文 (公式文書で確認した範囲)

- ヘッダ `stateDiagram` / `stateDiagram-v2` (文書: `-v2` は後方互換の別名)
- `state "説明" as ID`、`ID : 説明` (2 つ目以降の説明は区切り線の下に並べる)、`[*]` (遷移の向きで開始/終了、領域ごとに別物)
- `A --> B : ラベル`、`state ID { ... }` (入れ子可)、`--` で並行領域、`<<choice>>` `<<fork>>` `<<join>>`
- `note left of / right of ID : 文`、複数行は `end note` まで
- `direction TB|LR` (文書の例は TB・LR のみ。BT・RL も受け付ける)。複合状態の中にも書ける
- `classDef` / `class ID1,ID2 名前` / `ID:::名前`。文書の制約「開始・終了状態には適用不可」「複合状態とその内部には適用不可」に合わせ、複合状態とその内部には色を付けず警告
- `%%` コメント、`accTitle` / `accDescr`、フロントマター `title:`
- 文書に記載が無いもの: `style` 文 (解釈はするが警告)、ラベル内の `<br>` (改行として表示)
- 領域 (複合状態・並行領域) をまたぐ遷移: 文書「異なる複合状態の内部状態間の遷移は定義できない」→ 警告し破線の直線で描く。GUI からは作らない

## 編集操作

- すべて「行配列を作って `commit()`」。前後一致部分を除いた差分を `execCommand('insertText')` で置換するので、ソース欄の Ctrl+Z / Ctrl+Y にそのまま載る (インラインではソース欄を画面外に置いて同じ仕組みを使う)
- クリック: 選択 (ソース行を強調、ソースのカーソル行 → 図の選択も同期)
- ダブルクリック: 状態=表示名 (説明行は個別)、遷移=ラベル、ノート=複数行 (Ctrl+Enter 確定)、空き領域・複合状態の空き部分=その領域に状態追加
- 表示名の変更規則: 説明があれば 1 つ目を置換。無ければ英数字 ID として有効なら ID 変更 (全参照を列単位で置換)、それ以外は `state "名前" as ID` を加える
- 状態 (または下の接続ハンドル) からドラッグ: 状態へ離すと遷移追加、空き領域なら新しい状態 + 遷移。選択した遷移の両端ハンドルで付け替え
- 右クリックメニュー: 状態 (名前・ID・説明行・遷移・開始/終了・ノート・子状態・種別・削除)、複合状態 (並行領域・内部の向き)、遷移 (ラベル・反転・削除)、ノート (左右移動・削除)、空き領域 (追加・向き)
- 遷移を消して状態の記述が無くなる場合は、その状態だけの行を残す。状態の削除は別名行・説明行・遷移・ノート・class 指定も消す
- 保存メニュー: ソース保存 (File System Access API、無ければダウンロード)、SVG 書き出し (CSS 変数を実値に置換、操作用要素を除去)、Markdown コピー

## 配置 (領域ごとの階層型レイアウト)

- 閉路除去 (DFS で後退辺を反転) → 最長路で段付け (辺の長さ 2、間の段にラベル用の仮頂点) → 重心法 + 隣接交換で交差削減 → 段内位置は加重平均を間隔制約付き単調回帰 (PAV) で反復
- 各頂点は図形の中心を基準に、ノート・自己遷移を含む前後の広がりを持つ (同じ段・遷移の先と図形の中心が揃う)
- ノート: TB/BT は左右。LR/RL は遷移線と重ならないよう left → 上、right → 下。自己遷移: TB/BT は右、LR/RL は下 (片側だけにノートがあれば反対側)
- 四角い図形・fork/join は段の向きの辺から出入り (短い直線部分を付けて矢じりを段の向きに)。円・菱形は中心向きで切り取り
- 並行領域は TB/BT で横、LR/RL で縦に並べ、始まりの段を揃える。複合状態は内側を先に配置し外形を 1 頂点として扱う
- 塗りだけ指定 (color 無し) の classDef は塗りの明るさで文字色を決める (暗いテーマで読めなくなったため)

## mdedit 連携 (seqedit と同じ取り決め)

- 子 → 親 `{mdedit:1,type}`: `ready` / `src {src}` (変更ごと) / `commit {src}` (Ctrl+S) / `size {h}` (インライン) / `wantEdit` (表示状態でダブルクリック)
- 親 → 子: `get {id}` → `src {id,src}` (モーダル・インライン共通)。`set {src}` / `theme {theme}` / `measure` はインラインのみ (seqedit も同じ)
- 高さ通知は setTimeout (画面外の file:// iframe では rAF・ResizeObserver が動かないため)
- mdedit 内ではファイル操作ボタン (`.fileops`) を隠し、ドロップを無効化

## 検証 (2026-12-17 実施、Playwright + Chrome、TEMP/TMP=C:\Users\kyoya\.pwtmp)

- GUI 21 項目: 選択と行強調、名前編集、Ctrl+Z/Y、空き領域で追加、ドラッグで遷移、遷移削除、ラベル編集、ノート複数行、向き変更 (メニュー・セレクト)、種別変更、ハンドルから追加、終点付け替え、状態削除、並行領域追加、複合状態内追加、ソース直接編集とエラー表示、Markdown 複数ブロック、表示/編集モード切替、SVG 書き出し
- mdedit 連携 10 項目: モーダル (ready・src・get・commit、ファイル操作非表示)、インライン表示 (size 追従・wantEdit・theme・set 後の再通知)、インライン編集 (画面外ソース欄での Ctrl+Z、hover でツールバー)
- 構文 6 項目 (旧ヘッダ・`:::`・空白なし矢印・日本語 ID・入れ子・別名付き複合、警告 3 種、エラー、ヘッダ無し、空から追加、LR の自己遷移 + 左右ノート)
- 4 方向 × ライト/ダークでデモ図の図形・ノート・ラベルの重なり無し、ノートと遷移線の交差無し
- 既知: LR で自己遷移と左右両方のノートがあると、下側ノートの点線が自己遷移ラベルを横切る

## mdedit.html 組み込み時の修正 (2026-12-18) <!-- 🤖 AI 追記: ヘッドレス Chrome (CDP 直接操作) の計測結果に基づく -->

- 🤖 `syncBlk`: ブロック選択欄 `#sBlk` は図が 2 つ以上の時だけ出す (seqedit の `labels.length<2` と同じ)。mdedit の埋め込みは常に 1 ブロックで、編集状態の操作バーに「1: 状態遷移図 (1 行目)」が出ていた
- 🤖 インラインでメニューが開いた直後に閉じる不具合: メニュー表示 → `size` で親が iframe を伸ばす → 子の `resize` → `closeMenu()` (計測: 表示 60ms、resize 95ms で閉じる、iframe 351 → 376 → 351px)。インライン (`?mdedit&inline`) では幅が変わった resize だけで閉じるようにした。単体は従来どおり resize で閉じる
- 🤖 検証 (2026-12-18): 単体 5 項目 (図 2 つで選択欄あり・切替、図 1 つの .md / .mmd で選択欄なし、resize でメニューが閉じる)、JS エラーなし

## 文字の縁取り (2026-12-18) <!-- 🤖 AI 追記: ユーザー指示「statediagram テキスト周囲の白縁取りが seqedit らと異なる。あわせて」 -->

- 🤖 変更前: 遷移ラベルの背後に白い角丸矩形 `.lbg` (`fill:var(--panel);fill-opacity:.94`)、文字自体に縁取りなし。seqedit は全テキスト `.t` に `paint-order:stroke fill;stroke:パネル色;stroke-width:4px;stroke-linejoin:round;stroke-linecap:round` (seqedit.html の SVG 組み立て部の style)
- 🤖 変更後: `SVG_CSS` の `.sd text` に seqedit と同じ 5 指定を追加 (状態名・説明・遷移ラベル・ノート・題名すべて)。`.lbg` は `fill:transparent` にして残す (選択枠 `.sel .lbg`・クリック範囲・その場編集の位置決めに使用)
- 🤖 classDef / style で塗り (`fill`) を指定した状態は、文字の `stroke` を塗りと同じ色にする (`styleOf`)。パネル色のままだと濃い塗り + 明るい文字で文字が潰れるため (AI の判断で追加)
- 🤖 検証 (2026-12-18、ヘッドレス Chrome 159、mdedit に両方の図を並べてライト / ダーク): seqedit のメッセージ文字と statediagram の遷移ラベル・状態名・ノートの computed style (paint-order / stroke / stroke-width / linejoin / linecap / fill) が一致。`fill:#333333` の状態は stroke = rgb(51,51,51)。ラベルのクリックで遷移選択・ダブルクリックで編集欄、JS エラーなし。SVG 書き出しは未再確認

## seqedit 準拠の UI・ファイル機能 (2026-12-18) <!-- 🤖 AI 追記: ユーザー指示「ファイル保存機能や UIスタイルなど、seqeditにあわせて」。seqedit/seqedit.html のコードを読んで移植 -->

- 🤖 画面構成: 左レール `.rail` (開く / 再読込 / 保存 / Demo / 表示) + 文書バー `div.bar` (`#fn` `#sBlk` `#bAdd` `#sDir`) + ドック `.dock` (`#bZm` `#zv` `#bZp`) + フッタ (`#st` 通知 / `#hInfo` 件数 / `.hint` / `#hPos` 行・列)。id・CSS 変数・寸法は seqedit と同じ (`#bZv`→`#zv`、`#fileIn`→`#file`、`#info`→`#hInfo`)
- 🤖 表示モード (`?e` なし): 操作バーは右上のピル、ポインタが 60px 以内の時だけ `header.near` で表示。幅 820px 以下: レール横並び・ソース欄は下
- 🤖 図のスタイル (`SVG_CSS`): 文字 13px / 枠 `--frame` 1.5px・塗り `--panel` / 線・矢印 `--ink` 1.5px / ノート `--note`・`--note-line` 1px。旧変数 `--st-fill` `--st-line` `--dark` `--edge` `--comp-*` は廃止
- 🤖 ファイル: `pick()` (id `statediagram-md`・`startIn`)、ドロップで `getAsFileSystemHandle`、`#fn` に `[mermaid ブロック]` `[Markdown・図なし]` `[自動追従]` `[要許可:クリック]` `[追従不可]`、`checkFileUpdate` (1.5 秒毎・focus・visibilitychange。未保存変更があれば保留通知)、`saveFile` (Ctrl+S。外部変更なら confirm)、`reloadFile`、IndexedDB `statediagram` にハンドル保持 → 起動時に再取得
- 🤖 保存メニュー: 上書き保存 / Markdown形式 *.md / HTML形式 *.html (`embedded-data` 入り単体 HTML) / Mermaid形式 *.mmd / SVG画像 *.svg / Markdown コピー。PlantUML 形式は無い (変換を持たない)
- 🤖 永続化: `statediagram.src`・`statediagram.doc` (name, crlf, md, idx, saved) と URL ハッシュ `#z=` (deflate-raw + base64url、不可なら `#src=`)。mdedit 内 (`IN_MDEDIT`) は従来どおり `src` の postMessage のみ
- 🤖 ズーム ±0.1 (0.1～3)、倍率クリック = 100% → 全体表示 → 元。分割バー: 端 60px 未満で閉じる・ダブルクリックで開閉 (`statediagram.w/h/w0/h0`)。ソース欄 Tab = 空白 2 個
- 🤖 `.md` で stateDiagram ブロックが無い時: 「＋ 状態」で末尾に ```mermaid ブロックを追加 (`appendBlock`)
- 🤖 mdInline の CSS は seqedit と同じ (`div.bar`・`.dock` を下に浮かせホバー表示)。`.src` だけは Undo (execCommand) 用に display:none にせず画面外へ置く

## 本家 mermaid.js との突き合わせ (2026-12-18) <!-- 🤖 AI 追記: ユーザー指示「ちゃんとしたmermaidにfix」。mermaid 11.17.2 (cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js) をヘッドレス Chrome で実行した結果。推測ではなく実測 -->

- 🤖 方法: `mermaid.parse` / `mermaid.render` / `mermaid.mermaidAPI.getDiagramFromText(src).db` (`getStates` `getRelations` `getDirection`) の結果と当方 `parse()` を比較
- 🤖 本家で解釈エラー → 当方もエラー: ID に `-`、`classDef a,b …`、`classDef default`、ルートの `--`、`A --> B :` (空ラベル)、`state "" as A`、1 行ノートに `:`、ID が `note` `class` `classDef` `style` `default` `click` `scale` `href` `state`
- 🤖 本家で描画エラー → 当方もエラー: 中身の無い複合状態 (No such shape: roundedWithTitle)、中身の無い並行領域 (No such shape: divider)
- 🤖 本家は受理するが意味が違う → 当方はエラー/警告: `direction TD` (本家は `direction` と `TD` という状態を作る)、`state "x" as J <<choice>>` (本家は別の状態を作る)、`state A` だけ・`class`/`style` だけで現れた状態 (本家は描かない)、`A:::c` の単独行・説明行 (本家はクラスを付けない。遷移の行でだけ有効)、種別宣言が最初の出現より後 (本家は無視)、同じ状態の 2 つ目以降のノート (本家は最後の 1 つ)、ラベル中の `;` や タグでない `<` (本家はそこで切る)、浮動ノート `note "x" as N` (本家も描かない)
- 🤖 本家と同じに直した解釈: `[[choice]]` `[[fork]]` `[[join]]`、行末 `%%` (`:` より前のみコメント)、`hide empty description`・`scale N width`・`click …` を受理、`[*]` 単独行、文字列の `\n` は改行にしない (`<br>` `<br/>` `<br />` のみ)、ヘッダ `stateDiagram-v2 %% c`
- 🤖 GUI が書く構文: 種別変更は `state ID <<kind>>` を最初の出現の前に置く (`opSetKind`・`fixKinds`)、別名を消した行は `ID` だけの行 (`dropAlias`)、空になった複合状態・並行領域は畳む (`collapseEmptyComps`)、`:` `;` 入りノートは複数行形式、ノートは 1 状態 1 つ
- 🤖 本家と違うまま残したもの: 1 行の複合状態 `state C { A --> B }` (当方エラー表示・未対応)、領域またぎ遷移 (本家は描く。当方は警告 + 破線)、複合状態への classDef (本家 db にはクラスが付く。当方は警告して色を付けない)、題名の `<br/>` (当方 1 行)
- 🤖 検証結果: 構文 60 ケース 一致 56 / 不一致 4 (上の「意味が違う」2 種 + 1 行複合)、GUI 操作 29 手順の出力すべて本家で parse・render 可・ルートの状態 ID 集合一致、単体ファイル操作 35 項目 PASS、mdedit 連携 20 項目 PASS
- 🤖 ファイル操作の検証方法: ダイアログは自動操作できないため `showOpenFilePicker`/`showSaveFilePicker` だけ差し替え、OPFS (`navigator.storage.getDirectory()`) の本物の FileSystemFileHandle を渡した。実ダイアログ・実ディスクのファイルでは未確認

## Mermaid 構文との照合 (2026-12-19 code ck) <!-- 🤖 AI 追記: ユーザー選択「statediagram 本体と Mermaid 構文を照合」。mermaid.js.org 公式文書と、GitHub の mermaid@11.17.2 タグの stateDiagram.jison を node で実行して照合 (作業場所 C:\Users\kyoya\AppData\Local\Temp\claude\s\097718039600\scratchpad\statecheck) -->

- 🤖 公式文書の構文は全項目、読込・描画に対応 (状態宣言 3 形式、遷移とラベル、`[*]`、複合状態、choice/fork/join、ノート、`--`、direction、`%%`、classDef / class / `:::`、1 行の accTitle / accDescr、フロントマターの title)。公式文書は `stateDiagram` を正、`stateDiagram-v2` を別名と記載
- 🤖 本家 11.17.2 が拒否・別解釈するのにエディタが通すもの: ラベル中の `direction XX` (本家は行を direction と読み遷移が消える。statediagram.html:387・467)、ラベル・説明の `::` (本家は構文エラー。436-439・1432-1436)、`-` を含むクラス名 (376・387)
- 🤖 本家が受理しエディタがエラーにするもの: `state "d1" as s1:d2` (383・541)、1 行の複合状態 `state X { a --> b }` (519)、小文字の `direction lr` (375)、大文字始まりの `State` / `Note` (516・501)、`#` で始まる行 (本家は読み飛ばし。587) → 2026-12-19 対応 (下の節)
- 🤖 GUI 操作での欠落: 状態の削除で `style a,c ...` の行ごと消える (`class` 行は書き直す。1551)、遷移の削除で `a:::k` の単独行が残る (1406-1407)、別名ラベルの編集で `"` → `'` (1484・1490)、ノート編集で各行を trim (1581)、空になった複合状態の内部の direction・コメント行を削除 (1462-1470)
- 🤖 一部対応: フロントマターは title のみ (config 無視)、`%%{init}%%` は無視、複数行の `accDescr { }` は保持・描画なし、`hide empty description` / `scale` / `click` は受理のみ、classDef の CSS は fill・stroke・color など一部 (965-981)
- 🤖 未確認: v13 の新しい構文解析器との照合、本家の描画結果との比較

## 本家が受理する書き方への対応・状態削除の修正 (2026-12-19) <!-- 🤖 AI 追記: ユーザー選択「本家では通るのにエラーにする書き方に対応」「状態の削除で相手の状態も消える不具合を修正」。mermaid 11.17.2 (cdn.jsdelivr.net/npm/mermaid@11.17.2) をヘッドレス Chrome で実行して確認 -->

- 🤖 本家の挙動 (実測): `state "d1" as s1:d2` は ID s1・説明 d1 と d2 (3 つ目以降の `:` は捨てる。`{` 付きは ID が `s1:d2` になるので対象外)。1 行の複合状態は `state X { a --> b }`・入れ子・別名付き・`{` の後に続けて次の行で閉じる・中身の行末で閉じる・行末 `%%` を受理し、中にラベル (`: go }`) があると解釈エラー (説明が `}` まで読む)。`direction` は大小文字を問わず向きより後ろは無視。`State` `Note` `as` `left of` `end note` `<<Choice>>` も受理。`#` で始まる行はコメント (ただしルートで `direction XX` を含むと向き指定)。ヘッダ `stateDiagram` は大小文字を区別
- 🤖 解析: `splitSegs` が 1 行の複合状態を区切りに分け、区切りより前を空白で埋めた文字列として読む (列位置が元の行と一致し refs をそのまま使える)。区切った行は `M.oneLine`・`M.segs`、字下げ単位 `M.unit` の計算からは除く。`RX.aliasD` で `as ID:説明` (ラベル種別 `aliasDesc`)。`RX.dir` は i フラグ・末尾無視 (警告)、state / note 系の正規表現と GUI の state 行の正規表現に i フラグ、`#` 行は読み飛ばす
- 🤖 GUI: 図からの編集は行単位なので、1 行の複合状態があると操作関数 (op* 20 個を `guardOne` で包む) は先に複数行へ直して (`expandOneLine`、Ctrl+Z 1 回で戻る) 通知し、操作はやり直してもらう。`aliasDesc` の編集は `:` `{` `%%` を不可、空にすると `:` から消す
- 🤖 状態の削除 (`opDeleteState`): 消える遷移の相手の状態で、他に状態を作る記述 (class / style / state ID だけの行を除く) が無いものは、その遷移の行の位置に ID だけの行を残す (以前は相手も図から消えた)
- 🤖 検証: 構文 31 例を本家と比較。本家が受理する例は当方もエラーなしで状態・遷移・向き・ノートが一致。例外は 2 つで当方はエラーのまま (`{` 付きの `as s1:d2`、ルートの `# direction XX`)。ラベル入りの 1 行複合状態は両方エラー。既存の構文例で結果が変わったのは対応した 6 例 (1 行複合・`#` 行・小文字 direction・`State`・`Note`・`as s1:d2`) だけ。図からの操作 31 件の出力すべて本家で parse・render 可、JS エラーなし。mdedit 埋め込み 3 種 ready
- 🤖 未対応のまま: `classDef` / `class` / `style` / `accTitle` の大文字の書き方 (本家 11.17.2 で `ClassDef` `Class` `Style` `AccTitle` `AccDescr` は解釈エラーにならず、ClassDef・Class・Style は状態に適用されることを確認)、行の途中の ` #` コメント、`a:::k` の単独行の残り・`"` → `'`・ノートの trim
