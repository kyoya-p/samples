---
name: agy-tools
description: >-
  Google Antigravity (agy) および T3 Code (antigravity-acp) の使用率（5時間枠・週次、および Gemini 4 Argon 週次）採取やトークン集計、HTML パネル運用ツールの運用・保守手順。
  AgyTools の更新、データ更新、サンプリング、フック・モデル解決の確認を行う際に使用する。
---

# AgyTools 運用スキル

Google Antigravity (`agy`) および T3 Code (`antigravity-acp`) の使用状況（5時間枠・週次・別枠の Gemini 4 Argon 週次・モデル×Effort 別トークン）を追跡・可視化するツールの運用・保守ガイド。

## ディレクトリ構成
- リポジトリ: `2026/AgUtils/AgyTools`（`AgUtils` 配下。旧 `2026/AgyTools` から移動）
- [usage_hook.js](../../../usage_hook.js): Stop フック入口（`{"decision":""}` の標準出力、10分間隔／リセット時のみ追記判定、追記時のみ `usage_data.js` 更新、`process.exit(0)` による確実な終了、mise shim `node.exe` 自動検出）
- [usage_sample.js](../../../usage_sample.js): `agy -p "/usage"` の結果および各 `brain` ログを集計し追記（欠損枠は直近の既知値を自動継承）
- [usage_panel.js](../../../usage_panel.js): 集計データを自動更新用データ (`usage_data.js`) に書き出す（HTML は書き出さない）（3パネル構成、全系列トグル表示、欠損値 forward-fill、過去サンプルの `unknown` 再解決）
- [agy-panel.html](../../../agy-panel.html): HTML パネル（静的ファイル・git管理下。直接編集する。動的生成しない）
- `~/.gemini/usage/usage_data.js`: ブラウザ再読込なしの 30 秒自動更新用データ (`window.__USAGE = ...`)（生成物。リポジトリには置かない）
- 採取データ・ログ配置先（`~/.gemini/usage/`・git管理外）:
  - `usage_samples.jsonl`: 採取データ（1行 = 1サンプリング）
  - `.usage_hook.lock`: 同時実行防止ロック（5分以上前の古いロックは無視）
  - `usage_hook.log`: フック実行エラーログ
- [README.md](../../../README.md): 仕様・フック設定手順
- 🤖 [LLM_UsagePanel_Spec.md](../../../../LLM_UsagePanel_Spec.md): Claude/Agy 共通仕様書（2026-12-13 作成。配置・再帰防止・記録条件・usage_data.js・予測・エージェント別差分）

## 🤖 配置（2026-12-09〜: コードの配置場所に依存しない）
- 実行時のファイルはすべて `~/.gemini/usage/` に置く。リポジトリのコード（`2026/AgUtils/AgyTools`）はソース。
  - `~/.gemini/usage/bin/`: `usage_hook.js` / `usage_sample.js` / `usage_panel.js` のコピー（hook はここから起動）
  - `~/.gemini/usage/agy-panel.html`: パネル HTML のコピー。`usage_data.js` も同じ場所に生成（`usage_panel.js` の `outPath` はホームディレクトリ相対）
  - `~/.gemini/usage/usage_samples.jsonl` / `latest_usage.txt` / `usage_hook.log` / `.usage_hook.lock`
- 配置と登録: `2026/AgUtils/usage-install.mjs`（`mise run on-hooks` / `claude-hook` / `agy-hook` / `t3code-hook` から呼ぶ）。コピー → hook 登録（コマンドは `node ~/.gemini/usage/bin/usage_hook.js` の絶対パス）→ `usage_data.js` 生成。再実行しても重複しない。
- **コード（HTML・JS）を更新したら `mise run on-hooks` を再実行**してホームディレクトリ側へ反映する。コードを移動しても hook・パネルの URL・データは変わらない。
- パネルを開く: `mise run agy-panel`（`node open-panel.mjs ~/.gemini/usage/agy-panel.html`）。
- 確認（2026-12-09）: 別フォルダから `node ~/.claude/usage/bin/usage_hook.js` を実行 → `latest_usage.txt` 更新、エラーログ追記なし。両パネルともホームディレクトリ側の HTML で表示。

