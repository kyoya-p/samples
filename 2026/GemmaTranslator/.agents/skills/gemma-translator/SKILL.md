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
- 🤖 2026-12-09 ユーザー指示: バッジ右から 2 番目に ⚙ → 設定ダイアログ(Shadow DOM 内、keydown 等は stopPropagation でページに渡さない)。設定 `gt.settings` と翻訳キャッシュは共通 `cache.js`(`GemmaCfg`、background は importScripts、page へは executeScript files:["cache.js","page.js"])。キャッシュは NanoTranslator prompt.js 準拠(`gtc1:`+cyrb53×2、{s,t,l,ts}、cacheMax 超過で古い順 8 割まで、cacheMaxLen 超は保存しない)、getMany/setMany で 1 回の storage 読み書き。既定以外の接続先は `optional_host_permissions` を `perm.html`(ユーザー操作で permissions.request)で許可、`testConnection` が needPermission を返す。DNR の requestDomains は設定の hostname(storage.onChanged / permissions.onAdded で更新)。検証 scratchpad/t12.cjs(テスト用に Shadow を open 化): 初回 3 件 3.9 秒・キャッシュ 3 件、⚙ ダイアログ表示、接続テストでモデル名、訳文編集→訳し直しで反映、maxItems 保存、不正 URL 拒否、入力キーがページへ漏れない、削除・全件クリア。t13.cjs(<all_urls> なし): 既定接続 OK、127.0.0.1:9 は needPermission、perm.html 表示、DNR ルールが example.test に更新。perm.html の「許可する」押下(権限ダイアログ)は未検証
- 🤖 2026-12-09 ユーザー指示: 右クリックメニューはページ翻訳 (`gemma-translate-page`) のみ (選択文翻訳・翻訳ウィンドウを開くは削除、ウィンドウはツールバーのアイコン)。バッジ: 背景 `rgba(0,0,0,.6)`、訳先表示 JA/EN、切替ボタン「原文/訳文」。検証: Playwright 拡張読み込みで `contextMenus.update` によりメニュー有無確認、英語ページ 3 件訳・バッジ表示
- 右クリック「ページを Gemma で翻訳」/ Alt+P → `chrome.scripting.executeScript(files:["page.js"])`。再実行で原文に戻して終了(`globalThis.__gemmaPage.stop`)
- page.js → `chrome.runtime.sendMessage({type:"gemma-batch", texts, target})` → background.js が b5401004l:8080 へ `/api/translate-batch` と同じ要求(json_schema で件数固定、原文のまま返った英文の再送も同じ)。サーバー(server.mjs)不要、Mixed Content も無関係(SW から送るため)
- 1 まとまり(既定 20 件・1000 字、2026-12-09 ユーザー指示で 40 件・2500 字から変更。保存済みの `gt.settings` があればそちらが優先)訳すごとに集め直し、表示中→近い順。scroll(capture)・resize・MutationObserver(childList)で追加分を訳す。nodeValue の書き換えは childList に掛からない
- バッジは閉じた Shadow DOM(`gemma-translate-badge`)。訳先は `chrome.storage.local` の `gt.page.target`
- 接続失敗は `stop:true` で即中止し「中止: 翻訳サーバーに接続できません」を表示
- 検証(2026-12-09、Playwright 1.62.1 同梱 Chromium + `--load-extension`、テスト用コピーに host_permissions `<all_urls>` を追加して SW から `translatePage` を呼ぶ): 英語ページ 11 件 → 日本語 約 6 秒、画面外の節も訳す、後から追加した段落も訳す、原文/訳文切替、英語へ切替で日本語段落だけ訳す、再実行で原文に戻りバッジ消去
  - 閉じた Shadow DOM 内のボタンは CDP `DOM.getDocument({pierce:true})` + `DOM.getBoxModel` の座標クリックで操作できる
