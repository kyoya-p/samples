---
name: markdraw
description: >-
  1 ファイルの Markdown エディタ MarkDraw (2027/MarkDraw/markdraw.html。表・シーケンス図・状態遷移図の
  GUI 編集を内蔵) の構成・生成手順・編集動作の決定事項・検査手順・既知の制約。
  markdraw.html の改修、不具合調査、検査、配置の時に参照。
generated: AI
update: 2026-12-28
---

<!-- 🤖 AI 生成: 2026-12-28 作成。実装コード・生成スクリプト・検査の実行結果・ユーザー指示に基づく -->

# MarkDraw

機能の一覧は `C:\Users\kyoya\projs\samples\2027\MarkDraw\markdraw.md`。ここには、改修に必要なことだけを書く。

## ファイル (`C:\Users\kyoya\projs\samples\2027\MarkDraw\`)

| ファイル | 内容 |
|---|---|
| `markdraw.html` | アプリ本体 (13,792 行、CRLF)。**生成物** |
| `markdraw.md` | 機能説明。動作を変えたら同時に直す |
| `test.md` | アプリの画面を Playwright で操作して書いた説明文 |
| `models\` | Quint のモデル。`markdraw.qnt` = 同期・競合・取り消し、`outline.qnt` = リスト編集。`mise run check` / `verify` |

## 生成

- 元は `C:\Users\kyoya\projs\samples\2026\mdedit` (mdedit.html・seqedit・table・statediagram)。**元のファイルは変更しない**
- 生成スクリプトと部品は、作業用の一時フォルダーにだけある: `C:\Users\kyoya\AppData\Local\Temp\claude\s\058439789480\scratchpad\`
  - 本体 `build-markdraw.mjs`、部品 `markdraw-runtime.js`・`*-parts.txt`・`live-patch.mjs`・`lines-patch.mjs`
  - 一時フォルダーなので消えることがある。ない時は `markdraw.html` を直接編集する
- 実行: `node build-markdraw.mjs C:/Users/kyoya/projs/samples/2026/mdedit <出力.html>`。2026-12-28 に、配置中の `markdraw.html` とバイト単位で一致することを確認
- 置き換えは文字列の完全一致 (`rep`)。件数が合わないと例外で止まる
- 配置: 今の版を退避 → コピー → `cmp` → 配置したファイルで検査。開いている画面は再読み込みが必要

## 構成

- `?e` 付きで編集画面 (左プレビュー・右ソース)、なしで表示画面。本文は `#z=` にも入る
- 表・図のエディタは iframe ではなく Shadow DOM に入れる
- 正はソース欄 (`ta.value`)。`renderPreview` = ソース → 画面、`syncFromPreview` = 画面 → ソース
- カーソルのある所の Markdown 編集 (コード内「第8.6部」)
  - `live` = 編集中の記号。種類は `in` 装飾・リンク・画像 / `li` 黒丸・番号 / `pf` 見出し・引用 / `fc` コードの囲み / `hr` 区切り線
  - `deco` = 表示しているだけで、まだカーソルが入っていない記号
  - 流れ: `liveCheck` (カーソル移動) → `liveInline` / `liveLead` / `liveMark` / `liveRule` で表示 → `liveInput` → `liveWrite` でソースへ → `liveOff` で戻す
  - URL の `...` は `span.dots` で、本当の URL は `_u` に持つ。文字を読む時は `textContent` ではなく `liveRead` を使う。編集欄は `#urlPop`
  - `lineToks` は 1 行 4,000 文字・80 ms で打ち切り。超えた行では記号を出さない
- ファイル同期: `syncOnce` = `pullFile` (外部の変更を `merge3` で合成) → `writeHandle` (直前に更新日時と大きさを再確認) → `wrote`

## ユーザーが決めた動作 (変えない)

