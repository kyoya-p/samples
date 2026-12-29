# Usage 共通仕様書

対象: `ClaudeCodeTools`(Claude Code 版)、`AgyTools`(Antigravity `agy` 版)。
個別の詳細は各フォルダの README.md を参照。

## 1. 目的

- エージェント CLI の `/usage` が示す使用率(5時間枠・週次)を時系列で記録
- セッションログからモデル別・Effort 別のトークン使用量を集計
- 静的 HTML パネルで推移・100% 到達予測・トークン使用量を表示

## 2. 構成

| ファイル | 役割 | 共通仕様 |
| --- | --- | --- |
| `usage_hook.js` | Stop フックの入口 | 再帰防止・排他ロック・採取→集計の順次実行 |
| `usage_sample.js` | `/usage` 採取 + 区間トークン集計 → `usage_samples.jsonl` に1行追記 | `USAGE_GATE` 必須、記録条件、欠損値の引継ぎ |
| `usage_panel.js` | `usage_samples.jsonl` + セッションログ → `usage_data.js` 生成 | `USAGE_GATE` 必須、HTML は生成しない |
| `<agent>-panel.html` | 静的パネル。`usage_data.js` を読み込んで描画 | 直接編集。30 秒間隔で再読込 |
| `C:\Users\kyoya\projs\samples\2026\AgUtils\usage-install.mjs` | 配置 + フック登録 + `usage_data.js` の初回生成 | 再実行しても重複しない |

## 3. 配置

`usage-install.mjs <claude|agy>` で、ソースをホームディレクトリ配下へコピーし、フックにはコピー先のパスを登録する。コードを更新したら再実行する(`mise run on-hooks` / `claude-hook` / `agy-hook`)。

| 項目 | Claude Code | Antigravity |
| --- | --- | --- |
| データディレクトリ `<DATA>` | `C:\Users\kyoya\.claude\usage` | `C:\Users\kyoya\.gemini\usage` |
| スクリプト | `<DATA>\bin\usage_{hook,sample,panel}.js` | 同左 |
| パネル | `<DATA>\claude-panel.html` | `<DATA>\agy-panel.html` |
| フックの登録先 | `C:\Users\kyoya\.claude\settings.json` の `UserPromptSubmit` と `Stop`(async, timeout 300) | `C:\Users\kyoya\.gemini\config\hooks.json` の `agy-usage.Stop`(timeout 300)、T3 Code の各プロファイルの `config\hooks.json` |

`<DATA>` に生成されるファイル:

| ファイル | 内容 |
| --- | --- |
| `usage_samples.jsonl` | 採取記録(1行 = 1回の採取、追記のみ) |
| `usage_data.js` | `window.__USAGE = {...};`(パネル用データ。毎回全体を書き直す) |
| `latest_usage.txt` | 直近の `/usage` の生出力。先頭行は `[取得日時: <ja-JP>]`。出力が空でなければ採取ごとに上書き |
| `usage_hook.log` | フックの例外メッセージ |
| `.usage_hook.lock` | 排他ロック(中身は PID) |

## 4. 処理の流れ

```
Stop フック → usage_hook.js
  ├─ 再帰防止の環境変数があれば即終了
  ├─ ロック取得 (失敗なら終了)
  ├─ usage_sample.js  (env: 再帰防止の環境変数=1, USAGE_GATE=1, timeout 150s)
  ├─ usage_samples.jsonl のサイズが増えたときだけ usage_panel.js (timeout 150s)
  └─ ロック解除。例外は usage_hook.log に追記
```

### 4.1 再帰防止

- `usage_sample.js` が `<cli> -p "/usage"` を起動すると、その CLI の Stop フックが再発火する
- 再帰防止の環境変数を付けて起動し、`usage_hook.js` は冒頭でこの変数を見て即終了する
  - Claude Code: `USAGE_SAMPLING` / Antigravity: `AGY_USAGE_SAMPLING`
- フックには `usage_sample.js` を直接登録しない(登録すると無限再帰)

### 4.2 排他ロック

- `<DATA>\.usage_hook.lock` を `wx`(排他作成)で開く
- 既にある場合: 更新から 5 分未満なら終了、5 分以上なら古いロックとみなして削除し再取得
- `finally` で close + 削除

### 4.3 直接実行の禁止

- `usage_sample.js` と `usage_panel.js` は `USAGE_GATE` がなければ即終了
- `USAGE_GATE` を付けるのは `usage_hook.js` と `usage-install.mjs`(初回の `usage_data.js` 生成)だけ