- 制限: インライン要素で分かれた文は断片ごと(実測「このガイドでは、 設定方法と プロジェクトの設定および…」)。NanoTranslator の目印 `<n>…</n>` 方式は未移植
- 🤖 2026-12-09 翻訳中のまとまりを薄いオレンジ(rgba(255,152,0,.22))でハイライト: CSS Custom Highlight `gemma-translating`、::highlight の style は head へ 1 回追加し終了時に削除(NanoTranslator の paint と同じ方式)。実測: 61 文のページで [件,字] = [10,983],[9,976]…[6,645](文字数の上限が先に効く)、約 83 秒、翻訳中のハイライトをスクショで確認
- 🤖 2026-12-09 接続テストの使用可能モデル列挙: testConnection は /v1/models の ID を加工せず重複除去して返す(b5401004l は data[].id・models[].name とも `models/gemma-4-26B-A4B-it-qat-UD-Q4_K_XL.gguf` の 1 件)。page.js はモデル名欄の datalist に入れ、⚙ を開いた時にも自動取得。接続失敗時は候補を空にする。datalist のドロップダウン自体はページのスクショに写らない
- 🤖 2026-12-09 バッジ: 「原文」+スイッチ(グレー、右=訳文、いつでも切替可。原文表示中は翻訳中ハイライトを出さず訳は裏で継続)→ JA/EN → 歯車 → ✕。ドラッグ移動(pointer capture、ボタン・select・「原文」は除外、右下基準で画面内に収める、`gt.page.pos`)
- 🤖 2026-12-09 歯車: icons/gear.png(Chromium canvas で描いた 64px)。`<img src=chrome-extension://…>` はページの CSP(img-src)で壊れるため、background の `gemma-icon` で base64 を受け取り createImageBitmap → canvas。web_accessible_resources は不要。page.js は注入時にディスクから読まれるが background は拡張の再読み込みまで古いまま → 再読み込みしないと歯車が空になる
- 🤖 2026-12-09 キャッシュ効果(実測): 61 文のページ 1 回目 上流 7 回、ブラウザ再起動後 2 回目 0.6 秒・上流 0 回。開始時一括参照(Cfg.cache.getMany を page.js から直接)でキャッシュ済み 30 文が 0.26 秒、未キャッシュ 10 文のみ上流 1 回・計 8.1 秒
- 🤖 2026-12-09 設定ダイアログを「設定」「翻訳キャッシュ」タブに分割(キャッシュはタブ表示時に読み込み)
- 🤖 2026-12-09 デバッグ表示(設定 debug、既定 OFF): status() が文単位の内訳 st={hit,srv,none,fail}+残りを出す。キャッシュ命中ノードを Highlight `gemma-cached`(薄青)。nodeValue 変更で Range が潰れるため setShown・適用後に paintCached で描き直す。実測: キャッシュ 30+新規 10 →「完了 JA 対象 40 文: キャッシュ 30・翻訳 10・訳なし 0・失敗 0」、OFF で「40 件を翻訳(キャッシュ 30)」
- 🤖 2026-12-09 歯車の空白(実 Chrome で再発): background 経由(gemma-icon)は拡張を再読み込みしないと古い background で届かない → icons/gear.png を page.js の GEAR_PNG に base64 埋め込み(`mise run gear-embed` = tools/embed-gear.mjs)、gemma-icon は削除。gemma-icon の無い background でも表示を確認
- 🤖 2026-12-09 キャッシュのみ(設定 cacheOnly): キャッシュ参照の後 `st.miss = items.length; break` でサーバーへ送らない。実測: キャッシュ 30+新規 10 で上流 0 回「完了(キャッシュのみ) JA 対象 40 文: キャッシュ 30・キャッシュなし 10」、OFF で保存すると reset → 上流 1 回(10 文)
- 🤖 2026-12-09 同じ文言を 2 度翻訳しない: page.js の memo(原文 → 訳文/原文/null=失敗)で、同じページの後から現れた同じ文言はキャッシュ参照・送信せずに当てる。background は原文のまま返った文もキャッシュへ保存(次のページで再送しない)。バッジは常に「キャッシュ N 文・翻訳に送信 M 文」。実機検証は未実施(端末が CPU 100%・メモリ 95% で Playwright の Chromium が起動途中で止まった)
- 🤖 2026-12-09 和文と英字の高さ(実測: System.Drawing GraphicsPath.AddString 100px の外接高さ、この PC のフォント): 同じフォント内の「あ」/「H」= BIZ UDPゴシック 1.08、游ゴシック 1.12、メイリオ 1.14、Noto Sans JP 1.15、UD デジタル教科書体 N-R 1.16、ＭＳ Ｐゴシック 1.34。英字と同じ高さの和文フォントは無い(最小でも約 1.1 倍)。参考 Segoe UI の H=70・x=50
- font-size-adjust: MDN で ex-height/cap-height/ch-width/ic-width/ic-height と from-font を確認、caniuse で Chrome 127 から既定で有効。Chrome の ic-height 対応は未確認
- 🤖 2026-12-09 日本語の字の大きさ(設定 jaScale 既定 88・jaFont): FontFace("GemmaTranslateJA", 'local("Yu Gothic Medium"), …', {weight:"100 500"|"600 900", unicodeRange: かな・CJK・全角, sizeAdjust}) を document.fonts に追加し、訳文の親要素へ el.style.setProperty("font-family", '"GemmaTranslateJA", <computed>', "important")。実測: FontFace の local() は読み込み成功(status loaded)、CSP style-src 'self' のページでも CSSOM の setProperty は効く(HTML の style 属性は CSP で無効になっていた)。isolated world で追加した FontFace は main world の document.fonts からも見える。根拠: MDN size-adjust(Baseline 2023-09)、caniuse で Chrome 92+、MDN FontFace の descriptors に sizeAdjust・unicodeRange・weight(local() の可否は MDN に記載なし → 実測で確認)
- 🤖 2026-12-09 バッジの件数はデバッグ表示のときだけ(ユーザー指示)。通常は「翻訳中…」「完了」「中止(理由)」
- 🤖 2026-12-09 既定をメイリオ 87% に変更(ユーザー指示)。指定フォントの太字は local("<名前> Bold")・local("<名前>-Bold")・通常の順
- 🤖 2026-12-09 既定をメイリオ 88% に変更(ユーザー指示。87% から)
