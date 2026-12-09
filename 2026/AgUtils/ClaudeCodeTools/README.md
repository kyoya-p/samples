# ClaudeCodeTools

> 🤖 2026-12-09〜: 実行時のファイルは `~/.claude/usage/` に配置する（`2026/AgUtils/usage-install.mjs`、`mise run on-hooks`）。hook は `~/.claude/usage/bin/usage_hook.js`、パネルは `~/.claude/usage/` の HTML と `usage_data.js`。コード更新後は `mise run on-hooks` を再実行。

Claude Code の使用率（5時間枠・週次）とモデル別トークン使用量を記録し、HTML パネルで表示するツール。

## ファイル


| ファイル                  | 役割                                                                          |
| --------------------- | --------------------------------------------------------------------------- |
| `usage_hook.js`       | Stop フックから呼ぶ入口。毎回 `usage_sample.js` を実行し、追記があれば `usage_data.js` を更新                      |
| `usage_sample.js`     | `claude -p "/usage"` の使用率と、セッションログのモデル別トークン使用量を `usage_samples.jsonl` に1行追記 |
| `usage_panel.js`      | `usage_samples.jsonl` とセッションログから `usage_data.js` を生成（HTML は動的生成しない） |
| `claude-panel.html`   | HTML パネル本体（git管理下。`usage_data.js` を読み込み表示）                               |
| `~/.claude/usage/usage_samples.jsonl` | 採取データログ（1行 = 1採取）。hook 生成物(`usage_hook.log`、`.usage_hook.lock`)も同ディレクトリ（git外） |


## 記録の条件

フック経由では、毎回 `/usage` を取得し、次のどちらかのときだけ追記する。

- 前回記録から10分以上経過
- 5時間枠または週次の使用率が前回より減少（リセット）

`usage_sample.js` と `usage_panel.js` は hook（`usage_hook.js`）が設定する `USAGE_GATE` がない場合、即終了する（直接実行不可）。

### 枠情報の継続（欠損補完）

`claude -p "/usage"` の出力に一時的に枠情報（5時間枠・週次など）が含まれない場合、直近のサンプルで記録された最新値を自動的に引き継いで保存します。
これにより、データ取得のタイミングによって枠情報が欠落してもグラフが途切れず、連続した推移を維持できます。
また、`usage_data.js` 生成時（`usage_panel.js`）にも過去サンプルの欠損値に対して同様の前方補完（forward-fill）が適用されます。

## 採取データの形式


```json
{
  "ts": "2026-10-14T06:25:29.318Z",
  "sessionPct": 11, "sessionResets": "Oct 14, 7:50pm (Asia/Tokyo)",
  "weekPct": 61, "weekResets": "Oct 19, 7am (Asia/Tokyo)",
  "from": "前回記録の ts",
  "byModel": {
    "claude-opus-5-5": { "req": 8, "total": 1046064, "input": 16, "cacheCreate": 17988, "cacheRead": 1017157, "output": 10903, "effort": { "medium": 1046064 } }
  }
}
```

- `byModel` は `from` 〜 `ts` の区間の増加分。2026-10-14 以前の行には無い
- トークン集計元: `~/.claude/projects/**/*.jsonl`。重複除外（`requestId` + `message.id` + `usage`）、`<synthetic>` 除外

## パネル

- 5時間枠・週次の使用率推移: 現在値と残り時間バッジ、100% 到達予測（枠開始基準、直近ペース基準: 5時間枠は1時間前・週次は1日前。週次グラフは表示期間が3d以下の間のみ1時間前）、更新時刻（週次グラフはドットを描画せず折れ線のみ）
- トークン使用量: 「モデル別」「Effort別」「モデル×Effort別」および「累積」「/時」を切り替えて積み上げエリアで表示。凡例ボタン（`.cl-toggle`）で系列ごとの表示／非表示をトグル可能
- 各グラフの表示範囲: 1h / 5h / 12h / 24h / 3d / 7d / 15d / 30d（ブラウザに保存、右端は枠の最終日時または100%到達日時の早いほう）
- 画面アクティブ時（表示中）に30秒間隔で `usage_data.js`（同じフォルダ = `~/.claude/usage/`）を読み直して再描画する。ページのリロードはしない（ドラッグ中・非表示中は停止、タブ復帰時に更新）。範囲・凡例の選択は localStorage から復元、横ドラッグ位置は再描画後も維持（範囲変更で解除）。`usage_panel.js` は `claude-panel.html` と `usage_data.js` を同時に出力する

## セットアップ

`~/.claude/settings.json` の Stop フックに登録する（async）。

```json
"Stop": [
  { "hooks": [ { "type": "command", "command": "node ~/.claude/usage/bin/usage_hook.js", "timeout": 300, "async": true } ] }
]
```

- `usage_sample.js` を Stop に直接登録しない（`claude -p` が Stop を再発火して無限再帰になる）
- 再帰防止は環境変数 `USAGE_SAMPLING`、同時実行防止は `.usage_hook.lock`、失敗は `usage_hook.log`

## Claude Code にフック設定を指示する場合

Claude Code に次のように指示する（パスは環境に合わせて置き換える）。

```text
~/.claude/settings.json の hooks.Stop に、次のコマンドを async で追加して。
  node ~/.claude/usage/bin/usage_hook.js
timeout は 300。既存の Stop フックは残すこと。
usage_sample.js を直接登録しないこと（claude -p が Stop を再発火して無限再帰になるため）。
追加後、JSON として読めることと、参照先ファイルが存在することを確認して。
```

- フック設定は Claude Code の `update-config` スキルが扱う。「Stop のたびに」のような自動実行は、メモリではなくフックで設定する必要がある
- 反映には `/hooks` を開くか、セッションの再起動が必要な場合がある
- 確認: 10分以上あけて応答を1回行い、`usage_samples.jsonl` の末尾に行が増えるかを見る

## 注意

- Stop のたびに `claude -p "/usage"` が1回走る
- 割合はトークン数ベースで、料金・利用上限の消費率とは一致しない
- HTML（`claude-panel.html`）は静的ファイルとして直接編集する。`usage_panel.js` は `usage_data.js` のみ書き出し、HTML は動的生成しない