## 5. 採取 (usage_sample.js)

### 5.1 CLI の探索パス

PATH に無い場合、次を先頭に追加する:
`%LOCALAPPDATA%\mise\installs\<claude-code|antigravity-cli>\latest`、`%LOCALAPPDATA%\Microsoft\WinGet\Links`、`%LOCALAPPDATA%\mise\shims`

### 5.2 `/usage` の実行

- `<cli> -p "/usage"`、timeout 120s、`windowsHide`
- 出力が空でなければ `latest_usage.txt` を上書き

### 5.3 記録条件 (USAGE_GATE 時)

前回の記録がある場合、次のどちらかを満たすときだけ追記する。それ以外は `skipped` を出力して終了。

- 前回の記録から 10 分以上経過
- いずれかの枠がリセットされた(使用率が前回より減少 = 残量が増加)

### 5.4 欠損値の引継ぎ (前方補完)

- 今回の `/usage` 出力に無い枠は、過去の記録にある最新値(使用率とリセット時刻)を引き継いで記録する
- `usage_panel.js` も、読み込み時に過去の記録の欠損を同じ方法で補完する(`usage_samples.jsonl` は書き換えない)
- 🤖 `disabled` と明示された枠およびリセット時刻を過ぎた期限切れ枠(未使用ダミーの `1970-01-01T00:00:00Z` を除く)は前方補完せず、`usage_panel.js` の集計時にも除外する

### 5.5 区間のトークン集計 (byModel)

- 範囲: `(from, ts]`。`from` は前回の記録の `ts`(記録が無ければ epoch 0)
- モデル別に `req`、`total`、トークン種別ごとの値、`effort`(Effort 別の合計)を記録
- `total` = トークン種別の合計。`effort` の値の合計はそのモデルの `total` と一致

### 5.6 記録の共通フィールド

| キー | 型 | 内容 |
| --- | --- | --- |
| `ts` | ISO8601 | 記録した時刻 |
| `from` | ISO8601 | 区間の開始(前回の `ts`) |
| `byModel` | object | `{ <model>: { req, total, <トークン種別>..., effort: { <effort>: tokens } } }` |

使用率のフィールドはエージェントごとに異なる(7章)。

## 6. 集計 (usage_panel.js → usage_data.js)

### 6.1 出力

`<DATA>\usage_data.js` に `window.__USAGE = <JSON>;` を書き出す。HTML は出力しない。

| キー | 内容 |
| --- | --- |
| `generated` | 生成した時刻 |
| `files` | 読み込んだセッションログの数 |
| `samples` | 補完済みの全記録(`ts` の昇順) |
| `modelSamples` | `byModel` を持つ記録 |
| `proj` | 枠ごとの 100% 到達予測 |
| `windows` | 枠ごとの期間 `{start, reset, end}` の配列(グラフの背景帯) |
| `latestUsageText` / `latestUsageTime` | 直近の `/usage` 出力と取得日時(`latest_usage.txt` が無ければ最後の記録から組み立てる) |
| `total` / `byModel` / `byModelEffort` / `byDay` / `requests` | セッションログ全期間の集計 |

### 6.2 100% 到達予測 (proj、推定値)

最後の記録の使用率から直線で外挿する。

- `t100`: 枠の開始(リセット時刻 − 枠の長さ、使用率 0%)からの平均ペース
- `h1.t100`: 直近ペース。5 時間枠は 1 時間前、週次は 1 日前の時刻を起点にする
  - 🤖 `ts - 基準時間` の使用率を枠開始(0%)と同一枠サンプルの線形補間で求める(枠開始から基準時間未満のときや増加なしのときは予測しない)
- 週次グラフの表示範囲が 3d(72h)以下のときは、パネル側で `h1` の代わりに再計算する(表記 `1時間前基準`、残り時間の単位 `/1h`)
  - 起点: 現在時刻の 1 時間前の使用率。前後の記録から線形補間し、枠の開始時点を 0% とする
  - 1 時間前より後の記録が無い場合、または最後の記録が 1 時間以上前の場合は予測しない
  - 3d を超える範囲では `h1`(1 日前基準、`/1d`)を使う。5 時間枠のグラフは常に `h1`(1 時間前基準、`/1h`)
- 直近基準で予測できない場合(増加なし・基準の記録なし)は、現在値の水平線(点線)のみ描く。起点は基準時刻(無ければ最新の記録)、終点は表示右端とリセット時刻の早いほう。ラベルは出さず、ツールチップに理由

