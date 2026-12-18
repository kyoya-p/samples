---
name: mermaid-statediagram
description: Mermaid stateDiagram / stateDiagram-v2 の単一HTML状態遷移図エディタ (statediagram/statediagram.html) の構成・対応構文・配置規則・mdedit 連携・検証手順のリファレンス。状態遷移図エディタの改修や mdedit への組み込み時に参照。
generated: AI
update: 2026-12-18 # 🤖 2026-12-18 (mdedit_b/c 削除の反映、mdedit.html への組み込み)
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
- `window.MDEDIT_QS` / `window.MDEDIT_HASH` を先に読む (srcdoc で開いていた mdedit_b 用。mdedit_b は 2026-12-18 削除、seqedit/table と同じ形で残置) <!-- 🤖 2026-12-18 更新 -->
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
