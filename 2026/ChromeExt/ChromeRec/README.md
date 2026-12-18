# Chrome Rec

> 🤖[AI 生成・編集を含む (Claude)]

🤖 名称は「Chrome Rec」に統一 (2026-12-18 ユーザー選択。拡張名 `Chrome Rec (AI-generated)`・タブ名・フォルダ名 `ChromeRec/`)

# 概要

🤖 画面 (Web ページのタブ・画面全体・ウィンドウ) と音声を、1 つの webm ファイルに録画する Chrome 拡張機能。2026-12-01 に全面的に書き直した (ユーザー指示「最初から作り直して」)。

- Web ページの右クリック →「Record」で、そのタブを共有ダイアログなしで録画 (tabCapture)
- 複数の画面を横並びに合成して 1 ファイルに録画 (音声は混ぜる)
- 音または画面の動きで自動開始 (直前 10 秒も含める)、無音かつ静止 30 秒で自動終了
- 録画中の分割 (手動 / 指定分ごと)。つなぎ目で音声が欠けず、前ファイルの末尾約 10 秒を次ファイルの先頭に重複 (オーバーラップ) させて保存
- 保存フォルダへ逐次書き込み。書き込み許可がない間もメモリで録画を続け、許可が取れなければブラウザのダウンロードで保存
- 映像 VP9 / 音声 Opus、fps 指定 (初期値 10)
- 🤖 マイクの音声も常に画面の音声と混ぜて録音 (2026-12-18 追加)

# 環境要件


| 項目             | 要件                                                                                                                                                                                                                                                                                        | 確認状況                                                          |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| ブラウザ         | Chromium 系 (Google Chrome / Microsoft Edge) 105 以上 (下記 API のうち最も新しい`systemAudio` に合わせる)。Firefox / Safari は `showDirectoryPicker` (File System Access API) 非対応のため不可                                                                                                                       | Edge で確認済み。Chrome は未確認 (🤖 Chrome 137 以降は `--load-extension` が使えず自動検証できないため。SKILL「落とし穴」参照)                                  |
| 使用 API         | `systemAudio` オプション: Chrome 105 (デスクトップ)<br>File System Access API (`showDirectoryPicker`、ハンドルの IndexedDB 保存): Chrome / Edge 86<br>Manifest V3: Chrome 88<br>`MediaRecorder` (WebM VP9/Opus): Chrome 49<br>🤖 2026-12-01 書き直し版で追加 (2026-12-04 確認): `MediaStreamTrackProcessor` / `MediaStreamTrackGenerator`: Chrome 94 (実験的機能)。`MediaRecorder` の `videoKeyFrameIntervalDuration`: W3C 仕様にあり、Chrome の対応バージョンは未確認。`VideoFrame` (WebCodecs)・`chrome.tabCapture.getMediaStreamId`: 最低バージョン未確認| 各バージョンは Web の公開情報 (下記「参照」)。Edge で動作確認済み |
| OS               | Windows / ChromeOS: 「画面全体」の共有でシステム音を取得可 (第三者情報)<br>macOS: Chrome 141 以上かつ macOS 14.2 以上で可とする第三者情報あり (公式情報は見つからず)<br>Linux: 情報なし                                                                                                     | Windows 11 で確認済み。その他の OS は未確認                       |
| 音声出力デバイス | システム音が再生される出力デバイスがあること                                                                                                                                                                                                                                                | RDP の「リモート オーディオ」で確認済み                           |
| 保存先           | 書き込み可能なローカルフォルダ                                                                                                                                                                                                                                                              | —                                                                |

# インストール

1. Chrome は `chrome://extensions`、Edge は `edge://extensions` を開く
2. デベロッパー モードを ON
3. 「パッケージ化されていない拡張機能を読み込む」でこのディレクトリ (`ChromeRec/`) を選択 🤖[2026-12-18 改名に合わせ修正]
4. ツールバーに拡張機能のアイコンが表示されることを確認 (表示されない場合は拡張機能メニューからピン留め)

