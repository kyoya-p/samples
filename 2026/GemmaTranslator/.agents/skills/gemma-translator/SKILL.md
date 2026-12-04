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
- **CORS**: `Origin` ヘッダー付き要求は 403 `Cross-origin request not allowed (see --cors-origins)`(b12316・b12949 で確認)。ブラウザのページや Chrome 拡張から直接は使えない。サーバー側から送る構成にする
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

## ブックマークレット方式の制約(実測)
- https のページ内から http の b5401004l へ fetch → Mixed Content で遮断(CORS 以前)
- ポップアップ(http)を開き postMessage で受け渡す方式は https/http どちらのページでも動作

## サーバーの CORS 状況の記録
- 〜13:46: 同一オリジン以外の Origin 付き POST は 403
- 14:41: どの Origin(chrome-extension / http / https)でも 200 に変化(b12949 のまま)