### 6.3 枠の期間 (windows)

- 使用率が 0% より大きい記録のリセット時刻ごとに、`[リセット時刻 − 枠の長さ, リセット時刻]` を1つの枠とする(15 分以内のリセット時刻は同じ枠とみなす)
- 使用率 0% の記録だけの期間は枠に含めない(リセット時刻が後ろへずれるだけのため)
- 次の枠が期日前に始まった場合、`end` をその開始時刻にする(枠を重ねない)

## 7. エージェント別の違い

| 項目 | Claude Code | Antigravity |
| --- | --- | --- |
| `/usage` の出力 | テキスト `Current session: N% used · resets <月 日, 時刻 (TZ)>` など | TSV `<グループ>\t<種類>\t<残量%>\t<ISO8601 のリセット時刻>` |
| 値の意味 | 使用率 | 残量(使用率 = 100 − 残量) |
| 枠 | `session`(5h)、`week`(全モデル)、`weekAlt`(モデル別の週次。出力にある場合のみ) | `gemini_5h`、`gemini_week`、`gemini_argon_week`、`claude_gpt_5h`、`claude_gpt_week` |
| 記録のフィールド | `sessionPct/sessionResets`、`weekPct/weekResets`、`weekAlt{Pct,Label,Resets}` | `limits.<key> = {group, type, pct(残量), usedPct, reset}`、`tokens`(区間の合計) |
| リセット時刻の解析 | `"Oct 19, 7am (Asia/Tokyo)"` を JST 固定で変換。年は記録時刻の年 | `Date.parse(ISO8601)` |
| 解析できなかったとき | 過去の値で記録する。過去の記録も無ければ exit 1 | 1 行も取れなければ記録せず exit 1。`sample_error.log` に追記 |
| トークンの集計元 | `C:\Users\kyoya\.claude\projects\**\*.jsonl` | `C:\Users\kyoya\.gemini\antigravity-cli\brain\<cid>\.system_generated\logs\transcript.jsonl` と T3 Code の `antigravity-acp\brain` |
| 集計する行 | `usage` を持つ行。`<synthetic>` は除外 | `type == "PLANNER_RESPONSE"`。合計 0 は除外 |
| 重複判定キー | `requestId` + `message.id` + `JSON(usage)` | `cid` + `step_index` + `created_at` |
| トークン種別 | `input`、`cacheCreate`、`cacheRead`、`output` | `input`、`cacheRead`、`output` |
| モデル・Effort の取得 | 行の `model`、`effort` / `perTurnEffort` | transcript の `Model Selection` → T3 Code の `statev2.sqlite` → 親会話から継承(最大 5 段) |
| 追加の集計 | `weekCap`(週次上限トークンの推定。`{tokens, used, pct, start, end}`、tokens = used ÷ (pct/100)。パネルでは未使用) | 過去の記録の `byModel` が無いか `unknown` を含む場合、セッションログから再計算 |
| フックの標準出力 | なし | `{"decision":""}` |
| パネルの localStorage キー | `usage*` | `agyUsage*` |

## 8. パネル (HTML)

- 静的ファイル。`usage_data.js` を `<script>` で読み込み、HTML は直接編集する
- 表示中は 30 秒(`INTERVAL_MS`)ごとに `usage_data.js` を読み直して再描画する。ページはリロードしない。非表示の間は止め、タブに戻ったら更新する
- グラフ: 使用率の推移(現在値、残り時間 `<残量>% /<残り時間>` 🤖[表示位置変更]、100% 到達予測、更新までの期間 (例: 1h23m、過去は「〜前」。時刻はホバー表示) 🤖[表記変更])、トークン使用量(モデル別 / Effort 別 / モデル × Effort 別、累積 / 1 時間あたり 🤖[全系列を個別分類・その他集約なし・--s1〜--s20循環])
- 表示範囲: 1h / 5h / 12h / 24h / 3d / 7d / 15d / 30d。範囲・凡例・モードは localStorage に保存する
- 開き方: `mise run claude-panel` / `agy-panel`(`C:\Users\kyoya\projs\samples\2026\open-panel.mjs` で既定ブラウザを起動)

## 9. 制約

- 採取のたびに `<cli> -p "/usage"` を1回実行する(Claude Code は登録した `UserPromptSubmit` と `Stop` の両方で動く)
- 割合はトークン数で計算しており、料金や利用上限の消費率とは一致しない
- 予測と `weekCap` は推定値(使用率が整数に丸められているため誤差あり)