# 使い方

🤖 (2026-12-01 書き直し版)

1. 拡張機能のアイコンをクリックすると、録画ページがタブで開く。または、録画したい Web ページで右クリック →「Record」(左に赤丸のアイコン)
   - 🤖 アイコンから開いた場合 (2026-12-09): 「自動開始」が ON になり、クリック時に開いていた Web ページを共有ダイアログなしで一覧に追加して待機する (音か画面の動きで録画開始)。ブラウザの内部ページ (chrome:// 等)・Web ストアなど録画できないタブのときは追加せず、画面を追加した時点で待機を始める。録画ページが開いていればそのタブへ移動して同じ処理をする (録画中・保存中は何もしない)
2. 録画する画面を一覧に追加する
   - 「+ 画面を追加」: 共有ダイアログで画面全体・ウィンドウ・タブを選ぶ (1 回のクリックで 1 つ)。🤖 追加済みの画面と同じものは追加しない (同じ画面を 2 回共有すると映像が止まるため。2026-12-18)
   - 右クリック「Record」: そのタブを共有ダイアログなしで追加し、すぐ録画を始める。録画ページは裏のタブで開き、見ているページはそのまま。タブの音は録画ページで再生するので聞こえ続ける
   - 一覧に画面がない状態で ⏺ を押すと、共有ダイアログで 1 つ選んでから録画を始める
   - 🤖 マイク (2026-12-18): 録画ページを開くとマイクを取得し、常に画面の音声と混ぜて録音する (切替なし)。初回はブラウザのマイク許可の確認が出る。「+ 画面を追加」の左の緑の棒がマイクの音量。取得できない (許可しない・マイクなし) ときは「マイク」に取り消し線が付き、ログに警告を出して画面の音声だけを録音する。マイクの音も音量グラフ・自動開始/停止の判定に入る
3. ⏺ 録画: 一覧の全画面を横並びにして録画する (下のプレビューと同じ配置)
4. ■ 停止: 保存して終了。ログに `保存完了: rec_yyyyMMdd_HHmmss.webm (n bytes)`
   - 停止しても画面の共有は続き、一覧に残る (次の録画に使える)

## ボタン

| 状態 | ⏺ ボタン | ■ ボタン | + 画面を追加 |
| --- | --- | --- | --- |
| 待機なし | ⏺ 録画 | 押せない | 押せる |
| 開始処理中 | 開始中… (押せない) | 開始を取り消す | 押せない |
| 自動開始の待機中 | ⏺ 録画 (待機中のバッファから開始) | 待機を解除 | 押せる (待機をやり直す) |
| 録画中 | ⏺ 分割 (ここまでを保存し、新しいファイルで続ける) | 停止して保存 | 押せない |
| 録画中 (保存フォルダの許可待ち) | 📁 保存を許可 | 停止して保存 | 押せない |
| 保存中 | 保存中… (押せない) | 押せない | 押せない |

- 画面の × はいつでも押せる (共有を終了)。録画中に押すと、その画面の場所は黒のまま録画を続ける。最後の 1 つを消すと停止して保存する
- 処理が 10 秒以上終わらないときは、ログに「警告: 「…」が 10 秒以上終わりません」と出る

## 保存

- 初回は ⏺ を押したときに保存フォルダを選ぶ (初期表示はダウンロード)。以後は記憶したフォルダへ保存する。🤖 操作バー右端のフォルダ名のボタン (📁) で選び直す
- 🤖 フォルダ名のボタンは名前だけ表示する (ブラウザの仕様でフォルダの場所は取得できない)。同じ名前のフォルダが別の場所にあるときは注意
- 書き込み許可が切れている場合 (ブラウザの再起動後、右クリック「Record」で開いた新しいタブなど) は、録画をメモリで続けながら ⏺ が「📁 保存を許可」に変わる。押すとブラウザの確認が出るので「許可」を選ぶ。それまでの分も書き出す。■ 停止を押した場合も同じ確認が出る。最後まで許可が得られない場合は、ブラウザのダウンロードで保存する
- ファイル名は `rec_yyyyMMdd_HHmmss.webm`。自動開始では待機開始からの経過分秒を付ける (`_mmss`)。同じ秒なら `_2`…
- 分割・自動分割は次のキーフレーム (最大 2 秒後) の位置で切り替え、前のファイル末尾の約 10 秒分 (直前の映像キーフレーム位置から) を新しいファイルの先頭に重複させて保存する。録画は 1 本のまま続けるので、つなぎ目で音声が欠けない

## 自動録画・グラフ

- 自動開始: 画面を追加してから ON にする。待機中も録画を続け、直前 10 秒分 (2 秒単位) を残す。音または画面の動きを検知すると、その分をファイルの先頭にして録画を始める (ファイルは変化が起きた時点の約 10 秒前から)。🤖 判定は待機を始めた時点でリセットし、待機中に新たに 1 秒続いた音・動きで開始する。待機前から音・動きが続いている場合は 1 秒後に開始し、ファイルは待機を始めた時点から
- 自動終了 (初期値 ON): 無音かつ静止が 30 秒続いたら保存して停止。🤖 自動で停止したときは自動開始を ON にして待機に戻る (手動で録画を始めた場合も)。■ で手動停止すると自動開始は OFF
- 判定: 🤖 (2026-12-04 変更) 音量が「音声しきい値」(初期 25% = -45 dBFS) 以上、または画面の変化量 (250ms 前から変化した画素の割合) が「動きしきい値」(初期 2%) 以上になった時点からカウントを始め、どちらかが超えている状態が合わせて 1 秒続くと自動開始 (例: 音 0.6 秒 → 続けて画面の動き 0.4 秒でも開始)。両方とも下回るとカウントは 0 に戻る
- レベル表示: グラフの下に現在の音量 (緑) と画面の変化量 (青) を % で表示 (しきい値以上は太字)。右に状態: 待機中は「開始まで 0.6 / 1 秒 (音声から)」(きっかけ = 先に超えた方)、録画中 (自動停止 ON) は「無音・静止 n / 30 秒で停止」
- グラフ (直近 30 秒): 緑 = 音量、青 = 画面の変化量 (縦軸は平方根)、細い横線 = しきい値 (判定中は太線、音声はドラッグで調整)、薄いオレンジの背景 = 録画中。各画面の行にも音量 (緑) と変化量 (青) の棒
- 自動分割: fps の右に分で指定 (0 = なし、小数可)
- タブの表示: 録画中は「REC mm:ss | Chrome Rec」とファビコンの赤丸、待機中は「待機中 | …」、保存中は「保存中… | …」
- fps・自動分割・しきい値はブラウザに記憶

## 画面の構成

🤖 (2026-12-18 ユーザー指示「UI をスタイルよくコンパクトに」)

- 操作バー (上端に固定): fps・分割・自動開始・自動停止 → ⏺ 録画 / ■ 停止 → 状態 (REC mm:ss など) → 右端に保存フォルダのボタン
- 画面の一覧: 右上に「マイク」の音量の棒と「+ 画面を追加」
- 音量・変化量のグラフとしきい値 (画面を追加すると表示)
- プレビュー (縦横比のまま、高さは窓の 42% まで)
- ログ (下端をドラッグして高さを変更。1000 件を超えると古い順に消す)

## 負荷

🤖 (2026-12-18 計測、Edge 158、1920x1080 の画面 1 つ + マイク、10 fps。録画ページの処理時間 = CDP の ScriptDuration)

| 状態 | 変更前 | 変更後 |
| --- | --- | --- |
| 停止中 | 毎秒 289〜403 ms | 毎秒 23 ms |
| 録画中 | 毎秒 430〜487 ms | 毎秒 20 ms |
| 録画中のファイル書き込み | 毎秒 16〜26 回 | 毎秒 0.9 回 |

- 画面が 1 つのときは、映像をキャンバスに描き直さず、画素をコピーして録画へ渡す (1 枚あたり約 2ms。描き直すと 11〜24ms)。画面が複数のときは従来どおり横並びに描く (1 フレームあたり画面 1 つにつき 10ms 以上かかる)
- 画面が静止していても、映像は fps どおりに入り、キーフレームは約 2 秒ごと (静止 8 秒で 81 枚を確認)
- 棒・グラフ・数値の更新は録画ページが見えているときだけ行う

# 参照 (環境要件の根拠、2026-11-09 確認)

- [Privacy-preserving screen sharing controls (Chrome for Developers)](https://developer.chrome.com/docs/web-platform/screen-sharing-controls): `systemAudio` は Chrome 105 (デスクトップ)
- [How to save a file (web.dev)](https://web.dev/articles/files/save-a-file) / [showSaveFilePicker() (MDN)](https://developer.mozilla.org/docs/Web/API/Window/showSaveFilePicker): Chrome / Edge 86、Firefox / Safari 非対応、secure context が必要
- 🤖 [Window: showDirectoryPicker() (MDN)](https://developer.mozilla.org/docs/Web/API/Window/showDirectoryPicker) / [How to open a directory (web.dev)](https://web.dev/articles/files/open-a-directory): Chrome / Edge 86、Firefox / Safari 非対応 (2026-12-04 確認)
- 🤖 [Insertable streams for MediaStreamTrack (Chrome for Developers)](https://developer.chrome.com/docs/capabilities/web-apis/mediastreamtrack-insertable-media-processing) / [MDN](https://developer.mozilla.org/en-US/docs/Web/API/Insertable_Streams_for_MediaStreamTrack_API): Chrome 94、実験的・Baseline 外 (2026-12-04 確認)
- 🤖 [MediaStream Recording (W3C)](https://w3c.github.io/mediacapture-record/MediaRecorder.html) / [Intent-to-Ship: MediaRecorder keyframe configurability (blink-dev)](https://groups.google.com/a/chromium.org/g/blink-dev/c/2ydi1kTIlp0/m/5VlmcX7eBQAJ): `videoKeyFrameIntervalDuration` (2026-12-04 確認)
- [Migrate to Manifest V3 (Chrome for Developers)](https://developer.chrome.com/docs/extensions/develop/migrate): Manifest V3 は Chrome 88 から
- [MediaRecorder (Chrome for Developers blog)](https://developer.chrome.com/blog/mediarecorder): Chrome 49 以上
- [Screen recording with system sounds in Chrome (addpipe)](https://blog.addpipe.com/screen-recording-with-system-sounds-in-chrome.md): Windows / ChromeOS は Chrome 74 以上で画面全体の共有時にシステム音 (第三者)
- [getDisplayMedia allows capturing the screen with system sounds on Chrome on macOS (addpipe)](https://blog.addpipe.com/getdisplaymedia-allows-capturing-the-screen-with-system-sounds-on-chrome-on-macos/): macOS は Chrome 141 以上 + macOS 14.2 以上 (第三者)

# ファイル


| ファイル | 内容 |
| --- | --- |
| `manifest.json` | Manifest V3 (権限 contextMenus / activeTab / tabCapture) |
| `background.js` | アイコンで録画ページを開く (開いていたタブを追加して自動開始で待機)。右クリックメニュー「Record」 |
| `recorder.html` / `recorder.js` | 🤖 録画ページ (画面一覧・合成・録画・保存・自動録画・グラフ) |
| `webmcut.js` | 🤖 webm をキーフレーム位置で切る (先読みの切り捨て・分割) |
| `ticker.js` | 🤖 Worker のタイマー (録画ページが裏のタブでも間引かれない) |
| `framediff.js` | 🤖 画面の変化量の計算 (Worker。録画ページの処理を止めないため。2026-12-18) |
| `icons/` | 拡張アイコン (平面の赤丸) |