## パネル仕様（3パネル構成）
- **カード配置順**（上から）: 週次（7d）→ 5時間枠（5h）→ 使用量。
- **更新（リセット）ラベル & セッション枠三角形**（🤖 2026-12-15 更新）: 更新ラベルは現在時刻基準の期間表記 (`fmtDelta`: 未来は `1h23m` 等、過去は `〜前`、`<title>` ホバーで絶対時刻表示) とし、週次グラフでは基準位置を 1 行分（16px）上へ上げつつ、`現在` ラベル（グラフ最上部 `PT - 1`）や他系列の更新ラベルと重なる場合は左右反転または下方向（`+16px` ずつ最大 6 段）へ自動回避する (`resetLbls`)。セッション枠三角形 (`tri`) は `fill-opacity="0.13"`、5h グラフも `triCol: 'var(--wk)'`（週次と同色）で描画する。
1. **5時間枠 残量／使用率（%）**
   - 系列: `Gemini Models`（デフォルト表示）、`Claude & GPT`（デフォルト非表示）
   - 残り時間バッジ（`#rem-5h`）と現在残量（`#now-5h`: `100% /5h`、20%未満で橙・10%未満で赤）をカードヘッダーに配置
   - 予測線（`#chk-proj` ON 時）: 枠開始基準（破線 `5 4`）＋ **1時間前基準**（点線 `1 3`）
   - 凡例クリックで各系列の表示／非表示をトグル可能（`localStorage` に保存、`#now-5h` も表示中の系列に連動）
2. **週次 残量／使用率（%）**
   - 系列: `Gemini 4 Argon`（デフォルト表示）、`Gemini Models`（デフォルト表示）、`Claude & GPT`（デフォルト非表示）
   - 残り時間バッジ（`#rem-7d`）と現在残量（`#now-7d`: 表示中系列の最小残量 `% /7d`）をカードヘッダーに配置
   - 予測線（`#chk-proj` ON 時）: 枠開始基準（破線 `5 4`）＋ **1日前（24時間前）基準**（点線 `1 3`。表示期間が3d(72h)以下の間は**1時間前基準**に切替。1時間前基準は HTML 側 `at1h` で計算し、起点は「現在時刻の1時間前（now-1h）の値（前後サンプルの線形補間、枠開始=0%）」。最新サンプルが1時間より古い場合は描かない。🤖 直近1時間に使用率が増えていない（整数%が不変、増加率 0）場合も `t100=null` となり、予測線・右端の残り時間ラベルとも描かない＝仕様どおり。2026-12-13 確認: 3d 表示で週次 52%／Alt 87% が1時間不変のため非表示）
   - 🤖 予測できない場合（増加なし・基準の記録なし）は、現在値の水平線（点線 `1 3`）のみ描く。起点は基準時刻（無ければ最新記録）、終点は表示右端とリセットの早いほう。ラベルなし、ツールチップに理由（2026-12-13）
   - 🤖 **0% 到達予測ラベル (`hitMarkers`)**（2026-12-11）: `系列略称 + 残時間`（`fmtRem`: `2d3h`, `16h0m`, `1d0h`, `35m` — 下位 `0` を省略しない）＋末尾に基準期間（`/7d`, `/5h`, `/1d`, `/1h`）を表示し、`<text>` 内 `<title>` でホバー時に絶対時刻をポップアップ表示。全系列の予測ラベルと更新予定ラベルの衝突を避け、左右向きと最大 5 段の Y レーンを動的に選択する。
   - 凡例クリックで各系列の表示／非表示をトグル可能（`localStorage` に保存、`#now-7d` も表示中の系列に連動）
3. **使用量（トークン）**
   - 積み上げ棒グラフ（「モデル別」「Effort別」「モデル×Effort別」の軸切替 + 「/時」「/日」「/ログ」モード + 時間範囲選択）
   - 凡例は表示期間内の合計トークンを表示（ツールチップに平均レート併記）、各項目クリックで表示／非表示をトグル可能
   - 🤖 全系列を個別分類（「その他」集約なし、色トークン `--s1`〜`--s20` を循環）
- **自動更新**: 画面アクティブ時（`visibilityState === 'visible'`、ドラッグ中でないとき）に 30 秒間隔で `usage_data.js?t=...` を `<script>` 読み込みし、`render()` で再描画（`file://` でもページリロード不要・スクロールや選択状態を維持、非アクティブ復帰時にも経過していれば即時更新）。起動時にも 1 回読み込む。
- **データの持ち方**: HTML にデータを埋め込まない。`let D = {};` のまま `usage_data.js`（`window.__USAGE = ...`）から読む。`usage_data.js` が無い場合は値が `-` になる。
- **HTML の書き出し禁止**: `usage_panel.js` は HTML を書き出さない（`renderHtml` / `forceHtml` は廃止）。データは `usage_data.js` のみ。

