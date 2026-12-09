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

## 拡張のページ翻訳(2026-12-09 追加、ChromeExt/NanoTranslator の注入方式を参考)
- 右クリック「ページを Gemma で翻訳 / 元に戻す」/ Alt+P → `chrome.scripting.executeScript(files:["page.js"])`。再実行で原文に戻して終了(`globalThis.__gemmaPage.stop`)
- page.js → `chrome.runtime.sendMessage({type:"gemma-batch", texts, target})` → background.js が b5401004l:8080 へ `/api/translate-batch` と同じ要求(json_schema で件数固定、原文のまま返った英文の再送も同じ)。サーバー(server.mjs)不要、Mixed Content も無関係(SW から送るため)
- 1 まとまり(40 件・2500 字)訳すごとに集め直し、表示中→近い順。scroll(capture)・resize・MutationObserver(childList)で追加分を訳す。nodeValue の書き換えは childList に掛からない
- バッジは閉じた Shadow DOM(`gemma-translate-badge`)。訳先は `chrome.storage.local` の `gt.page.target`
- 接続失敗は `stop:true` で即中止し「中止: 翻訳サーバーに接続できません」を表示
- 検証(2026-12-09、Playwright 1.62.1 同梱 Chromium + `--load-extension`、テスト用コピーに host_permissions `<all_urls>` を追加して SW から `translatePage` を呼ぶ): 英語ページ 11 件 → 日本語 約 6 秒、画面外の節も訳す、後から追加した段落も訳す、原文/訳文切替、英語へ切替で日本語段落だけ訳す、再実行で原文に戻りバッジ消去
  - 閉じた Shadow DOM 内のボタンは CDP `DOM.getDocument({pierce:true})` + `DOM.getBoxModel` の座標クリックで操作できる
- 制限: インライン要素で分かれた文は断片ごと(実測「このガイドでは、 設定方法と プロジェクトの設定および…」)。NanoTranslator の目印 `<n>…</n>` 方式は未移植
