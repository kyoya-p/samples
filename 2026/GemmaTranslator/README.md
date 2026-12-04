<!-- 🤖 AI生成 -->
# Gemma 翻訳

社内の llama.cpp サーバー(Gemma 4)に接続する、ブラウザで使う翻訳アプリ。依存パッケージなし(Node のみ)。

## 起動

```
mise run translator        # サーバー起動 + ブラウザで http://127.0.0.1:18081/ を開く
mise run translator-serve  # サーバーだけ起動
```

| 環境変数 | 既定 | 内容 |
|---|---|---|
| `LT_PORT` | `18081` | 待ち受けポート(127.0.0.1 のみ) |
| `LT_UPSTREAM` | `http://b5401004l.win.sharp.co.jp:8080` | llama.cpp サーバー |

## 仕組み

- `server.mjs` が画面を 127.0.0.1 で配信し、翻訳はサーバー側から `/v1/chat/completions`(stream)へ送る。ブラウザから llama.cpp へ直接送らないので、llama.cpp の CORS 制限(`--cors-origins`)を受けない
- Gemma 4 は既定で思考出力が有効で、訳文の前に `max_tokens` を使い切る。`chat_template_kwargs: { enable_thinking: false }` で止めている
- 訳先「自動」は、かなを含む文 → 英語、それ以外 → 日本語
- 127.0.0.1 / localhost 以外の Host・Origin からの要求は 403(他サイトや DNS リバインディングからの悪用防止)
- 社内サーバーへはプロキシを通さず直結する

## Chrome 拡張(右クリックメニュー)

プロジェクト直下(`GemmaTranslator/`)を `chrome://extensions` →「パッケージ化されていない拡張機能を読み込む」で追加する。ID は `key` で固定(`pgphmbanomfaihbgenonmckibkakjjei`)。

| 操作 | 動作 |
|---|---|
| 文を選択して右クリック →「Gemma で翻訳: “…”」 | 翻訳ウィンドウを開いて自動で翻訳開始 |
| 右クリック →「Gemma 翻訳を開く」/ ツールバーのアイコン | 空の翻訳ウィンドウを開く |

- 翻訳ウィンドウ(`translate.html`)は拡張のページなので、どのサイト(https を含む)で右クリックしても同じように動く
- 直下の `translate.html`・`app.js` は `public/` の複製。画面を直したら `mise run ext-sync` で反映し、`chrome://extensions` で再読み込み
- llama.cpp が Origin を制限している場合に備え、この拡張が b5401004l へ送る要求だけ Origin ヘッダーを外す(declarativeNetRequest)

## 画面の動作モード

- `server.mjs` から開いたとき(127.0.0.1:18081): 中継モード(`/api/…` 経由)
- それ以外(拡張・静的配信・`?api=` 指定): 直接モード(ブラウザから llama.cpp へ直接)。https のページ内からは Mixed Content で送れないため、直接モードは http 配信か拡張で使う
- `?text=…` を付けて開くと、接続確認後に自動で翻訳する

## 画面

- 翻訳: ボタンまたは Ctrl+Enter。翻訳中は「停止」(Esc でも可)。停止するとそこまでの訳文を残す
- 訳文が出ると「コピー」、原文があると「クリア」を表示
- 右上に接続先のモデル名(30 秒ごとに再確認)