## ログ収集元とモデル・Effort 解決 (`getBrainDirs` / `loadT3ModelResolver`)
`usage_sample.js` と `usage_panel.js` の双方が同じ解決ロジックを持つ（変更時は両方を同期すること）。
1. **ログ収集元 (`getBrainDirs`)**:
   - `agy` CLI: `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl`
   - T3 Code (`antigravity-acp`): `~/.t3/userdata/providers/antigravity/*/antigravity-acp/brain/*/.system_generated/logs/transcript.jsonl`
2. **モデル・Effort 解決の優先順**:
   - `transcript.jsonl` 内の `Model Selection` メッセージ（`MODEL_RE`）
   - T3 Code セッション等、`Model Selection` が無い場合は `loadT3ModelResolver()` で `~/.t3/userdata/statev2.sqlite`（Node 組み込み `node:sqlite` の `DatabaseSync` を `readOnly: true` で参照）と `~/.t3/userdata/model-manifest.json` を突き合わせる:
     - `orchestration_v2_projection_provider_threads` (`nativeThreadRef.nativeId` → `thread_id` / `provider_thread_id`)
     - `orchestration_v2_projection_runs` (`requested_at`〜`completed_at` 区間ごとの `modelSelection.model` と `options` の `thinking_level`)
     - `orchestration_v2_projection_threads`（run が見つからない場合のフォールバック）
   - SQLite に一致が無い場合は、プロンプト内の `<runtime_info>` 文（`through the Antigravity harness, as <slug>.` / `HARNESS_MODEL_RE`）やサブエージェント親スレッド（`parentOf[cid]`）をたどって解決する。
3. **既存キャッシュ行の自動修復（`usage_panel.js`）**:
   - `usage_samples.jsonl` 内の既存 `byModel` に `unknown`（モデルまたは `effort.unknown`）が残っている行も、`usage_data.js` 生成時に最新の `rows` から `from < ts <= to` で再計算して上書き表示する（過去の `unknown` を残さない）。

## 表示仕様（チャート共通）
- **編集先**: `agy-panel.html` は静的ソース。直接編集する（動的生成しない）。`usage_data.js` のみ生成物で、`usage_panel.js` が hook 経由で書き出す（直接実行不可）。
- **配色**: ライトのみ（ダーク定義なし）。色は `:root` のトークン（`--s1`〜、週次系は `--wk`）を使い、直書きしない。
- **グラフ内フォントサイズ**: SVG グラフ内の `<text>` 要素（軸目盛・現在時刻・更新時刻・予測到達時刻）は視認性のため `font-size="15"`（従来の `10` の 1.5 倍）で統一する。
- 🤖 **点滅マーク（最新ログマーカ）**: 表示中（最新サンプルから 30 分以内）は常に大サイズ（`r="6"`, 半径 5〜13、線幅 3）で点滅、30 分超は非表示（2026-12-11 修正：15 分での縮小を廃止）。
- 🤖 **X軸目盛の密度**: 刻み候補は 10m〜12h / 1d / 2d / 3d / 5d / 7d / 14d / 月。目盛数上限は、日時ラベル（刻み 1 日未満）が残量推移 6・使用量 4、日付のみラベル（刻み 1 日以上）が残量推移 10・使用量 8（7d 表示で 1 日間隔）。
- **表示範囲**: 幅は選択値（`5h` なら 5 時間）に固定。現在時刻を x 軸の 30〜70% に収めつつ、次の更新時刻を右端に寄せる。更新時刻が無い／未採取の枠は現在 = 50%。
- **折れ線**: 値が下がった点／増加・リセット点で境界を意識し、枠をまたぐ誤補間を引かない。変化点まで水平に進み、変化点で垂直に移動する階段状（`stepPts`）。
  <!-- 🤖 AI追記: 未測定区間の半透明系列色仕様 -->
  - 最終サンプル点から現在時刻 `now` までのデータ未取得区間は、実績線と分離して元と同じ系列色＋半透明（`stroke-opacity="0.3"`）で描画する（`ClaudeCodeTools` 側と同期）。
