---
name: chrome-recorder
description: >-
  Chrome 拡張 ChromeRecorder (getDisplayMedia / 右クリック tabCapture の画面を合成し MediaRecorder で webm に保存。
  音・画面の動きによる自動開始/終了、キーフレーム位置での分割・先読み) の構成、Playwright (Edge) による検証手順、
  検証結果と落とし穴。ChromeRecorder の修正・検証時、ブラウザでの画面・システム音録画の話題で使用する。
---

> 🤖 AI 生成 (Claude)。2026-11-09〜12-09 の各セッションで確認した事実を日付付きで記載

# ChromeRecorder 開発・検証スキル

🤖 2026-12-18: ディレクトリは `ChromeExt/ChromeRec/` (43c60a4 で `ChromeRecorder` から改名)。本文中の旧パス `ChromeExt/ChromeRecorder/` は改名前の記録。名称は「Chrome Rec」に統一 (manifest name `Chrome Rec (AI-generated)`、旧 `Desktop Recorder (AI-generated)`。README 見出し、タブ名は従来どおり)

## 構成 (2026-12-01 全面書き直し版)
🤖 ユーザー指示「最初から作り直して」(選択 b: 全機能を新規に書き直す)。理由: 実 Chrome で「録画・停止とも押せない」「保存されない」「画面削除 × が効かない」が続き、原因 (どの await で止まったか) を特定できなかったため。旧版の内部構成 (bindWriter / startPre / tempSrc / composite など) は廃止。旧版の経緯は下の「旧版 (〜2026-12-01)」
- [manifest.json](../../../manifest.json): MV3。権限 `contextMenus` `activeTab` `tabCapture`。アイコン `icons/rec{16,32,48,128}.png`
- [background.js](../../../background.js) (書き直しの対象外、2026-11-27 版。🤖[2026-12-18 ck: 2026-12-09 に openRecorder を追加 (下記)、旧版の節から移動]): アイコンで録画ページを開く。右クリック「Record」→ `recordTab(tab)`: 録画ページが無ければ `recorder.html#record=<tabId>` を対象タブの隣に非アクティブで作成、あれば `tabs.sendMessage({cmd:"record", tabId})` (拡張ページの `runtime.onMessage` で受信できることを Edge で確認)
  - 🤖 2026-12-09 ユーザー指示「アイコンから開いた場合は自動開始を有効にし、可能なら開いていたタブを録画対象とする」: `action.onClicked(tab)` → `openRecorder(tab)`。`capturable(tab)` (chrome:// 等の内部ページ・Web ストアを除外) なら tabId を渡す。新規は `recorder.html#arm=<tabId>` を元タブの隣にアクティブで作成、既存は前面化 + `sendMessage({cmd:"arm", tabId})`、録画ページ自身からのクリックは移動のみ。ページ側 `armTab(tabId)`: idle/armed のときだけ、`captureTab()` で一覧に追加 (失敗はログのみ) → `#autoStart` を ON → 画面があれば `arm()`、なければ ON のまま待ち、`sourcesChanged()` の idle 分岐で画面追加時に `arm()`。Playwright (Edge) で `#arm=` と SW からの `openRecorder` 呼び出しを確認 (activeTab の付与がないため tabCapture は失敗→ログのみで続行)。実アイコンクリックでのタブ取得は未確認
- [ticker.js](../../../ticker.js): Worker の setInterval。ページ側のタイマーは裏のタブで 1 秒単位に間引かれるため、合成描画 (1000/fps ms) とレベル計測 (50ms) に使う。拡張ページの CSP で blob: Worker は使えないのでファイルにする
- [webmcut.js](../../../webmcut.js) `WebmCutter`: MediaRecorder の webm を要素単位で読み、ブロック `{bytes, video, key, t, ctc}` に分ける。書き出し先 `sink` が無い間は `items` にため `keepMs` (待機中 10000、録画中 Infinity) で古い分をキーフレーム位置で捨てる。`open(sink)` = ためた分 (先頭の映像キーフレームから) + 以後を sink へ (`overlapMs > 0` なら `trim(overlapMs)` で直近分を保持)、`cut(sink)` = 次の映像キーフレームから書き出し先を切り替え前の sink で解決 (分割)。`overlapMs` (既定 0、録画時は 10000) が正なら書き出し中も直近 `overlapMs` 分を保持し、分割時に前ファイル末尾の直近キーフレーム位置から新ファイルの先頭へ複製する。各ファイル = ヘッダー (EBML + Segment(長さ不定) + Info + Tracks) + Cluster(長さ不定、Timecode = ctc − 開始キーフレームの ctc)
- [recorder.js](../../../recorder.js):
  - 状態 `state`: idle / starting / armed / recording / stopping。`render()` が state と `sess` (録画中の情報: pending=保存フォルダ許可待ち、splitting) だけからボタンの有効・表示を決める (README「ボタン」の表)。すべての操作は `run(label, fn)` で実行: 例外はログ、starting 中の失敗は idle へ戻す (stopping 中の失敗は `stopRecording` の finally で MediaRecorder を止めて idle へ、2026-12-04)、10 秒で「警告: 「label」が 10 秒以上終わりません」
  - 画面 `sources`: `addSource(stream, tabId, title)` で映像トラックの clone を `MediaStreamTrackProcessor` で読み続け最新の `VideoFrame` を `s.frame` に保持 (前のフレームは close)。× (`removeSource`) は常に有効。`sourcesChanged()`: idle → 合成を作り直す / armed → 待機をやり直す / recording → 残りがなければ停止 (残りがあればその場所は黒)
  - 合成 `Mixer`: 全画面の最初のフレームを最大 3 秒待って枠サイズを決め、`OffscreenCanvas` に横並びで描画 (枠に合わせて縮小)、`new VideoFrame(canvas)` を `MediaStreamTrackGenerator` へ書く。1 画面でも同じ経路 (静止画面でもフレームが一定間隔で出る → キーフレームが 2 秒ごとに必ず来る)。音声: 1 本はそのまま、複数は AudioContext で混ぜる (running にならなければ 1 本目だけにして警告)。プレビューは生成トラック
  - 録画 `Recording`: `MediaRecorder(mixer.stream, {videoKeyFrameIntervalDuration: 2000})` を `start(1000)`、データを WebmCutter へ。待機中 (armed) も同じ 1 本で録り続け、開始時は `keepAll()` してそのまま使う (先読み)
  - 保存: `folder(interactive)` = 記憶したハンドルの `queryPermission` が granted ならそれ、interactive (`navigator.userActivation.isActive`) のときだけフォルダ選択・`requestPermission`。使えなければ `sess.pending` = メモリにため「📁 保存を許可」を出して録画ページを前面へ。押す (または停止) で許可 → `rec.attach(openFile())` でためた分から書き出す。最後まで許可なし → 停止時に `bufferParts()` を Blob にして `<a download>` (ブラウザのダウンロード)。なお `beforeunload` 等の終了ハンドラはなく、`FileSystemWritableFileStream` は `close()` まで確定しないため、録画中に録画画面タブを閉じると録画中のファイルは失われる (確定済みファイルは残る)
  - 分割 `split()`: 新しいファイルを先に作り `rec.split(file)` (次のキーフレームで切替、`OVERLAP_MS = 10000` により前ファイル末尾約 10 秒を新ファイル先頭に重複保存) → 前のファイルを close。自動分割は tick で経過時間を見る (setTimeout は使わない)。手動分割・自動分割とも 10 秒オーバーラップ適用 (2026-12-10 実装、Node ユニットテスト 3 ケース PASS)
  - 自動録画: tick (50ms、Worker) で音量 (AnalyserNode) と画面の変化量 (合成キャンバス・各フレームを 96x54 に縮小して比較、250ms ごと) を判定。armed で「音あり」or「動きあり」→ `beginRecording(true)`、録画中に無音かつ静止 30 秒 → `stopRecording(true)` → 自動開始チェックを ON にして再待機 (2026-12-03〜。手動 ■ では OFF)。開始判定は 2026-12-04 から音・動きの合算カウント `runActive` (下記)
  - 🤖 マイク (2026-12-18 ユーザー要望「自分のマイクの声が録音されない」): 従来は getDisplayMedia (systemAudio) / tabCapture の音声のみでマイク未取得。当初 `#mic` チェックで追加 → 同日指示「マイクのチェック不要。常時マイクを拾え」で常時取得に変更 (チェック・localStorage 記憶は廃止)
    - `micReady` = ページ読込直後に `openMic()`: `getUserMedia({audio:true})` (既定の制約) を `mic` に保持、`mctx` の AnalyserNode (`#micMeter`) と `master` へ接続 (音量グラフ・自動開始/停止の判定に入る) → `sourcesChanged()`。失敗時は `#micBox.off` (取り消し線) + ログ警告で画面の音声のみ。トラック `ended` でも同様 (録画中は合成を作り直さない)
    - `Mixer.create` は画面の音声トラック + マイクを AudioContext で混ぜる (`m.mic` を記録)。`ensureMixer` は `micReady` を最大 3 秒待ってから `mixer.mic !== mic` 等で作り直し判定 (開いた直後の右クリック録画でマイクが漏れないように)
    - 検証 (Edge 158、Playwright、`--use-fake-ui-for-media-stream`、試験は scratchpad): マイクの getUserMedia を 1kHz 発振 (gain 0.3) に差し替え、画面の音声は無音 → ログ「音声 2 本を合成、マイク含む」、録音 5 秒 mean -13.5 dB・950〜1050Hz 帯 -18.7 dB。マイク拒否 (NotAllowedError に差し替え) → 警告ログ・取り消し線・「音声 1 本」で録画継続、mean -91.0 dB (画面の無音のみ)。`--use-fake-device-for-media-stream` では画面側もビープ音になりマイクの寄与を判別できない (メーター最大 86〜87% の確認のみ)。スクショで録画中の配置崩れなし
    - 未確認: 実マイク、実 Chrome、開いた直後の右クリック録画 (`#record=`) でのマイク混合、スピーカーのシステム音をマイクが拾った場合の二重録音 (エコーキャンセルの効き)
  - 右クリック `recordTab(tabId)`: 同じタブが一覧で共有中ならそれを使い、なければ `captureTab` (tabCapture + getUserMedia、元タブが消音になるので AudioContext で再生。再生できないときはログで案内) で追加し、一覧の全画面で録画開始。録画中・保存中は無視
- 検証 (2026-12-01、Edge 158、`scratchpad/pw/v2/all.cjs` `two.cjs`、試験音 gain 0.02 のため試験中は音声しきい値 10%):
  - 右クリック Record (裏タブ) → 6 秒 → 分割 → 5 秒 → 停止: 2 ファイル (62 / 57 フレーム ≒ 10fps)、ffmpeg エラーなし
  - × は idle で押せて一覧 0 件に。録画中に 2 画面の片方を × → 黒になり録画継続 (2544x714、91 フレーム、440Hz −38.0 dB / 880Hz −44.6 dB の両方入り)
  - 自動開始: 無音・静止で待機 → 音で「音声検知: 先頭 10.1 秒分のバッファから」→ 15.1 秒のファイル (`_0013` 付き)
  - 自動開始 → 自動終了 → 再待機 → 再開始 (`scratchpad/pw/v2/auto.cjs`、静止ページ + 音の ON/OFF): 音 ON で「音声検知: 先頭 3.9 秒分」→ 音 OFF から約 31 秒後に自動で保存・停止 →「自動録画: 待機中」→ 15 秒後に音 ON で「先頭 12.0 秒分」から再開始 (`_0014` 付き)。手動停止で「自動録画: 解除」
  - 保存フォルダなし → 「📁 保存を許可」表示 → 停止でフォルダ選択キャンセル → ダウンロードで保存 (104481 bytes、エラーなし)
  - 未確認: 実 Chrome での右クリック実操作、本当に非表示のタブでの fps (Playwright はタブを visible と報告する)、合成時の初回フレームサイズ (getDisplayMedia のタブで 1280x720 → 実際 1272x674 になる場合あり。枠に縮小して描く)

- 🤖 動作確認 (2026-12-07 ユーザー指示「動作を確認せよ」、Edge): `ext_test.cjs` (FAKE、ROUNDS=2) と `content_test.cjs` (A〜D) は ALL OK。出力 webm は `duration=N/A` (Duration なし) を再確認
  - 追加検証 `scratchpad/verify.cjs` (`--allowlisted-extension-id`、SW から `recordTab(tab)`):
    - 不具合 (修正済み): 待機中 (armed) に右クリック録画が失敗 (存在しない tabId) → `state=idle`・`rec=null` だが「自動開始」チェックは ON のまま (待機に戻らない)。原因: `run()` の catch が `starting` → idle のみで `autoStart` を同期しない
      - 修正 (ユーザー選択 a): `run()` の catch で `starting` → idle にした後、`autoStart` が ON なら `arm()` で待機へ戻す (画面がなければ `arm()` がチェックを外す)。検証: verify.cjs → `state=armed`・`rec` あり・ログ「自動録画: 待機に戻ります」、`ext_test.cjs` ALL OK
    - 右クリック経路 (録画ページは背面で作成、録画ページへの操作なし): `mctx` / `playCtx` とも running、音声 52%、静止画面でも無音・静止カウント 0 のまま 41 秒録画継続 (自動停止の誤動作なし)、1272x762・813369 bytes。Playwright は背面タブも visible と報告するため実環境の背面・自動再生制限は未確認
    - 試験側の落とし穴: `--use-fake-ui-for-media-stream` 付きでは tabCapture の `getUserMedia` が `NotFoundError: Requested device not found`。SW の `chrome.tabs.query({url})` は tabs 権限なしで他サイトのタブを返さない (`{active:true, lastFocusedWindow:true}` で取得)

- 🤖 作業ツリー巻き戻り (2026-12-02): recorder.js 等が 09:39 に 4657e6d の内容へ戻っていた (原因不明)。書き直し版は未コミットだったため、会話記録 jsonl の Write/Edit/Bash を再生して復元。確認は `git diff --stat 4657e6d -- .` と `grep WebmCutter recorder.js`。書き直し版は e7f0f7ec (2026-12-04) でコミット済み。旧版の最終コミットは 4657e6d7 (2026-11-17、`ChromeExt/ChromeRecorder/`)、`webmtrim.js` と 11-27〜12-01 の旧版の変更は git になし。scratchpad の `pw/v2/*.cjs` (all / two / two_ui / auto / autoflag) は元のセッション (2a8e07ba…) の scratchpad に存在 (2026-12-09 確認)。別セッションからは見えないため、常設の試験は `scripts/ext_test.cjs` `scripts/content_test.cjs`

- 🤖 照合・修正 (2026-12-04、ユーザー指示「ck」→ 選択 c): 未使用の `body.compact` CSS (365c298e で追加、付与する処理なし) を削除。古いコメント (グラフの横線 -30/-10 dB、videoKeyFrameIntervalDuration =「Chromium の拡張」) を修正。README の環境要件に書き直し版の API を追記 (MediaStreamTrackProcessor / Generator = Chrome 94・実験的、`showDirectoryPicker` = Chrome / Edge 86・Firefox / Safari 非対応、`videoKeyFrameIntervalDuration` = W3C 仕様・Chrome の対応版は未確認)。`stopRecording` の例外で stopping のまま残る不具合を修正
  - 検証 `scripts/ext_test.cjs` (Edge、FAKE、ROUNDS=2): 各回 ⏺ → 分割 → ■ で 2 ファイル、2 回目はフォルダ選択なし、停止中の例外 (`rec.stop` を差し替え) → idle・⏺ 有効・■ 無効・ログにエラー → ALL OK。出力 4 ファイル vp9 1280x720 + opus、40〜53 フレーム・音声 4.07〜5.13 秒。1 ファイル目 (分割前) のみ ffmpeg `-f null` で `non monotonically increasing dts ... stream 0: 36 >= 36` (stream 0 = opus) 1 件 → 下記 content_test で原因確認 (ファイル内のタイムスタンプ重複ではない)
- 🤖 録画内容の検証 (2026-12-04 ユーザー指示「録画内容を ck、自動開始でキューを含めた動画が保存されていることを検証」): `scripts/content_test.cjs` (Edge)。録画ページ内で合成ソース (320x180 canvas: 上部 16 ブロック = 経過時間 10ms 単位、中央の白四角 = 音 ON 中。440Hz gain 0.1 を MediaStreamDestination へ、スピーカーには出さない) を `addSource()` で注入、動きしきい値 100% (音だけで判定)。ffmpeg は検証 (解析) のみに使用し、拡張本体は使わない
  - A 手動録画 + 分割 (連続音): 2 ファイルとも映像の時刻が単調 (最大間隔 120〜140ms、10fps)、音声の途切れなし、音声 ≒ 映像の長さ (差 0.1 秒)、つなぎ目の映像時刻差 120ms (1 フレーム程度)
  - B 自動開始: 無音で 16 秒待機 → 音 ON → 約 1 秒で「音声検知: 先頭 11.4 秒分」→ 保存ファイルの先頭フレームは音 ON の 10.9 秒前 (待機中のバッファを含む)。ファイル内の音 ON 位置: 映像の四角 11.065 秒 / 音声 10.943 秒、音 OFF: 18.056 / 17.952 秒 (映像が約 0.1 秒遅い = 合成の 10fps サンプリング 1 フレーム分)。映像 19.90 秒・音声 19.98 秒、ffmpeg エラーなし → ALL OK
  - ffmpeg の `non monotonically increasing dts ... 26 >= 26` は出力側 (rawvideo / null) の時間基準への丸め: ファイル内の映像パケットに重複なし (例 2617 / 2631ms の 14ms 間隔の 2 フレーム)。録画データの問題ではない
  - 不具合 (修正済み): 「音あり」判定 (`hasSound`) は無音 30 秒で解除されるため、音が止まって 30 秒以内に自動開始を ON にすると、待機に入った瞬間に録画が始まっていた (バッファなし、ログは「音声検知」のみ)。2026-12-04 ユーザー指示「自動開始のときは実際に変化が発生時からのキュー部分を含めて録画」→ `arm()` で `hasSound = hasMotion = false; runAbove = mAbove = 0` (待機中に新たに 1 秒続いた音・動きで開始)
  - 修正後の検証 (content_test.cjs、ALL OK): B = A の音を止めた直後に待機 → 15 秒間 armed のまま → 音 ON → 1.0 秒で「先頭 11.2 秒分」→ ファイル先頭は音 ON の 10.8 秒前、音 ON 位置 映像 10.809 / 音声 10.820 秒。C = 音が鳴っている最中に待機 → 1.02 秒後に検知、ファイル先頭 tc 41520ms ≒ 待機開始 41448ms (取れる最も古い位置)、先頭から音あり
  - 🤖 合算カウントとレベル表示 (2026-12-04 ユーザー指示「音声と画面両方のレベルを表示。どちらかのレベルが閾値をこえてからカウント開始」): tick ごとに `sOn = lv >= soundLv`、`vOn = change >= changeLv`。`runActive` = (sOn || vOn) の連続 tick 数 (どちらも下回ると 0)、0 → 1 のとき `actCause` (音声 / 画面の動き)。armed で `runActive >= ON_TICKS` (1 秒) → `beginRecording(true)`、ログは `${actCause}検知`。`hasSound` / `hasMotion` はグラフの太線用に残す (開始判定には使わない)。`renderLevels()` (100ms ごと) が `#curSound` `#curChange` (しきい値以上は class `over` = 太字) と `#count` (armed:「開始まで x / 1 秒 (きっかけから)」、録画中かつ自動停止 ON:「無音・静止 n / 30 秒で停止」) を更新。グラフ右上の変化量 % の描画は削除 (表示を移動)
    - 検証 content_test.cjs D (ALL OK): 動きしきい値 12%、音 ON → 0.3 秒後に画面の動き ON (左右の乱数ブロック、変化量 ≒ 24〜34%) → 0.6 秒で音 OFF → 音 ON から 1.01〜1.03 秒で開始 (音だけ・動きだけでは 1 秒続かない)。表示: 音 ON 0.2 秒後「音声 62% (太字)・開始まで 0.1 / 1 秒 (音声から)」、音 OFF 後「画面 33.8% (太字)・開始まで 0.7 / 1 秒 (音声から)」、ログ「音声検知: 先頭 10.4 秒分」、ファイル先頭は音 ON の 9.9 秒前。録画中「無音・静止 0 / 30 秒」→ 動き OFF の約 0.5 秒後からカウント (黒への切替で変化量が残るため) → 3 秒後「2 / 30 秒」。ext_test.cjs も ALL OK。画面の見た目 (スクリーンショット) は未確認
    - 合成ソースの時刻ブロックだけで変化量が最大 11.1% (試験映像の特性)。実画面での動きしきい値の妥当性は未確認
  - 残る点: C のように検知が待機開始から約 1 秒以内だと、最初の dataavailable (1 秒ごと) が未到着で `span()` = 0 → ログは「音声検知」のみで「先頭 … 秒分」が出ない (ファイルは待機開始から入っている)

- 🤖 HEAD 365c298 (2026-12-02) の「ポップアップ版」(365x248 の小窓 `?compact=1`・`streamId` で表示中タブを既定追加) は e7f0f7e (2026-12-04) の書き直し版コミットで置換。残っていた `body.compact` CSS も 2026-12-04 に削除

- 🤖 自動開始チェックの連動 (2026-12-03 ユーザー指示): `stopRecording(rearm)` で自動停止 (rearm=true) なら `#autoStart` を ON にして `arm()`、手動停止なら OFF。検証 `scratchpad/pw/v2/autoflag.cjs` (自動開始 OFF で手動 ⏺ → 無音 30 秒で停止 → 自動開始=true・待機中 → 音で再開 → ■ で false)

- 🤖 code check・UI・性能 (2026-12-18 ユーザー指示「code check、UI をスタイルよくコンパクトに、パフォーマンスが低い部分があれば改善」)。計測・試験は Edge 158 + Playwright、試験スクリプトはセッションの scratchpad (`mic/*.cjs`。別セッションからは見えない)
  - 計測方法: CDP `Performance.getMetrics` の差分 (10 秒)、関数の前後で `performance.now()` を取る包み、`FileSystemWritableFileStream.prototype.write` の回数。条件: `--use-fake-ui-for-media-stream` + `--use-fake-device-for-media-stream` (画面 = 1920x1080 I420 の試験映像 1 つ + マイク)、10 fps
  - 変更前の負荷 (ScriptDuration): 停止中 289〜403 ms/秒、録画中 430〜487 ms/秒。内訳: `Mixer.draw` 193〜242 ms/秒 (1 回 19〜24ms、うち `drawImage(VideoFrame → OffscreenCanvas)` 14〜18ms)、`frameDiff` 64〜82 ms/秒 (1 回 8〜10ms × 毎秒 8 回)、`drawLevel` 19〜24 ms/秒、ファイル書き込み 毎秒 16〜26 回
  - 変更後 (最終版): 停止中 23 ms/秒、録画中 20 ms/秒、`document.hidden` を真にした場合 11 ms/秒、ファイル書き込み 毎秒 0.9 回 (各 1 回計測)。途中の版 (元のフレームをそのまま渡す。下記の不具合で不採用) は 停止中 13〜16 / 録画中 14〜18 / hidden 4〜5 ms/秒
  - 変更内容 ([recorder.js](../../../recorder.js)):
    - `Mixer.soloFrame()` / `grab()` / `draw()`: 画面が 1 つで大きさが枠と同じなら、キャンバスに描かない (`mixer.direct`)。新しいフレームが来たときだけ画素を自前のバッファへ `copyTo` し、毎回 `new VideoFrame(バッファ, {format, layout, …, timestamp})` を渡す。画面が複数・大きさが違う・削除済み (黒) は従来どおり `paint()` でキャンバスに描く。画素を読めない例外が 3 回続いたら `noDirect` でキャンバスへ戻す
    - 作り方の比較 (1920x1080 I420、10 fps で 5〜6 秒。`alt.cjs` / `alt2.cjs` / `static.cjs`)。採用 = 全部バッファから作る
      - 動く画面: 元のフレームを時刻だけ変えて渡す 55 枚 → 55 枚・0.05ms/枚 / キャンバス 49 → 49・14ms/枚 / バッファ 56 → 56・2.3ms/枚 (キーフレームはどれも 3)
      - 静止画面 (同じフレームが続く): 元のフレームを時刻だけ変えて渡す 48 枚 → 11 枚・キーフレーム 1。バッファから作ったフレーム 1 枚の複製でも 58 → 11。キャンバスに 1 回描いて毎回 `new VideoFrame(canvas)` は 47 枚・キーフレーム 3、毎回バッファから作ると 47 枚 (1.95ms/枚)。捨てられるとキーフレームが来ず、書き出し開始・分割が止まる (再現: 実画面を追加して `sources[0].reader.cancel()` で静止を作る `static3.cjs` → 分割が 25 秒たっても終わらず 1 ファイル目が空)
      - 混在: 元のフレーム 3 枚 / キャンバス 3 枚 を交互 = 40 → 33 枚・キーフレーム 12・最大間隔 524ms。バッファ / キャンバス 交互 = 52 → 32・キーフレーム 11。元のフレーム / バッファ 交互 = 49 → 49・キーフレーム 3 (最大間隔 807ms)。「動くときは元のフレーム・静止時はキャンバス」の版は content_test B が最大間隔 510ms で不合格
      - `canvas.captureStream()` のフレームは複製を渡し続けても捨てられない (63 枚/6 秒)。`--use-fake-device-for-media-stream` の画面は常に動く。どちらも静止画面の試験にならない
      - 最終版の確認 (`static3.cjs`): 静止 8 秒で 81 枚・最大間隔 0.19 秒・キーフレーム 0 / 2.1 / 4.2 / 6.2 秒、分割 3.3 秒
    - 変化量の計算を Worker ([framediff.js](../../../framediff.js)) へ: `requestDiff(id, make)` が VideoFrame (画面は `s.frame.clone()`、合成は `new VideoFrame(mixer.canvas)`) を転送、結果 `{id, frac}` で `s.change` / `change` を更新。`mixer.direct` の間は合成 ("all") を調べず、その画面の結果を全体の変化量にする。計算内容は従来と同じ (96x54、RGB 差の合計 > 48 の画素の割合)。比較した別案 (いずれも 1 回 14〜26ms で採用せず): GPU キャンバス、`createImageBitmap` の縮小、smoothing off
    - `openFile()`: `write()` を同じ処理内でまとめて 1 回の `w.write(new Blob(parts))` に (`queueMicrotask`)。`close()` は残りを書いてから閉じる
    - `drawLevel()`: 色は配色変更時 (`matchMedia` の change)、キャンバスの大きさは `ResizeObserver` で変わったときだけ読み直す。棒は `width` ではなく `transform: scaleX()`。棒・グラフ・数値の更新は `!document.hidden` のときだけ (判定・録画・タブ名は続ける)
    - `log()`: `el.append()` で追記、1000 件で古い順に削除
    - `ensureMixer()`: マイクの取得待ち (最大 3 秒) は最初の 1 回だけ (`micWaited`)。content_test (Playwright ではマイクが即拒否または未応答) の C で開始が 3 秒遅れて不合格になっていた
    - `Recording.stop()`: 分割の切り替え待ち中 (`splitPending`) なら先に `cancelCut()`。静止画面の不具合を再現した際、停止時の最後のデータで新ファイルへ切り替わり、閉じかけのファイルへ書いて `TypeError: Cannot write to a closing writable stream` になるのを確認したため
  - code check で見つけた既存の不具合: 同じ画面を 2 回追加すると両方の映像が止まる (同じ「画面全体」を 2 回共有 → 各画面の `s.frame` が 3 秒間 1 枚のまま。HEAD 43c60a4 のコードでも同じ、fake デバイスでも実画面でも同じ。別々のタブ 2 つ (tabCapture) では 3 秒に 31 枚ずつ更新され、1984x842・65 枚/約 6 秒で録画できる)。原因は未特定 (キャプチャのバッファを 2 つの読み取りで持ち合う可能性は推測)。対処: 「+ 画面を追加」で映像トラックの `label` (例 `screen:0:0`) が追加済みの画面と同じなら追加しない (`dup.cjs`: 2 回目は追加されず、1 つ目は 3 秒に 31 枚で更新継続)
  - UI ([recorder.html](../../../recorder.html)): 保存フォルダの行をなくし、操作バー右端のボタン `#chdir` (📁 + `#dir`) に。余白・文字・ボタンを詰めた (本文 13px、パネル余白 8x12px、角丸 12px、幅 880px、ログ 7.5em で `resize: vertical`)。操作バーは `position: sticky`。プレビューは `max-height: 42vh` で縦横比のまま中央。`color-scheme: light dark`。id・並び順 (fps → 分割 → 自動開始 → 自動停止 → ⏺ → ■ → 状態) は従来どおり。スクショで 待機なし・録画中・幅 520px・ダーク を確認、録画中の画面が 900x700 に収まる
  - 試験の更新: [content_test.cjs](scripts/content_test.cjs) A のつなぎ目 = 重複 0〜12.5 秒に (2026-12-10 の重複保存に未対応で「-6160 ms」の NG になっていた)。[ext_test.cjs](scripts/ext_test.cjs) 開始後に `sess.pending` なら ⏺ を押して許可 (開始に 5 秒以上かかると transient activation が切れて「📁 保存を許可」待ちになり、次のクリックが分割ではなく許可になる。変更前後とも「+ 画面を追加」〜「合成」に 1.0〜3.1 秒、追加まで 0.8〜4.1 秒 = PC の負荷と最初のフレーム待ち)。D の画面の変化しきい値 12% → 18% (時刻ブロックだけで 12.5〜13.9% になる瞬間があり、音より先に「画面の動き」がきっかけになって 3 回中 1 回不合格。40 秒の計測で 12% 以上は変更前のコード 1 回・変更後 3 回、平均 5%)
  - 試験の落とし穴: `--use-fake-ui-for-media-stream` は同じ画面全体を毎回選ぶため、「+ 画面を追加」を 2 回押す複数画面の試験はできない (上記の停止)。複数画面は `--allowlisted-extension-id=<id>` + 別々のタブを `captureTab()` で追加 (tabId は SW の `chrome.tabs.query({active:true, lastFocusedWindow:true})`)。`--use-fake-device-for-media-stream` の画面は常に動く試験映像 (静止の試験にならない)。grep が 120 秒かかるほど PC が高負荷 (CPU 100%、空き 2.8 GB、主にユーザーの Chrome) の時間帯があり、時間に依存する試験は不安定
  - 最終版の試験結果 (2026-12-18 16:45〜16:51): content_test A〜D ALL OK (最大間隔 120〜140ms)、ext_test FAKE ALL OK (分割後 41〜42 枚 + 92 枚、キーフレーム約 2 秒ごと)、別々のタブ 2 つ ALL OK、マイク 1kHz -13.5 dB / 1kHz 帯 -18.7 dB、同じ画面の 2 回目は追加されず
  - 未対応・未確認: 複数画面のキャンバス合成はページ側のまま (2 画面 1920x1080 で `Mixer.draw` 1 回 47ms = 毎秒 480ms、変更前の計測)。実 Chrome・実マイク・本当に裏のタブでの動作

## 旧版 (〜2026-12-01)
- `manifest.json`: Manifest V3。権限 `contextMenus` のみ (2026-11-27 追加。未使用だった `downloads` は 2026-11-09 に削除)
- `background.js`: アイコンのクリックで `recorder.html` をタブで開く (開いていればそのタブへ移動)
  - 🤖 右クリックメニュー「Record」(左に平面の赤丸 = 拡張アイコン)(2026-11-27、contexts `all`、権限 `contextMenus` `activeTab` `tabCapture`): ユーザー指示「メニュー選択時に開いていた Web ページを選択」で右クリックしたタブを録画。`recordTab(tab)` → 録画ページ新規は `recorder.html#record=<tabId>` を対象タブの隣に非アクティブで作成、既存は `sendMessage({cmd:"record", tabId})`。ページ側 `autoRecord(tabId)` → `#start` click → `captureTab()`: `chrome.tabCapture.getMediaStreamId({targetTabId})` → `getUserMedia({video:{mandatory:{chromeMediaSource:"tab", …, maxFrameRate, maxWidth/maxHeight = tabs.get の width/height × devicePixelRatio}}})`。タブ録画中は元タブが消音になるため AudioContext で再生。tabId なし (録画ページ自身) は従来の getDisplayMedia
    - 🤖 不具合修正 (2026-12-01 ユーザー報告「停止・録画ボタンとも無効」「録音できてない」、保存フォルダ Downloads\Rec に当日のファイルなし): (1) 停止後に一覧へ残った同じタブの共有があると `getMediaStreamId` が `Cannot capture a tab with an active stream.` (Edge で再現) → `captureTab` で `stream.tabId` を記録し、同じ tabId の source を `removeSource` + 300ms 待ってから再取得。(2) 右クリック起動はユーザー操作なしのため `requestPermission` を呼ばない: `dirIfGranted()` (queryPermission のみ) が null なら `startBuffered()` (MediaRecorder のチャンクを `r.buf` にため、`session.pending`)、`showPending()` でボタンを「📁 保存を許可」にして `chrome.tabs.update(active)`。`grantSave()` (⏺ または ■ のクリック内) で getDir → `bindWriter(r, w, dir, name, r.buf)`。pending 中は分割・自動分割なし。ボタンが両方無効のままになった実際の原因 (どの await で止まったか) はユーザーのログ未取得で未確定。実フォルダ試験 `scratchpad/pw/grant.cjs` (Edge 別プロファイル、フォルダ選択直後でも新しい録画タブでは queryPermission が granted でない → 保存を許可 → 13.32 秒・音声ありで保存)。検証 `scratchpad/pw/tab2.cjs` (2 回目 Record 成功)。再発 (画面を追加→録画で両ボタン無効、ログはソース追加 1 行・プレビュー「メディアを再生できません」、Edge 再現せず) → ⏺ の開始処理に段階名 `step` と 10 秒監視の警告ログ、`getDir` の許可確認前ログ、`buildComposite` の loadedmetadata 待ちを 3 秒上限 (未確定なら track の getSettings の width/height)。ユーザーの Chrome の録画ページは `orca computer get-app-state --app chrome` でツリーを読めばログを取得できる (クリック不要)。試験ページの発信音はスピーカーに出るため GainNode で 0.02 に下げる (2026-12-01 ユーザー指示「テスト音量下げて」)、`tab3.cjs` (未許可→許可: 7.74 秒・音声 mean -3.0 dB・ffmpeg エラーなし)
    - 落とし穴: maxWidth/maxHeight を固定値 (3840x2160) にすると録画がその大きさに拡大された → タブサイズに変更
    - 落とし穴: recorder.js のグローバル `history` (音声レベル配列) が `window.history` を隠す → `window.history.replaceState`
    - 検証 (Edge、`scratchpad/pw/tab.cjs`、SW から `recordTab(タブ)` を呼出): フラグなしは `Extension has not been invoked for the current page (see activeTab permission)` (右クリック操作を経ていないため)。`--allowlisted-extension-id=<id>` 付きで成功: 対象タブは visible のまま、webm 1272x714 + 音声 (テスト音 mean -3.0 dB)。実際の右クリック操作 (activeTab 付与) と Chrome では未確認
    - 🤖 メニュー名 (2026-11-27 ユーザー選択 a): 「🔴Record」→「Record」+ 拡張アイコン `icons/rec{16,32,48,128}.png` (平面の赤丸 #E53935、PowerShell System.Drawing で生成、manifest の icons と action.default_icon)。Edge の実右クリックメニューで項目左に赤丸表示をスクショ確認 (`scratchpad/pw/menu.cjs`)。OS マウスでのメニュー実クリックは別ウィンドウに当たり失敗 → 実クリック確認は未実施
    - `getDisplayMedia` に `displaySurface: "monitor"` (共有ダイアログが「画面全体」タブで開く、Edge スクショ確認。ダイアログ自体は省略不可)
- 🤖 `webmtrim.js` (未コミットのまま書き直しで削除、git になし): webm (ライブ形式) を要素単位で読み、映像キーフレーム位置で頭を切る `WebmTrimmer` (2026-11-27)
- `recorder.js`: 録画本体
  - 保存先は初回に `showDirectoryPicker({ id, mode: "readwrite", startIn: "downloads" })` で選んだフォルダ (サブフォルダは作らない。ユーザー指示)。ハンドルを IndexedDB (`chrome-recorder` / `kv` / `dir` → `{ dir }`) に保存。2 回目以降は `queryPermission` → 必要時 `requestPermission` のみでダイアログなし
  - フォルダ選択・許可のダイアログでクリックの効力 (transient activation) が切れて `getDisplayMedia` が `InvalidStateError` になった場合は、もう一度押すようログで案内 (この分岐は未検証)
  - 「変更」ボタンでフォルダを選び直す
  - `getDisplayMedia({ video: { frameRate }, audio: true, systemAudio: "include" })`
  - `MediaRecorder.start(1000)` で 1 秒ごとの `dataavailable` を `writable.write` で逐次書き込み (`writeChain` で順序保証)
  - 音声トラックが 0 なら警告をログ表示。映像トラックの `ended` (共有を停止) でも録画終了
  - ファイル名 `rec_yyyyMMdd_HHmmss.webm` (現地時刻)
  - 🤖 複数画面の同時録画 (2026-11-10 追加。ユーザー要望は「複数メディア」ではなく複数画面): 「+ 画面を追加」で `sources` に追加 → 録画開始時に `buildComposite()` が canvas (原寸横並び、`setInterval` で描画) + AudioContext ミックスを `captureStream(fps)` で 1 ストリーム化。`sources` が空なら従来の `getDisplayMedia`。全ソースのトラックが `ended` になると録画終了。停止後もソースは解放しない (2026-11-10 ユーザー要望「録画停止しても対象画面を閉じない」)。1 画面録画のストリームも停止後 `registerSource()` で一覧へ移して維持
  - 🤖 落とし穴: 映像サイズ確定前に canvas を仮サイズで録画を始めると、webm の解像度が仮サイズ (1280x720) に固定された → `loadedmetadata` を待ってから canvas サイズを決めて解消
  - 🤖 プレビュー (2026-11-10): 画面の追加・削除のたびに `refreshPreview()` が合成 canvas (`comp`) を作り直して `#preview` に表示。録画開始時はこの canvas の映像トラック + 音声ミックスを録画
  - 🤖 落とし穴: canvas の width/height は同じ値を代入してもクリアされる。録画開始時に無条件で代入した版は先頭付近に約 1.1 秒のフレーム欠落 (30 フレーム/5 秒) → 値が変わるときだけ代入して 51-52 フレーム/5 秒、最大間隔 0.16 秒 (欠落と代入の因果は未確認、修正後 2 回とも再発なし)
  - 🤖 UI (2026-11-10 ユーザー指示): fps は「録画開始」の行 (録画中は disabled)。Audio チェックと複数画面枠の説明文 (legend) は「不要」の指示で削除 (`withAudio()` は常に true)。ログ `#log` は最下部、高さ 12em + `overflow-y: auto`、追記時に最下行へスクロール
  - 🤖 録画開始・停止ボタン: U+23FA BLACK CIRCLE FOR RECORD / U+23F9 BLACK SQUARE FOR STOP に U+FE0E (文字表示) を付け、CSS で録画を赤 (`#start:not(:disabled)`)。比較 (Edge 157 / Chrome 157、Windows 11): FE0F 付きの絵文字表示は青い枠の丸・四角、🔴 (LARGE RED CIRCLE) は立体の赤玉、FE0E + CSS と SVG はほぼ同じ見た目。title・aria-label に名前、id は `#start` / `#stop`
  - 🤖 音声の警告 (2026-11-10): Audio ON で音声トラックなしの場合、画面追加時と録画開始時に警告。`getSettings().displaySurface === "window"` なら画面全体での共有を案内。実例: ユーザーのウィンドウ共有 (Windows) で audio=0。「ウィンドウ共有では音声不可」は根拠なし: Chrome 公式 (screen-sharing-controls) は `systemAudio: "exclude"` の例で「audio alongside tabs and windows」を提示、MDN は `windowAudio` (exclude/window/system) を記載。対応バージョン・`windowAudio` の要否は未確認
  - 🤖 停止・分割 (2026-11-11 ユーザー指示「停止は押したらすぐ反応」「録画中の録画ボタンはここまでを保存し新しいファイルで録画」): 1 ファイル = `startSegment()` (MediaRecorder + writable、`r.saved` で保存完了)。`requestStop()` は即ボタン無効化・「保存中…」→ 保存後に共有の後始末。録画中の ⏺ は `splitSegment()`: 新ファイルの録画を先に開始してから旧 recorder を stop。ファイル名重複は `_2`… を付与、0 バイトは削除
  - 🤖 検証 (2026-11-11、Edge + FAKE、close を 2 秒遅延させて保存の遅さを再現): 停止直後 stop=無効・status「保存中…」、保存後に録画可。分割 3 ファイル (複数画面 3840x1080 各 4.3-4.7 秒、合計 13.3 秒 / 実時間約 14 秒)。分割直後 1 秒以内の再押下で 0 バイトのファイルができた → 削除処理を追加 (0 バイトになる理由は未確認)
  - 🤖 自動ローテーション・設定記憶 (2026-11-11 ユーザー指示): `#rotate` (分固定) および `#fps` を localStorage (`chrome-recorder.rotate`, `chrome-recorder.fps`) に記憶し再読み込み時に復元
  - 🤖 音声レベル (2026-11-11、ユーザー要望): `attachMeter()` が各ソースを `AnalyserNode` (行メーター) と master `AnalyserNode` (推移グラフ `#level`、50ms × 600 点) へ接続、destination 非接続。RMS → dBFS (-60..0)。グラフはプレビュー画面の上に配置、高さ 32px (表示は上記「グラフの表示」参照)
  - 🤖 音声での自動録画 (2026-11-11 ユーザー指示 c5 +「自動開始/終了のチェックボックス」): `#autoStart` で `arm()` (合成ストリームを `startPre()` の MediaRecorder でメモリ録画、10 秒ごとに作り直して古い分を捨てる。立ち上がり候補 `runAbove>0` の間は作り直さない)。`hasSound` (判定しきい値 `soundLv` 以上が 1 秒連続で true、未満が 30 秒連続で false) になると `beginArmed()` がバッファをファイル先頭にして `bindWriter()` で続きを書き込む。自動開始時の保存ファイル名には開始からの経過分秒 (`_mmss`) を付与 (例: `rec_20261111_195500_0002.webm`)。`#autoStop`: 録画中の連続無音 (`session.quiet`) が 30 秒で `requestStop(true)` → 自動開始が ON なら再待機。手動停止で自動開始を解除。⏺ を待機中に押すとバッファを引き継いで手動開始
  - 🤖 検証 (Edge、合成 440Hz 音源を `registerSource` で注入、`scratchpad/pw/autock.cjs`): 無音 12 秒待機 → 音 ON で約 3 秒後に録画開始 (先頭 4 秒分のバッファ)、出力 webm は先頭 2.7 秒が無音で音の立ち上がりを含む (silencedetect)。音 OFF 30 秒で保存し待機へ復帰、2 回目も検知、手動停止で自動開始解除。自動終了 OFF では無音 34 秒でも録画継続。実共有音声・しきい値 -45 dBFS の妥当性は未確認
  - 🤖 グラフの表示としきい値調整 (2026-11-12 時点): 音量=緑 (`--audio`)・変化量=青 (`--video`) の折れ線 (各 1.5px、30 秒)。しきい値は同色の細い実線 (破線にしない: ユーザー指示)、「音あり」「動きあり」判定中はしきい値線に重なる同色の太線。音声しきい値はグラフ上の上下ドラッグでも変更でき、入力欄と同期。初期値は音声 25% (= -45 dBFS)・動き 2%。旧記述の「赤線・棒グラフ」は廃止
  - 🤖 ボタン状態の区別 (2026-11-11 ユーザー指摘): `setRecordingUI()` が録画中に開始ボタンを「分割」(class split、枠線) に切替、`#stop` は押せるとき赤塗り・押せないとき枠線のみ。スクリーンショット (Edge) で待機・録画中・保存中の 3 状態を確認
  - 🤖 タブタイトル (2026-11-12 ユーザー指示): ●/◯ を付けず `${text} | Chrome Rec` (待機中 / REC mm:ss / 保存中…)、通常は `Chrome Rec`。ページ内の見出し (CHROME RECORDER / Desktop Recorder) と「音声レベル」の見出しは削除。ファビコンは停止後に元へ戻らないとの指摘あり、原因未確定 (古いキャッシュ、または画面共有中に Chrome 自身がタブを赤丸表示する挙動=拡張から変更不可の可能性。実タブでは未確認)。対応案 (専用アイコン / 赤丸廃止 / 灰色アイコン) はユーザー未決
  - 🤖 ファビコン: 2026-11-11 ユーザー指示で「録画中のみ赤丸」に変更 (待機・保存中は既定)。録画中以外は `link[rel=icon] href="data:,"` で既定に戻す (link を消すだけでは前のアイコンが残る可能性があるため。ブラウザ実画面での確認は未実施)。経緯: タブのタイトル・ファビコン (2026-11-11 ユーザー要望「録画中/待機状態も」): `setTabRec(text, wait)` が `document.title` と `link[rel=icon]` (canvas 生成の赤丸=録画 / 赤い輪=待機) を切替。`setStatus` / `requestStop` / `arm` / `disarm` から呼ぶ。Edge で待機→録画→保存中→復帰を確認 (`scratchpad/pw/titleck2.cjs`)
  - 🤖 1 画面録画 (画面を追加せずに ⏺) の最中も、`renderSources()` が録画中のストリームを仮の行 (×は無効、停止後に同名 screenN で登録) として一覧に出す (2026-11-11 ユーザー指摘「録画中に未追加と表示はおかしい」)。Edge で確認 (`scratchpad/pw/one.cjs`)
  - 🤖 1 画面録画 (画面を追加せずに ⏺) の音声レベル (2026-11-11 e9): 録画中のストリームを `tempSrc` (録画中のみ) として `attachMeter` し、行メーター・グラフ・自動終了 (無音 30 秒) を有効化。停止時に `detachMeter` → `registerSource` で一覧へ移す。Edge で確認 (`scratchpad/pw/one2.cjs`: メーター・グラフ表示、無音 30 秒で自動停止・保存・共有維持)。実音声での確認は未実施
  - 🤖 画面の変化量 (2026-11-12 ユーザー指示「音声は赤の折れ線、画像は黒の折れ線、変化を % 表示」): `sampleChange()` が録画対象の映像 (`comp.canvas`、1 画面録画は `#preview`) を 96x54 に縮小し、250ms ごとに前回と比べて RGB 差の合計 > 48 の画素の割合を算出 → `chHist` (600 点) を折れ線で描画 (色は後に緑=音量・青=変化量へ変更、下記「色の統一」)。音声なしの画面でも `attachMeter` がループとグラフを動かすが、音声判定 (自動開始・終了) は `master` がある場合のみ。検証 (Edge、合成映像: 静止 → 約 1/4 が動く → 全面変化): 約 3% → 37% → 100%、`scratchpad/pw/chg.cjs`。実画面でのしきい値 (48) の妥当性は未確認
  - 🤖 画面の動き判定と自動開始・終了への組込み (2026-11-12 g3): `CHANGE_TH` (0.02) 以上が `MOTION_ON` (4 サンプル=1 秒) 連続で `hasMotion`、未満が `MOTION_OFF` (120 サンプル=30 秒) 連続で解除。`arm()` は画面があれば可 (音声なしでも)。自動開始は `hasSound || hasMotion`、自動終了は `session.quiet` (音量 < しきい値 かつ 変化 < CHANGE_TH の連続 tick) が 30 秒。`rotatePre` は動き候補中も作り直さない。グラフは変化量を平方根スケールで描画。検証 (Edge、合成映像・音声、`scratchpad/pw/motion.cjs`): 無音・静止で待機 → 映像が動くと約 4 秒後に録画開始 (ログ「画面の動き検知」、ファイル名 `_0004`)、静止 30 秒で保存・待機へ復帰、音だけでも録画開始。しきい値 2% の妥当性は実画面で未確認 (`CHANGE_TH` 固定は g4 で `changeLv` + 入力欄に置換済み)。`#autoStop` は初期 ON、`#autoStart` は初期 OFF。自動開始・終了の条件選択 (音のみ/動きのみ) と 30 秒の可変化はユーザーが不要と判断 (2026-11-12)
  - 🤖 しきい値の数値入力 (2026-11-12 g4): `#soundPct` (%、1〜100。soundLv×100、縦軸 0〜100% = -60〜0 dBFS。localStorage `chrome-recorder.soundLv` = 0..1。2026-11-12 ユーザー指示で dB 入力から % へ変更) と `#changePct` (%、0.1〜100、`chrome-recorder.changeLv`)。`setupLevelDrag` 内で `syncInputs` / `applyInputs`。検証 (Edge、`scratchpad/pw/thck.cjs`): 入力で判定の連続カウント (runAbove/runBelow) と動き判定が切り替わる、範囲外は戻る、再読み込みで保持
  - 🤖 色の統一 (2026-11-12 ユーザー指示): CSS 変数 `--audio` (深緑 #0b6b3a、ダーク #34d399) / `--video` (青 #1d4ed8、ダーク #60a5fa)。グラフ (`drawLevel`) と行のインジケータ (`.meters` の `.meter.a` / `.meter.v`) が使う。ソース毎の変化量は `sampleSources()` が `comp.vids` (映像 live のソースと同順) / `#preview` (1 画面録画) を `frameDiff()` で比較。検証 (Edge、合成 2 ソース、`scratchpad/pw/col.cjs`): 行ごとに緑・青のバー、音声なしは青のみ。スクリーンショット `ss_col.png`
  - 🤖 先頭バッファ (2026-11-27): 旧方式 (10 秒ごとに作り直し) は途切れ途切れの音の間に作り直して立ち上がりを捨てていた → 一時 2 本並行 (10 秒ずらし) で対処 → ユーザー指示「1 秒ごとに頭を切る」で 1 本 + 切り捨てに変更。`startPre()` は `MediaRecorder(stream, { videoKeyFrameIntervalDuration: 1000 })` を `start(1000)`、データ到着ごとに `webmtrim.js` の `WebmTrimmer.push()` → `trim(PRE_MS)` (末尾から PRE_MS 以上残す範囲で最も新しい映像キーフレームより前を捨てる)。`beginArmed()` は `p.chain` 内で `take()` (ヘッダー = EBML + Segment (長さ不定に書換) + Info + Tracks、以降の Cluster の Timecode から先頭 Cluster の時刻を引いて 0 起点に) → `bindWriter(..., external=true)` の put へ以降の出力を流す。停止時は `r.drain` (= p.chain) を待ってから close
    - 検証 (Edge、`scratchpad/pw/pre2.cjs`: 連続映像 320x180 (時刻コード + 動く帯) + 440Hz、動き判定は changeLv=2 で無効化): 断続音から検知まで 8.3 秒、「先頭 10.4 秒分のバッファ」。出力: ffmpeg エラーなし、先頭パケット 0.026 秒の映像キーフレーム、キーフレーム約 1.0〜1.1 秒ごと、映像 14.40 / 音声 14.30 秒、映像の時刻コード 24.92→39.20 秒 (逆行なし)、最初の音はファイル 2.69 秒 (= 音を鳴らした時刻 27.56 − 先頭フレーム 24.92 = 2.64 秒と一致)。Edge `<video>` duration 14.325 で最後まで再生。フレーム間隔の中央値 90ms、150ms 超が 7 回 (先頭ではなく途中に散在。切り捨てなしとの比較は未実施)。2026-11-27 ユーザー指示でキーフレーム間隔 = 頭を切る間隔を 2 秒に (`PRE_KEY_MS = 2000`)。検証 (`pre2.cjs` → pre3.webm): キーフレーム 0.006 / 2.007 / 4.115 / 6.221 / 8.304 / 10.310 / 12.314、ffmpeg エラーなし、「先頭 10.0 秒分」、最初の音 2.32 秒。録画開始後にキーフレーム間隔を変える手段はない: Edg/158 の MediaRecorder.prototype は stream mimeType state on* videoBitsPerSecond audioBitsPerSecond audioBitrateMode pause requestData resume start stop のみ (指定はコンストラクタのみ)。待機から開始した録画は停止・分割まで 2 秒間隔のまま、手動開始・分割後の新ファイル (`startSegment`) は既定間隔。キーフレーム間隔の比較 (Edge、1280x720 連続映像 10fps、30 秒同時録画、`scratchpad/seam/v2/kfsize.cjs`): 既定 = 0 / 10.13 / 20.23 秒・1,900,399 bytes、1000ms 指定 = 約 1.0〜1.1 秒ごと・1,776,367 bytes (小さくなった。画質は未比較)。既定の間隔の実測: 10fps で約 8.3〜10 秒、30fps で約 3.2 秒 (いずれも約 100 フレーム前後。仕様としての根拠は未確認)
  - 🤖 録画中ハイライト (2026-11-27 ユーザー指示): `recHist` (LEVEL_N、tick ごとに `session && !session.stopping`) を `drawLevel()` で連続区間ごとに `--rec-bg` (薄いオレンジ rgba(255,152,0,.18)、ダーク rgba(255,167,38,.22)) で塗る。検証 (Edge FAKE、`scratchpad/pw/hl.cjs`): 録画約 5 秒 = 99 tick、停止 4 秒後に帯が左へ移動 (最終 index 516/600)、スクショ `hl.png`
  - 🤖 1 クリックで getDisplayMedia は 1 回しか呼べない (transient activation) ため、ソースはボタンで 1 つずつ追加する設計

## 最低対応バージョン (Web 確認、2026-11-09。根拠 URL は README「参照」)
- 全体: Chromium 系 105 以上 (`systemAudio` が最も新しい)。Firefox / Safari は `showSaveFilePicker` 非対応
- `systemAudio`: Chrome 105 (公式) / `showSaveFilePicker`: Chrome・Edge 86 / Manifest V3: Chrome 88 / `MediaRecorder`: Chrome 49
- OS 別のシステム音: Windows・ChromeOS は画面全体の共有時に可、macOS は Chrome 141 + macOS 14.2 以上 (いずれも第三者情報)

## 検証手順 (Windows 11、Playwright)
スクリプト: [scripts/ext_test.cjs](scripts/ext_test.cjs)

🤖 2026-12-04 書き直し版向けに更新。

```
TEMP=<別ディレクトリ> TMP=<同> PW_PROFILE=<新しいプロファイル> PW_CORE=<playwright-core のパス> \
  node scripts/ext_test.cjs "<ブラウザ exe>" <ChromeRec ディレクトリ> <出力ディレクトリ> <FAKE|MANUAL>
```

- `PW_CORE` に playwright-core のパスを渡すか、通常の `require("playwright-core")` で解決できる場所で実行 (2026-12-04 は npx キャッシュ `%LOCALAPPDATA%\npm-cache\_npx\e41f203b7505f1fb\node_modules\playwright-core` 1.65.0 を使用)
- この PC は `%LOCALAPPDATA%\Temp` の ACL 異常で `browser.close()` が戻らないため、`TEMP`/`TMP` を `%LOCALAPPDATA%\pwtmp` などにする。`PW_PROFILE` 省略時は TEMP 下の固定名 (前回の IndexedDB が残る)
- 別タブで 440Hz のテスト音 (WebAudio、gain 0.02) をボタンのクリックで鳴らす (自動再生制限を外すフラグは付けない)
- フォルダ選択ダイアログは自動操作できないため、`addInitScript` で `showDirectoryPicker` を OPFS ルート (`navigator.storage.getDirectory()`) を返す関数に差し替え、録画後に OPFS から読み出して出力ディレクトリへ書く
- `ROUNDS` (既定 2) 回、ページを開き直して ⏺ → 4 秒 → ⏺ (分割) → 4 秒 → ■。各回 2 ファイル・ログにエラーなし、2 回目以降にフォルダ選択が呼ばれないこと (IndexedDB の記憶) を確認。最後に `rec.stop` を例外にして ■ → idle に戻ることを確認。結果は OK/NG 行と `ALL OK` / `FAILED`
- `MANUAL`: 共有ダイアログを人が操作 (「画面全体」+「システム音声も共有」)。最大 90 秒待機
- `FAKE`: `--use-fake-ui-for-media-stream` で共有ダイアログを省略
- 結果の確認は ffmpeg で行う:
  - `ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,sample_rate,channels -of compact <webm>`
  - `ffmpeg -i <webm> -map 0:a -af volumedetect -f null -` (無音なら約 -91 dB)
  - 440Hz 帯: `-af "highpass=f=400,lowpass=f=480,volumedetect"`

## 検証結果 (2026-11-09、RDP 環境、音声デバイスは「リモート オーディオ」のみ)
- Edge + `MANUAL`: 映像 vp9 1920x1080、音声 opus 48000Hz 1ch、mean_volume -21.9 dB / max -1.8 dB、440Hz 帯 -26.5 dB (テスト音を収録)
- Edge + `FAKE`: 音声トラックはあるが無音 (mean -91.0 dB)。システム音の確認には使えない
- 🤖 実録画 `rec_20261109_162655.webm`(ユーザー操作、ウィンドウ共有): 28:14、136,148,237 バイト(約 4.8 MB/分)、映像 vp9 982x722・16,338 フレーム(平均約 9.6fps、設定 10)、音声 opus 48000Hz 1ch・mean -22.6 dB / max 0.0 dB。途中欠落なし(先頭-末尾まで読み取り可)
- 🤖 保存フォルダ記憶 (Edge + `FAKE`、ROUNDS=2、選択フォルダへ直接保存版): 1 回目でフォルダ選択 1 回 → `rec_20261109_170350.webm` (407789 bytes)、再読み込み後の 2 回目は選択なしで `rec_20261109_170356.webm` (410807 bytes)。OPFS ルートは名前が空のため、画面のフォルダ表示も空になる。実フォルダ (OPFS 以外) での書き込み許可の確認、ブラウザ再起動後の挙動は未検証
- 🤖 複数画面の同時録画 (2026-11-10、Edge + FAKE、テストはページ内で `showDirectoryPicker` を OPFS に差し替え、`#addScreen` ×2 → `#start` 5 秒 → `#stop`): vp9 3840x1080 全 49 フレーム、opus 2ch。同日 `ext_test.cjs` (FAKE、ROUNDS=1) で従来モード 1920x1080 を確認
- `--auto-select-desktop-capture-source` は「画面全体」「Entire screen」「画面 1」「Screen 1」のいずれでも共有が始まらなかった (ログ空のまま待機)

## 落とし穴
- 🤖 1 秒ごとに MediaRecorder を作り直して後で結合する方式はつなぎ目で音声が欠ける (2026-11-27 実験、Edge、`scratchpad/seam/rec.cjs` `ana.cjs` `seg.cjs`): 映像 = フレーム番号の白黒ブロック (10fps)、音声 = 440Hz 連続音を 20 秒、1 本録画と同時に 1 秒ローテーション 2 方式 (停止→開始 / 開始→旧停止) で録り ffmpeg concat で結合。結果: 1 本録画の音声 20.04 秒に対し、両方式とも 1 本あたり音声 0.960 秒ちょうど・合計 19.20 秒 (つなぎ目ごとに約 40ms 欠落、重ねて録っても同じ)。つなぎ目 19 か所すべてで正弦波の不連続点 + 約 7ms の無音 (各ファイル先頭の無音。1 本録画でも先頭に 1 回)。映像はフレーム番号の欠番なし (つなぎ目で末尾フレームが次の先頭と同じ番号。100ms 未満の欠落は検出不可)。ffmpeg rawvideo 出力で dts 非単調の警告あり
  - 🤖 連続映像で再検証 (ユーザー指摘「サンプル画像は連続画像に」、`scratchpad/seam/v2/`): 320x180・30fps、上部に経過時間 (10ms 単位 12bit)、下部に一定速度の縦帯 + 色相変化を requestAnimationFrame で描画。映像: つなぎ目の時刻差 0〜40ms (= 1 フレーム間隔以内)、結合全体でも最大間隔 70ms (1 本録画と同じ)、映像の欠落なし。音声: 1 本 20.10 秒に対し両方式 19.20 秒、不連続点 15〜16 → 結論は同じ (音声のみ欠ける)
- 🤖 MediaRecorder の webm を単純にバイト連結 (Blob 連結相当) しても 1 本にならない (2026-11-27、1 秒 × 20 本): ffprobe は duration N/A・unknown-length Segment の警告、ffmpeg デコードは 241 フレームだが time=1.00 (タイムスタンプが毎回 0 から)。Edge の `<video>` は duration 0.993 秒・ended 0.993 で、シークバーが成立しない。結合には ffmpeg concat (再エンコードまたはタイムスタンプの書き換え) が必要。ブラウザ内の手段 (ffmpeg.wasm、JS の webm 再構成) は未検証
- 🤖 webm の切断はライブラリなしのバイト操作で可 (2026-11-27、Edge): MediaRecorder の webm = ヘッダー (先頭〜最初の Cluster `1F 43 B6 75`) + Cluster (約 1 秒ごと)。ヘッダー + キーフレームを含む Cluster 以降 → ffmpeg エラーなし・Edge で再生可 (duration は元の末尾時刻 20.069、時刻は約 8 秒から)。キーフレームのない Cluster から → ffmpeg `Decoding error`、Edge は再生進まず (duration null)。既定のキーフレーム間隔は映像次第: 白黒ブロック 10fps では 0 / 8.275 / 16.76 秒、連続映像 30fps (v2) では約 3.2 秒ごと (0 / 3.19 / 6.47 / 9.76 / 13.07 / 16.25 / 19.57)。連続映像でも同じ結果 (キーフレーム Cluster から: エラーなし・Edge 再生可、それ以外: Decoding error・再生不可)。Chromium のオプション `videoKeyFrameIntervalDuration: 1000` で約 1.1 秒ごと (Edg/158 で確認) → 1 本の常時録画から約 1 秒単位で頭を切れる見込み (2026-11-27 webmtrim.js で実装、現在は webmcut.js・2 秒間隔)
- Google Chrome は起動フラグ `--load-extension` で拡張が読み込まれなかった (service worker が現れず)。自動検証は Edge で行う。Chrome への手動読み込み (`chrome://extensions`) は未確認
  - 🤖 理由 (2026-12-18 ck): Chrome 137 以降のブランド版 Google Chrome は `--load-extension` を削除 (Chromium / Chrome for Testing では引き続き有効)。この PC の Chrome は 159.0.8154.59。根拠: [PSA: Removing --load-extension flag in Chrome branded builds](https://groups.google.com/a/chromium.org/g/chromium-extensions/c/1-g8EFx2BBY/m/S0ET5wPjCAAJ)「Starting in Chrome 137, we will remove the ability to load extensions via the」
- 初版はファイル名を `toISOString()` から作っており、UTC かつ秒の 1 桁が欠けていた (`rec_2026110906562`)。現地時刻で組み立てる形に修正済み
- 🤖 MediaRecorder の webm は Duration が入らない(ffprobe で `duration=N/A`、シーク不可の場合あり)。長さは `ffmpeg -i <webm> -map 0:a -f null -` の最終 `time=` で取得。シーク可能にするには `ffmpeg -i in.webm -c copy out.webm` で再多重化(未検証)
- 🤖 実 Chrome で録画が始まらない件 (2026-12-01、未解決): ユーザーの Chrome で「画面を追加 / 右クリック Record → 録画」後に録画・停止ボタンとも無効のまま、ファイル未作成 (Downloads\Rec に 15:27 以降なし)、タブ名に REC mm:ss なし。Edge (OPFS・実フォルダとも) では再現しない。違い: Edge 試験は Playwright 起動・`--allowlisted-extension-id`・SW から `recordTab()` 直呼び (実メニューのクリックではない)。止まり得る await: `getDir()` の requestPermission、`buildComposite()` の loadedmetadata (3 秒上限を追加済み)、`startSegment()` の getFileHandle/createWritable。10 秒監視の警告ログを入れた。→ 2026-12-01 全面書き直しで対処 (状態機械・`run()` の 10 秒警告「警告: 「label」が 10 秒以上終わりません」・許可待ちのメモリ録画・ダウンロード保存)。実 Chrome での再確認は未実施
- 🤖 新しいタブの録画ページでは、同じセッション内でフォルダを選んだ直後でも `queryPermission` が granted でない (Edge 実フォルダ試験 `scratchpad/pw/grant.cjs`)。ユーザー操作なしで requestPermission を呼ばない設計 (右クリック起動はメモリ録画 + 「📁 保存を許可」)
- 🤖 ユーザーの実ブラウザの調査 (orca computer、Windows): `orca computer list-windows --app chrome` → `get-app-state --app chrome --window-id <id> --no-screenshot --json` の treeText で録画ページのログ・ボタン状態 (disabled) を読める。読めるのは前面のタブのみ (裏の録画ページは不可、タブ名はタブ項目で読める)。右クリックは `background_unavailable` (実マウスが要り前面化) で拒否される → ユーザー承諾なしに `--restore-window` を使わない。会議中など画面を使用中は操作しない。OS のフォルダ選択ダイアログは要素 index で「フォルダーの選択」を押せるが、「フォルダー:」欄は set-value 不可 (value_not_settable)
- 🤖 試験ページの音: Playwright で開いたテストページの発信音は実スピーカーに出る → GainNode 0.02 (ユーザー指示「テスト音量下げて」)。自動再生制限を外すフラグ (`--autoplay-policy=no-user-gesture-required`) は実環境との差になるため、本番条件の試験では付けない (ページ上のボタンをクリックして再生)
- 未確認: 複数ディスプレイ全体の録画 (`gdigrab` の desktop は 3840x1082 だが、拡張の録画は 1920x1080)、音声が 1ch になる理由

## 関連
- ffmpeg 単体では Windows のシステム音を録れない (WASAPI 入力が無い。FFmpeg trac #9408 は機能要望のまま)。dshow の「リモート オーディオ」は録音側で無音だった
- ffmpeg 以外でシステム音だけを録る場合は WASAPI ループバック (Python `PyAudioWPatch`) で取得できた