- ソースの 1 行 = 画面の 1 行。空行を勝手に入れない。空行もクリック・入力・削除できる。リストの間隔は本文と同じ
- `-` は、空白を打つか、ほかの行へ移った時にリストになる。`-abc` は文字のまま (2026-12-27 選択)
- 黒丸・装飾・リンクなどは、カーソルを合わせた所だけ元の Markdown になり、キーボードで編集できる
- リンクは `[静止画](...)` と表示し、`...` はモードレスの欄で編集する
- リストの先頭の項目を字下げした時の階層は、Mermaid 標準に合わせる
- 開いたファイルとは双方向に常時同期。保存できる時だけ動き、形式はファイル名で決める。状態は常に表示する
- 表は、ソースでも列の幅をそろえる
- 図をまるごと選んで Delete / Ctrl+X で削除できる。選んだ図のソースに色を付ける
- F5 の後も、同じ行を表示する

文字編集の動作を変える時は、先に既存ツールの実際の動作を測る。検査が全部合格していても却下されたことがある。

## 検査

- 全体: `node run-regression.mjs <レポート.html>`。テキスト・シーケンス図・状態遷移図・表の 4 組を同時に実行。12〜25 分なのでバックグラウンドで。2026-12-26 は 1008/1008
- 指摘された不具合は、必ず検査に追加する
- 検査の後、マウスとキーだけで普通に操作し、スクリーンショットを目で確かめる
- 操作は CDP の実マウス・実キー。1 本ずつ別のポートとプロファイル (`C:\Users\kyoya\.pwtmp\` の下) を使う
- Windows のクリップボードは使わない (`cdp.mjs` が差し替える)。画面を出す Playwright でも Ctrl+C / X / V は押さない
- 負荷が高いと、固定の待ち時間が足りずに落ちる検査がある。落ちたら単独で再実行し、本当の不具合かを確かめる
- Playwright は `TEMP` / `TMP` を `C:\Users\kyoya\.pwtmp\t` にして実行 (既定の Temp では終了処理が止まる)
- 画面を出した Chrome なら、保存ダイアログを Win32 のメッセージで操作して、本物の保存まで試せる (`save-dialog.ps1`)。Playwright の録画は ffmpeg の版が合わないため、画面のフレームから作る (`rec.mjs`)
- 終わったら自分の Chrome を `Browser.close` で閉じる。条件で探してまとめて終了するスクリプトは、承認なしに使わない

## 既知の制約

### 同時の書き込みで、外部の変更が消えることがある

保存直前の確認から書き込み完了までの間に、ほかのアプリが同じファイルを書くと上書きされる。書き込みを 0.15 秒遅らせた試験で 40 回中 17 回、遅らせない試験で 0 回 (2026-12-27)。未修正。

- `createWritable()` の内容は、閉じた時に初めてファイルへ反映される ([MDN](https://developer.mozilla.org/en-US/docs/Web/API/FileSystemFileHandle/createWritable))。更新日時を条件にして書く引数はない
- `mode: "exclusive"` は、同時に開ける書き込みを 1 つにする指定 (MDN では非標準)。ほかのアプリの書き込みを止めるという記載はない
- 外部の変更は 1.5 秒ごとの確認で検知する。変更の通知を受ける `FileSystemObserver` は使っていない ([Chrome 133 のリリースノート](https://developer.chrome.com/release-notes/133)に記載あり)

### CommonMark (GitHub など) と表示が違う書き方

参照実装 commonmark.js 0.31.2 と、配置中の `markdraw.html` で同じ入力を比較 (2026-12-28)。

| ソース | CommonMark | MarkDraw |
|---|---|---|
| `foo` の次の行に `---` | 見出し 2 | 段落と区切り線 |
| `foo` の次の行に `===` | 見出し 1 | 文字のまま |
| `foo` の次の行に `-` だけ | 見出し 2 | 段落と空のリスト |
| `foo` の次の行に `14. a` | 段落の続き | 番号付きリスト |

段落の中の改行も違う (MarkDraw は改行、CommonMark は空白扱い)。
