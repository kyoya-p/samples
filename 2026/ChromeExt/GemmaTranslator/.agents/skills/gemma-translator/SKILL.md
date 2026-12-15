---
name: gemma-translator
description: >-
  社内 llama.cpp(b5401004l:8080, Gemma 4)に接続する独立翻訳アプリ GemmaTranslator の起動・保守手順と、
  llama.cpp を Chrome 拡張やブラウザから使うときの CORS・思考出力の注意点。翻訳アプリの起動、Gemma 4 での翻訳、Sakutto 等の拡張からの接続失敗(403)の調査で使用。
---
<!-- 🤖 AI生成(2026-12-03、実測に基づく) -->

# GemmaTranslator

## 起動
- `mise run translator`(サーバー起動 + ブラウザで http://127.0.0.1:18081/)、`mise run translator-serve`(サーバーのみ)
- 環境変数 `LT_PORT`(18081)、`LT_UPSTREAM`(http://b5401004l.win.sharp.co.jp:8080)

## 構成
- `server.mjs`: 画面配信 + `/api/status`(上流 `/v1/models`)+ `/api/translate`(上流 `/v1/chat/completions` stream を NDJSON で中継)。依存なし
- `public/index.html`: 2 ペイン UI。状態ごとの表示ボタン: 空=翻訳(無効) / 入力あり=クリア・翻訳 / 翻訳中=停止のみ / 完了・停止=クリア・コピー・翻訳 / 未接続=再接続・翻訳(無効)+理由表示
- Host/Origin が 127.0.0.1・localhost 以外なら 403

## llama.cpp(b5401004l)で実測した注意点
- **CORS**: 2026-12-03 13:46 までは `Origin` ヘッダー付き要求が 403 `Cross-origin request not allowed (see --cors-origins)`(b12316・b12949 で確認)。14:41 以降は全 Origin で 200(下の「CORS 状況の記録」)。再び制限されても動くよう、中継(server.mjs)か拡張の Origin 除去で送る
  - 403 は llama.cpp 自身の JSON 応答(curl で `-H "Origin: …"` を付けると再現)。ブラウザのポリシーによる遮断ではない
  - Chrome 拡張(Sakutto)は POST に `Origin: chrome-extension://<id>` を付ける。GET には付かない
  - 公式 README: `--cors-origins` 既定は `*`、`--tools`/`--agent` 有効時は `localhost`
- **思考出力**: Gemma 4 は既定で `reasoning_content` に思考を出し、`max_tokens` を使い切って `content` が空・`finish_reason=length` になる。`chat_template_kwargs: {enable_thinking: false}` で止まる(`reasoning_budget: 0` は効かなかった)
- PLaMo 形式(`<|plamo:tag|>…`)の `/v1/completions` でも Gemma 4 は訳を返す(Sakutto の接続テストと同じ要求で確認)
- 社内ホストは直結(`*.win.sharp.co.jp` はプロキシ除外)。Node の `http.Agent` を明示して環境変数のプロキシを使わない

## 検証
- UI は Playwright(npx キャッシュの playwright + `channel: "chrome"`)で状態ごとに撮影して確認する

## Chrome 拡張(2026-12-03 追加)
- 拡張のルートはプロジェクト直下(14:54 に extension/ から移動): 右クリック「Gemma で翻訳: “選択文”」→ 翻訳ウィンドウ(translate.html?text=…)で自動翻訳。ID 固定 `pgphmbanomfaihbgenonmckibkakjjei`(manifest の key。秘密鍵は保存していない)
- 画面は `public/` から `mise run ext-sync` で直下の translate.html・app.js へ複製(拡張はインラインスクリプト不可のため app.js に分離済み)
- DNR の動的ルールで、自拡張(initiatorDomains)から b5401004l への要求の Origin を除去
- 検証は Playwright 同梱 Chromium の launchPersistentContext + `--load-extension`(Chrome 本体は不可)。SW で `openWindow()` を呼んで右クリック相当を再現
  - 2026-12-03 直下配置で実測: ID 不変、動的ルール 1 件、英→日の翻訳成功、ルール削除時の対照 POST も 200(サーバー側 CORS 全許可のため)
- 直下を拡張として読み込むと server.mjs・public/・tools/・.agents/ も拡張に同梱される(動作影響なし)
- `public/` を直すたびに `mise run ext-sync` → `chrome://extensions` で再読み込みが必要(複製を廃止するなら background.js から `public/index.html` を直接開く案あり、未実施)

## ページ翻訳ブックマークレット(2026-12-04 追加)
- `mise run bookmarklet` → `/bookmarklet.html` からドラッグ登録。本体 `public/bookmarklet.js`(server.mjs が `__ORIGIN__` 置換・先頭コメント除去・encodeURIComponent で javascript: URL 化、約 8.6KB)
- 流れ: テキストノード収集(重複統合・表示中を先に)→ `window.open(/bridge.html)` → ping/ready → 40 件・2500 字ごとに postMessage → bridge が `/api/translate-batch` → nodeValue 置換(前後空白は保持)。再クリックで原文/訳文切替
- `/api/translate-batch`: `response_format: {type:"json_schema", json_schema:{schema:{type:"array", items:{type:"string"}, minItems:n, maxItems:n}}}` で件数・順序を固定(b12949 で動作、4 件で 34 tok/s)
- 実測(Chrome 本体): https+CSP の英語ページ → 日本語 5.0 秒、http の日本語ページ → 英語 2.6 秒、再クリックで原文に戻る
- 実ブックマーク(一時プロファイルの Bookmarks + UIA Invoke)で `script-src 'none'` のページでも実行できた(CSP 違反なし)。Playwright の evaluate は CSP を迂回するので CSP 検証には使えない
- COOP `same-origin` のページでは中継ウィンドウと通信できず失敗(10 秒でメッセージ)
- 制限: `<b>` などで分割された文は断片ごとに訳す(例「編集 config.yaml して保存」)
- 訳先選択(2026-12-04): 中継ウィンドウの select「日本語へ」(既定)/「英語へ」、localStorage `gt.bm.target`。ping への ready に target を載せ、変更時は最後の依頼元ページへ `retarget` → ページは原文に戻して訳し直す。日本語へのときはかなを含む文を除外、訳す文が無ければ `info` で中継ウィンドウにも表示
- 別タブから同名ウィンドウ `gemma_bridge` を開くと別の中継ウィンドウになる(実測: 2 枚)。中継ウィンドウはページごと
- 実ページ(社内 Redmine srdm/issues/28426, 2026-12-04): 識別子(RMM1.10, SSDI_RMM_All)や漢字だけの語が多いまとまりでは、Gemma 4 が文(件名)まで原文のまま返した(40 件中ほぼ全件コピー)。対策: (1) ブックマークレットで空白なし+数字/_ の識別子と、日本語へのときは漢字のみの語を除外 (2) サーバーで「原文のまま返った 2 語以上の英文」だけ再送(`retried` 件数を返す)。対策後は件名・ラベル・状態値も訳され 27.9 秒
- 訳しすぎの例: カスタムクエリ名「Backlogs - Functional」→「バックログ - 機能」、「Responsible」→「担当者」(「担当者」と重複)
- ブックマークレットのコードはブックマークに埋め込まれるため、本体を変えたら導入ページから登録し直す

## ブックマークレット方式の制約(実測)
- https のページ内から http の b5401004l へ fetch → Mixed Content で遮断(CORS 以前)
- ポップアップ(http)を開き postMessage で受け渡す方式は https/http どちらのページでも動作

## サーバーの CORS 状況の記録
- 〜13:46: 同一オリジン以外の Origin 付き POST は 403
- 14:41: どの Origin(chrome-extension / http / https)でも 200 に変化(b12949 のまま)
- 2026-12-04 14:29: 引き続き全 Origin で 200(ACAO は Origin を反射、OPTIONS プリフライト 200、b12949 のまま)

## 拡張のページ翻訳(2026-12-09 追加、ChromeExt/NanoTranslator の注入方式を参考。2026-12-09 夕方時点の状態)
<!-- 🤖 AI生成: 12/09 の会話で実装・実測した内容を整理 -->

### 構成
- 起動: 右クリック「ページを Gemma で翻訳」/ Alt+P → `executeScript(files:["cache.js","page.js"])`。再実行・✕ で原文に戻して終了(`globalThis.__gemmaPage.stop`)。右クリックメニューはこれのみ(選択文翻訳・ウィンドウはツールバーのアイコン)
- cache.js(`GemmaCfg`): 設定 `gt.settings` と翻訳キャッシュ。background は importScripts、page は先に注入
- page.js → `sendMessage({type:"gemma-batch", texts, target})` → background が設定の接続先へ `/api/translate-batch` と同じ要求(json_schema で件数固定、原文のまま返った英文は 1 回再送)。SW から送るので Mixed Content と無関係
- 既定以外の接続先は optional_host_permissions を perm.html(ユーザー操作の permissions.request)で許可。DNR の Origin 除去ルールは設定の hostname に追従

### 翻訳の流れ(page.js pump)
1. 収集: テキストノードを同じ文言でまとめ、表示中 → 近い順。scroll(capture)・resize・MutationObserver(childList)で追加分。nodeValue の書き換えは childList に掛からない
2. memo(このページで結果が決まった文言 → 訳文/原文/null=失敗)に当たればそのまま当てる(キャッシュも送信もしない)
3. 初めての文言は `Cfg.cache.getMany` で一括参照し、当たればすぐ表示
4. 残りを 1 まとまり(既定 20 文・1000 字)ずつ送る。キャッシュのみ(cacheOnly)なら送らない
- background は原文のまま返った文もキャッシュへ保存(次のページで再送しない。誤りは「翻訳キャッシュ」タブで直す)
- キャッシュ: NanoTranslator prompt.js 準拠(`gtc1:`+cyrb53×2、{s,t,l,ts}、cacheMax 超過で古い順に 8 割まで、cacheMaxLen 超は保存しない)

### 表示
- バッジ(閉じた Shadow DOM `gemma-translate-badge`、背景 rgba(0,0,0,.6)): Gemma・状態・「原文」+スイッチ(グレー、右=訳文、いつでも切替可)・JA/EN・歯車・✕。ドラッグ移動(右下基準、`gt.page.pos`)
- 状態の文言: 通常は「翻訳中…」「完了」「中止(理由)」。デバッグ表示のときだけ文単位の件数(キャッシュ・翻訳に送信とその内訳・残り)
- ハイライト(CSS Custom Highlight、DOM を変えない): 翻訳中のまとまり=薄いオレンジ(原文表示中は出さない)、デバッグ時はキャッシュ由来=薄い青。nodeValue を書き換えると Range が潰れるので、切替・適用のたびに描き直す
- 歯車: icons/gear.png(Chromium canvas で描いた 64px)を page.js の `GEAR_PNG` に base64 で埋め込み(`mise run gear-embed`)、Blob → createImageBitmap → canvas。`<img src=chrome-extension://…>` はページの CSP(img-src)で壊れる。background 経由は拡張を再読み込みしないと古い background で届かない(実 Chrome で空になった)
- 日本語の字の大きさ(jaScale 既定 100=無調整、100 未満のときだけ FontFace を登録・jaFont 既定 Meiryo): FontFace("GemmaTranslateJA", local(...), {weight "100 500"/"600 900", unicodeRange かな・CJK・全角, sizeAdjust}) を document.fonts に追加し、訳文の親要素へ `el.style.setProperty("font-family", '"GemmaTranslateJA", <computed>', "important")`。原文表示・終了で戻す。太字は local("<名前> Bold")・local("<名前>-Bold")・通常の順
- 🤖 日本語の改行高さ(jaLineHeight 既定 0=無調整、0〜4 倍、小数 2 桁に丸め): 日本語へ訳した文の親要素へ `line-height` を important で設定。原文表示・終了で font-family と一緒に戻す(page.js fontFor / restoreFonts)
- ⚙ 設定ダイアログ: 「設定」タブ(接続先・モデル名=接続テストの /v1/models を候補に・タイムアウト・まとめ件数/文字数・日本語の字の大きさ/改行高さ/フォント・デバッグ表示・キャッシュのみ・キャッシュ上限)と「翻訳キャッシュ」タブ(一覧・絞り込み・編集・削除・全件クリア・このページを訳し直す)。説明はホバー(title)のみ。keydown 等は stopPropagation

### 実測・根拠
- まとめ単位: 61 文のページで [件,字] = [10,983],[9,976]…[6,645](文字数の上限が先に効く)、約 83 秒
- キャッシュ: 2 回目のページ全体 0.6 秒・上流 0 回。キャッシュ済み 30 文が開始 0.26 秒で表示
- 和文と英字の高さ(System.Drawing の 100px 外接高さ、「あ」/「H」): BIZ UDPゴシック 1.08、游ゴシック 1.12、メイリオ 1.14、Noto Sans JP 1.15、ＭＳ Ｐゴシック 1.34。英字と同じ高さの和文フォントは無い
- FontFace の local() は読み込み成功(status loaded)。CSP style-src 'self' のページでも CSSOM の setProperty は効く(HTML の style 属性は CSP で無効)。isolated world で追加した FontFace は main world の document.fonts からも見える
- MDN: size-adjust は Baseline 2023-09(caniuse で Chrome 92+)、FontFace の descriptors に sizeAdjust・unicodeRange・weight(local() の可否は記載なし)。font-size-adjust は Chrome 127+(caniuse)、ic-height の Chrome 対応は未確認
- b5401004l の /v1/models: data[].id・models[].name とも `models/gemma-4-26B-A4B-it-qat-UD-Q4_K_XL.gguf` の 1 件

### 検証方法
- Playwright 1.62.1 同梱 Chromium + `--load-extension`。テスト用コピーの manifest に host_permissions `<all_urls>` を足し、SW から `translatePage(tabId)` を呼ぶ。SW の `batchCall` を差し替えて送信内容を記録
- 閉じた Shadow DOM 内は CDP `DOM.getDocument({pierce:true})` + `DOM.getBoxModel` の座標クリックで操作
- キャッシュは SW で `GemmaCfg.cache.setMany` を呼んで事前に入れられる(サーバー不要の検証)
- 端末が高負荷(CPU 100%・メモリ 95%)だと Chromium が起動途中で止まる。Git Bash の `timeout` では Chromium が残ることがある → ms-playwright の chrome.exe を止めてから再実行

### 制限・未確認
- インライン要素で分かれた文は断片ごとに訳す(NanoTranslator の目印 `<n>…</n>` 方式は未移植)
- 未確認: 同じ文言を 2 度送らないことの実測(高負荷で中断)、太字への jaFont 適用、perm.html の「許可する」押下、実 Chrome での全体動作