- **クリップ**: プロット領域のクリップは全高（`H`）。0% の点・線が軸上で切れないようにする。
- **ドラッグ横スクロール**: `pointerdown/move/up` で表示幅を保ったまま全体範囲内を移動。`user-select: none` と `selectstart` 抑止で文字選択を防ぐ。`touch-action: pan-y`。現在まで戻すと追従に戻り、範囲メニュー変更で現在に戻る。
- **リセット済み枠・未使用枠**: 更新時刻を過ぎて未採取の枠は、背景帯・予測線・100% 到達マーカーを描かず、バッジは `更新済・未採取`。使用が発生していない（使用率 `0%`／残量 `100%` のままの）枠は、API のリセット時刻が現在時刻に合わせてスライドするだけで実セッションが存在しないため、過去枠・現在枠ともに背景ハイライト帯を描画しない。
- **残り時間**: 1 時間未満は分（`33m`）や少数時間表示に対応。
- **mise タスク**（`2026/mise.agents.toml` および `AgyTools/mise.toml`）:
  - `mise run agy-panel` = ブラウザ起動のみ、`mise run agents-panel`（= `agents-panels`）= Agy・Claude 両パネル。
  - `mise run on-hooks` または `mise t3code-hook` / `mise agy-hook` = `~/.gemini/config/hooks.json` および T3 Code プロファイル（`~/.t3/userdata/providers/antigravity/*/config/hooks.json`）の両方に `Stop` フックを一括登録。
  <!-- 🤖 AI更新(2026-12-03): hook タスクは 2026/mise.agents.toml のみに集約 -->
  - 🤖 hook タスク（`on-hooks` / `agy-hook` / `claude-hook` / `t3code-hook`）は `2026/mise.agents.toml` のみで定義（`2026/mise.toml` の `[task_config] includes`）。AgyTools 内からも同じ定義で実行される（`AgyTools/mise.toml` に hook タスクを置かない）。
  - 🤖 `mise run on-hooks`（エイリアスなし、`2026/mise.agents.toml`）= `agy-hook` + `claude-hook` + `t3code-hook`（2026-12-15 `enable-hook` を統合・廃止、`2026/AgUtils/mise.toml` 削除）。Claude 側は `UserPromptSubmit` + `Stop`。2026-12-09 実行: `~/.claude/settings.json`・`~/.gemini/config/hooks.json` とも実行前と差分なし（登録済み・重複なし）。新しいマシンでは `2026` で `mise trust` が必要。
  - 🤖 `t3code-hook`（エイリアス `t3-hook` / `t3code-hooks`）は T3 Code プロファイルのみ登録し、`depends = ["claude-hook"]` で Claude のフックも登録する。
- **ホイール（全グラフ）**: 下=隣の広い範囲、上=隣の狭い範囲へ切り替え。右端（終端時刻）は変えない。`preventDefault` のためグラフ上のページスクロールは止まる。

## 枠情報の継続・欠損補完
- `agy -p "/usage"` の出力に特定モデル（例: 未使用モデルや別枠の `Gemini 4 Argon` 等）が含まれない場合、直近の過去サンプルから最後に記録された既知値（`lastKnownLimits`）を自動的に引き継いで保存する。
- `usage_data.js` 生成（`usage_panel.js`）時も、過去サンプルの欠損値に対して前方補完（forward-fill）を適用し、折れ線グラフの途切れを防止する。

## 実行制限（重要）
- `usage_sample.js` と `usage_panel.js` は先頭で `if (!process.env.USAGE_GATE) process.exit(0);` により、hook（`usage_hook.js`、`USAGE_GATE=1` を設定）経由以外の直接実行を即停止する。手動実行・mise タスクからの実行は不可。
- 🤖 Chrome 拡張機能（`ChromeExt/ChromeUsagePanel`）は不要として廃止（2026-12-04）。Usage ツールは拡張機能に依存せず、hook・`usage_data.js`・静的 HTML で完結する。
- HTML（`agy-panel.html`）は静的ファイル。変更は直接編集し、動的生成しない。

## 基本操作

### 1. フックの有効化
```powershell
mise run on-hooks
```
（または T3 Code 用のみなら `mise t3code-hook`）
🤖 `on-hooks` は Agy + Claude + T3 Code。Agy のみなら `mise agy-hook`。

### 2. 使用率サンプリング
直接実行不可。`USAGE_GATE` がない `usage_sample.js` は即終了する。hook（`usage_hook.js`）経由でのみ `~/.gemini/usage/usage_samples.jsonl` へ追記される。

