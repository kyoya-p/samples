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
| 右クリック →「ページを Gemma で翻訳 / 元に戻す」/ `Alt+P` | 開いているページの文をその場で訳文に置き換える(もう一度で原文に戻して終了) |

### ページ翻訳(拡張)

ChromeExt/NanoTranslator の方式(content script を注入してその場で置換)を参考にした。翻訳サーバー(`server.mjs`)の起動は不要。

- `page.js` を開いているタブへ注入(`activeTab` + `scripting`)。文(テキストノード)を集め、`background.js` が b5401004l へ 40 件・2500 字ずつまとめて送る(`response_format` で件数を固定。ブックマークレットと同じ要求)
- 画面に見えている部分から順に訳し、続けて画面外の読み込み済みの部分を近い順に訳す。スクロール・ページの更新(メニューを開いた・続きを読み込んだ等)で現れた未翻訳の部分も追加で訳す
- 右下のバッジ: 進捗、訳先「日本語へ」(既定)/「英語へ」(`chrome.storage.local` の `gt.page.target` に保存。切り替えると訳し直す)、「原文を表示 / 訳文を表示」、✕(原文に戻して終了)
- 訳さない: 入力欄・`code`/`pre`・`translate="no"`・`.notranslate`・非表示の要素・空白を含まず数字か `_` を含む語(識別子)。日本語へはかなを含む文・漢字だけの語、英語へは日本語を含まない文を除く
- 同じ文の訳は Service Worker が止まるまで再利用する
- ショートカットは `chrome://extensions/shortcuts` で変更できる
- 制限: 太字などで分かれた文は部分ごとに訳す(NanoTranslator のようなインライン要素を保った一括翻訳は未実装)。`chrome://` やウェブストアのページには注入できない

- 翻訳ウィンドウ(`translate.html`)は拡張のページなので、どのサイト(https を含む)で右クリックしても同じように動く
- 直下の `translate.html`・`app.js` は `public/` の複製。画面を直したら `mise run ext-sync` で反映し、`chrome://extensions` で再読み込み
- llama.cpp が Origin を制限している場合に備え、この拡張が b5401004l へ送る要求だけ Origin ヘッダーを外す(declarativeNetRequest)

## ページ翻訳(ブックマークレット)

```
mise run bookmarklet   # サーバー起動 + 導入ページ http://127.0.0.1:18081/bookmarklet.html を開く
```

- 導入ページの「Gemma ページ翻訳」をブックマークバーへドラッグ。以後は `mise run translator-serve` で起動しておき、翻訳したいページでクリック
- ページ内の文(テキストノード)を集め、中継ウィンドウ(`/bridge.html`)へ postMessage で渡し、`/api/translate-batch` で最大 40 件ずつ翻訳して置き換える。見えている部分から順に訳す
- https のページから http のサーバーへは直接送れない(Mixed Content)ため中継ウィンドウを使う
- 訳先は中継ウィンドウで「日本語へ」(既定)/「英語へ」を選ぶ。選択は中継ウィンドウの localStorage に保存し、切り替えるとページを訳し直す。日本語へ訳すときは、かなを含む文は訳さない
- もう一度クリックで原文/訳文を切り替え
- 訳さない: 入力欄・`code`/`pre`・`translate="no"`・`.notranslate`・非表示の要素
- 一括翻訳は llama.cpp の `response_format`(JSON スキーマで要素数を固定)で、入力と同じ件数・順の訳を返させる
- 制限: 太字などで分かれた文は部分ごとに訳す。クリック後に追加された部分は訳さない。COOP(`Cross-Origin-Opener-Policy: same-origin`)のサイトでは中継ウィンドウと通信できない

## 画面の動作モード

- `server.mjs` から開いたとき(127.0.0.1:18081): 中継モード(`/api/…` 経由)
- それ以外(拡張・静的配信・`?api=` 指定): 直接モード(ブラウザから llama.cpp へ直接)。https のページ内からは Mixed Content で送れないため、直接モードは http 配信か拡張で使う
- `?text=…` を付けて開くと、接続確認後に自動で翻訳する

## 画面

- 翻訳: ボタンまたは Ctrl+Enter。翻訳中は「停止」(Esc でも可)。停止するとそこまでの訳文を残す
- 訳文が出ると「コピー」、原文があると「クリア」を表示
- 右上に接続先のモデル名(30 秒ごとに再確認)