### 3. データ（usage_data.js）の更新
直接実行不可（`USAGE_GATE` がない `usage_panel.js` は即終了）。hook 経由で、採取が追記された時のみ `usage_data.js` を書き出す。HTML は静的ファイルのため再生成不要（変更時は `agy-panel.html` を直接編集）。`mise.toml` の `start-agy-usage` はパネル表示のみ。
- 表示の検証は headless Chrome（`--virtual-time-budget` で仮想時間を進める）で行う。`file:///` は Windows 形式の絶対パスで指定する。検証は scratchpad の一時コピーで行い、リポジトリ内の HTML を書き換えない。
- 🤖 **Windows DOS 窓抑止**（2026-12-11）: `usage_hook.js` の `execFileSync` および `usage_sample.js` の `execSync('agy -p "/usage"')` には `windowsHide: true` を付与し、GUI 親プロセスからの実行時にコンソールウィンドウが開くのを抑止する。

### 3a. 🤖 表示の検証（headless Chrome、2026-12-13）
- 手順は ClaudeCodeTools skill の「3a. 表示の検証」と同じ（`chrome.exe --headless=new --disable-gpu --no-sandbox --virtual-time-budget=15000 --dump-dom "file:///C:/.../agy-panel.html"`、検証は scratchpad のコピーで）
- 🤖 予測線などSVG要素の確認（2026-12-13）: 検証用コピーの `<head>` 直後に、表示範囲と予測表示を localStorage に設定し（`localStorage.setItem('agyUsageRange:usage-chart-7d','3d')`、`'agyUsageShowProj','1'`）、8 秒後に `#usage-chart-7d line title` のテキストを `document.title` に入れるスクリプトを挿入 → `--dump-dom` の `<title>` を読む。`--user-data-dir` も scratchpad に置く（既定プロファイルの localStorage と混ざらない）。Playwright は不要

### 4. フックの動作確認・排他制御
```powershell
'{}' | node AgUtils/AgyTools/usage_hook.js
```
- **発火対象・排他制御の仕様**:
  - `~/.gemini/config/hooks.json`（CLI 用）および `~/.t3/userdata/providers/antigravity/<profile>/config/hooks.json`（T3 Code 用）の両方に登録することで、CLI でも T3 Code でもターン完了時に自動発火する。
  - `usage_hook.js` は `fs.openSync(lock, 'wx')` による**アトミックな排他ロック**を行うため、T3 Code 等で複数のサブエージェントや複数スレッドが同時に `Stop` しても多重実行されず安全に1プロセスのみが採取を行う（5分以上経過した古いロックは自動解除）。
  - `USAGE_GATE=1` により、**前回追記から 10 分経過またはリセット（残量増加）で `usage_samples.jsonl` のファイルサイズが変化したときだけ** `usage_panel.js` を実行する。

## 実装・運用上の重要事項
- **環境非依存**: ユーザーディレクトリ（`os.homedir()`）を動的に解決し、ハードコードしない。`node:sqlite` は Node 組み込みモジュールを使用する。
- **PATH 補完**: フック経由等で `agy` や `node` に PATH が通っていない場合に備え、`~/AppData/Local/mise/shims` 等を `PATH` 先頭へ補完する実装を維持する。
- **Stop フック契約**: 標準出力に `{"decision":""}` を出力し、`process.exit(0)` で確実に終了する。`usage_sample.js` を直接フックに登録してはならない（`agy -p` による無限再帰防止：`AGY_USAGE_SAMPLING=1`）。

## 🤖 クォータ・ログ確認メモ（2026-12-26）
- **同一 `reset` 日時での残量増加（実測）**: `~/.gemini/usage/usage_samples.jsonl` にて、`gemini_week` の `reset` が `2026-12-28T11:27:28Z` のまま `pct` が `91`（`2026-12-23T20:35:57Z`）→ `99`（`2026-12-25T20:43:22Z`）へ増加した記録あり。ローカルログ自体に理由の記録はなし（外部 Web 記事で 2026-12-24 頃の Google Antigravity 臨時クォータ補充報道あり）。
- **週次 0% 時の 5h 枠出力**: `latest_usage.txt`（2026-12-26 確認）では、`Claude and GPT models / Weekly Limit Remaining` が `0%` のとき `Five Hour Limit Remaining` は数値やリセット時刻ではなく `disabled` として出力される。
- **`usage_hook.log` の実態**: 残存ログは旧パス `C:\Users\kyoya\projs\samples\2026\AgyTools\usage_sample.js` 時代のエラー 3 件（2026-11-25〜26）のみで、現行配置（`~/.gemini/usage/bin/`）移行後のエラー記録なし。
