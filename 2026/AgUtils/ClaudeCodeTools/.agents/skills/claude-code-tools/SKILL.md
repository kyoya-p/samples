---
name: claude-code-tools
description: >-
  Claude Code の使用率（5時間枠・週次）採取やトークン集計、HTML パネル運用ツールの運用・保守手順。
  ClaudeCodeTools の更新、データ更新、サンプリング、フック設定の確認を行う際に使用する。
---

# Claude Code Tools 運用スキル

Claude Code の使用状況（5時間枠・週次・モデル別トークン）を追跡・可視化するツールの運用・保守ガイド。

## ディレクトリ構成
- リポジトリ: `2026/AgUtils/ClaudeCodeTools`（`AgUtils` 配下。旧 `2026/ClaudeCodeTools` から移動）
- [usage_hook.js](../../../usage_hook.js): Stop フック入口（10分間隔／リセット時のみ追記判定、`usage_data.js` 更新）
- [usage_sample.js](../../../usage_sample.js): `claude -p "/usage"` の結果および `~/.claude/projects` ログを集計し追記（欠損枠は直近の既知値を自動継承）
- [usage_panel.js](../../../usage_panel.js): 集計データを自動更新用データ (`usage_data.js`) に書き出す（HTML は書き出さない）
- [claude-panel.html](../../../claude-panel.html): HTML パネル（静的ファイル・git管理下。直接編集する。動的生成しない）
- `~/.claude/usage/usage_data.js`: 自動更新用データ（生成物。リポジトリには置かない）
- `~/.claude/usage/usage_samples.jsonl`: 採取ログデータ（git管理外）
- [README.md](../../../README.md): 仕様・フック設定手順
- 🤖 [LLM_UsagePanel_Spec.md](../../../../LLM_UsagePanel_Spec.md): Claude/Agy 共通仕様書（2026-12-13 作成。配置・再帰防止・記録条件・usage_data.js・予測・エージェント別差分）

## 🤖 配置（2026-12-09〜: コードの配置場所に依存しない）
- 実行時のファイルはすべて `~/.claude/usage/` に置く。リポジトリのコード（`2026/AgUtils/ClaudeCodeTools`）はソース。
  - `~/.claude/usage/bin/`: `usage_hook.js` / `usage_sample.js` / `usage_panel.js` のコピー（hook はここから起動）
  - `~/.claude/usage/claude-panel.html`: パネル HTML のコピー。`usage_data.js` も同じ場所に生成（`usage_panel.js` の `outPath` はホームディレクトリ相対）
  - `~/.claude/usage/usage_samples.jsonl` / `latest_usage.txt` / `usage_hook.log` / `.usage_hook.lock`
- 配置と登録: `2026/AgUtils/usage-install.mjs`（`mise run on-hooks` / `claude-hook` / `agy-hook` / `t3code-hook` から呼ぶ）。コピー → hook 登録（コマンドは `node ~/.claude/usage/bin/usage_hook.js` の絶対パス）→ `usage_data.js` 生成。再実行しても重複しない。
- **コード（HTML・JS）を更新したら `mise run on-hooks` を再実行**してホームディレクトリ側へ反映する。コードを移動しても hook・パネルの URL・データは変わらない。
- パネルを開く: `mise run claude-panel`（`node open-panel.mjs ~/.claude/usage/claude-panel.html`）。
- 確認（2026-12-09）: 別フォルダから `node ~/.claude/usage/bin/usage_hook.js` を実行 → `latest_usage.txt` 更新、エラーログ追記なし。両パネルともホームディレクトリ側の HTML で表示。

## パネル仕様
- **カード配置順**（上から）: 週次（7d）→ 5時間枠（5h）→ 使用量。
- **更新（リセット）ラベル & セッション枠三角形**（🤖 2026-12-15 更新）: 更新ラベルは現在時刻基準の期間表記 (`fmtDelta`: 未来は `1h23m` 等、過去は `〜前`、`<title>` ホバーで絶対時刻表示、`現在` ラベルはグラフ最上部 `PT - 1`) とし、週次グラフでは 1 行分（16px）上へ配置して到達予測ラベルとの重なりを避ける。セッション枠三角形 (`tri`) は `fill-opacity="0.13"`、5h グラフも `triCol: 'var(--wk)'`（週次と同色）で描画する。
1. **5時間枠 残量／使用率（%）**
   - 残り時間バッジ（`#rem-5h`）と現在残量（`#now-5h`: `% /5h`、20%未満で橙・10%未満で赤）をカードヘッダーに配置
   - 予測線（`#chk-proj` ON 時）: 枠開始基準（破線 `5 4`）＋ **1時間前基準**（点線 `1 3`）
   - 表示範囲切替（1h〜30d、`localStorage` に保存）
2. **週次 残量／使用率（%）**
   - 残り時間バッジ（`#rem-1w`）と現在残量（`#now-1w`: `% /7d`）をカードヘッダーに配置
   - 予測線（`#chk-proj` ON 時）: 枠開始基準（破線 `5 4`）＋ **1日前（24時間前）基準**（点線 `1 3`。表示期間が3d(72h)以下の間は**1時間前基準**に切替。1時間前基準は HTML 側 `at1h` で計算し、起点は「現在時刻の1時間前（now-1h）の値（前後サンプルの線形補間、枠開始=0%）」。最新サンプルが1時間より古い場合は描かない。🤖 直近1時間に使用率が増えていない（整数%が不変、増加率 0）場合も `t100=null` となり、予測線・右端の残り時間ラベルとも描かない＝仕様どおり。2026-12-13 確認: 3d 表示で週次 52%／Alt 87% が1時間不変のため非表示）
   - 🤖 予測できない場合（増加なし・基準の記録なし）は、現在値の水平線（点線 `1 3`）のみ描く。起点は基準時刻（無ければ最新記録）、終点は表示右端とリセットの早いほう。ラベルなし、ツールチップに理由（2026-12-13）
   - 🤖 **Fable (`weekAlt`) 表示・予測**（2026-12-11）: 7d グラフで `showAlt` ON 時、`altLine()` が紫（`--s7`）で階段線・未測定区間・現在位置点滅マーカー（`pulseAt`）を描画し、`PROJ.weekAlt` の予測線（`/7d` と `/1d` or `/1h`）と 0% 到達マーカーも描画する。
   - 🤖 **0% 到達予測ラベル (`hit100All`)**（2026-12-11）: 現在時刻からの残時間（`fmtRem`: `2d5h`, `16h0m`, `1d0h`, `35m` — 下位 `0` を省略しない）＋末尾に基準期間（`/7d`, `/5h`, `/1d`, `/1h`）を表示し、`<text>` 内 `<title>` でホバー時に絶対時刻をポップアップ表示。全系列の予測ラベルと更新予定ラベルの衝突を避け、左右向きと最大 5 段の Y レーンを動的に選択する。
   - ドットなし折れ線グラフ（階段状、`stepPts` 補正）
- 🤖 `usage_data.js` の `weekCap`（週次上限トークン推定 = 週枠内トークン ÷ 週次使用率。`{tokens, used, pct, start, end}`）は `usage_panel.js` が出力するのみで、`claude-panel.html` では未参照（2026-12-13 確認）
3. **使用量（トークン）**
   - 「モデル別」「Effort別」「モデル×Effort別」および「/時」「/日」「/ログ」の切り替え
   - 下部凡例ボタン（`.cl-toggle`）に表示期間内の合計トークンを表示（ツールチップに平均レート併記）、クリックでモデル／系列ごとの表示／非表示をトグル可能（`localStorage` に保存）
   - 🤖 全系列を個別分類（「その他」集約なし、色トークン `--s1`〜`--s20` を循環）
- **自動更新**: 画面アクティブ時（表示中）に 30 秒間隔で `usage_data.js?t=...` を読み直して再描画（非アクティブ時は停止、復帰時に自動更新）。起動時にも 1 回読み込む。
- **データの持ち方**: HTML にデータを埋め込まない。`let D = {};` のまま `usage_data.js`（`window.__USAGE = ...`）から読む。`usage_data.js` が無い場合は値が `-` になる（古い値は出ない）。

## 表示仕様（チャート共通）
- **編集先**: `claude-panel.html` は静的ソース。直接編集する（動的生成しない）。`usage_data.js` のみ生成物で、`usage_panel.js` が hook 経由で書き出す（直接実行不可）。
- **HTML の書き出し禁止**: `usage_panel.js` は HTML を書き出さない（`renderHtml` / `forceHtml` は廃止）。データは `usage_data.js` のみ。
- **配色**: ライトのみ（ダーク定義なし）。色は `:root` のトークン（週次は `--wk`）を使い、直書きしない。
- **グラフ内フォントサイズ**: SVG グラフ内の `<text>` 要素（軸目盛・現在時刻・更新時刻・予測到達時刻）は視認性のため `font-size="15"`（従来の `10` の 1.5 倍）で統一する。
- 🤖 **点滅マーク（最新ログマーカ）**: 表示中（最新サンプルから 30 分以内）は常に大サイズ（`r="6"`, 半径 5〜13、線幅 3）で点滅、30 分超は非表示（2026-12-11 修正：15 分での縮小を廃止）。
- 🤖 **X軸目盛の密度**: 刻み候補は 10m〜12h / 1d / 2d / 3d / 5d / 7d / 14d / 月。目盛数上限は、日時ラベル（刻み 1 日未満）が残量推移 6・使用量 4、日付のみラベル（刻み 1 日以上）が残量推移 10・使用量 8（7d 表示で 1 日間隔）。
- **表示範囲**: 幅は選択値（`5h` なら 5 時間）に固定。現在時刻を x 軸の 30〜70% に収めつつ、次の更新時刻を右端に寄せる。更新時刻が無い場合は現在 = 50%。
- **折れ線**: 使用率が下がった点（リセット）で線を分割し、枠をまたぐ補間線を引かない。変化点まで水平に進み、変化点で垂直に移動する階段状（`stepPts`）。
- **クリップ**: プロット領域のクリップは全高（`H`）。0% の点・線が軸上で切れないようにする。
- **ドラッグ横スクロール（使用率グラフ）**: `pointerdown/move/up` で表示幅を保ったまま全体範囲内を移動。`user-select: none` と `selectstart` 抑止で文字選択を防ぐ。`touch-action: pan-y`。
- **リセット済み枠・未使用枠**: 更新時刻を過ぎた枠は、背景帯・予測線・100% 到達マーカーを描かない。また使用が発生していない（使用率 `0%`／残量 `100%` の）枠は、過去枠・現在枠ともに背景ハイライト帯を描画しない。
- **残り時間**: 1 時間未満は分（`33m`）表示。
- **mise タスク**（`2026/mise.agents.toml` および `ClaudeCodeTools/mise.toml`）:
  - `mise run claude-panel` = ブラウザ起動のみ、`mise run agents-panel`（= `agents-panels`）= Agy・Claude 両パネル。
  <!-- 🤖 AI更新(2026-12-03): hook タスクは 2026/mise.agents.toml のみに集約 -->
  - 🤖 hook タスクは `2026/mise.agents.toml` のみで定義（`2026/mise.toml` の `[task_config] includes`）。ClaudeCodeTools / AgyTools 内からも同じ定義で実行される（サブディレクトリの `mise.toml` に hook タスクを置かない）。
  - 🤖 `mise run on-hooks`（エイリアスなし、`2026/mise.agents.toml`）= `agy-hook` + `claude-hook` + `t3code-hook`（2026-12-15 `enable-hook` を統合・廃止、`2026/AgUtils/mise.toml` 削除）。2026-12-09 実行: `~/.claude/settings.json`・`~/.gemini/config/hooks.json` とも実行前と差分なし（登録済み・重複なし）。新しいマシンでは `2026` で `mise trust` が必要。
  - 🤖 `mise claude-hook` = `~/.claude/settings.json` の `UserPromptSubmit` と `Stop` の両方に `usage_hook.js` を登録（`async: true`, `timeout: 300`、既存の `usage_hook.js` エントリを置換し重複しない。Claude Code CLI および T3 Code 内 Claude Agent で共通動作）。
- **ホイール（全グラフ）**: 下=隣の広い範囲、上=隣の狭い範囲へ切り替え。右端（終端時刻）は変えない。`preventDefault` のためグラフ上のページスクロールは止まる。

## 枠情報の継続・欠損補完
- `claude -p "/usage"` の出力で一時的に特定の枠情報（5時間枠・週次など）が欠落した場合でも、直近のサンプルで記録された最新値を自動的に引き継いで保存する。
- `usage_data.js` 生成（`usage_panel.js`）時も、過去サンプルの欠損値に対して前方補完（forward-fill）を適用し、グラフの連続性を保持する。

## 実行制限（重要）
- `usage_sample.js` と `usage_panel.js` は先頭で `if (!process.env.USAGE_GATE) process.exit(0);` により、hook（`usage_hook.js`、`USAGE_GATE=1` を設定）経由以外の直接実行を即停止する。手動実行・mise タスクからの実行は不可。
- 🤖 Chrome 拡張機能（`ChromeExt/ChromeUsagePanel`）は不要として廃止（2026-12-04）。Usage ツールは拡張機能に依存せず、hook・`usage_data.js`・静的 HTML で完結する。
- HTML（`claude-panel.html`）は静的ファイル。変更は直接編集し、動的生成しない。

## 基本操作

### 1. フックの有効化
```powershell
mise run on-hooks
```
🤖 Agy・Claude・T3 Code を登録。Claude のみなら `mise claude-hook`（`UserPromptSubmit` + `Stop`）。

### 2. 使用率サンプリング
直接実行不可。`USAGE_GATE` がない `usage_sample.js` は即終了する。hook（`usage_hook.js`）経由でのみ追記される。

### 3. データ（usage_data.js）の更新
直接実行不可（`USAGE_GATE` がない `usage_panel.js` は即終了）。hook 経由で、採取が追記された時のみ `usage_data.js` を書き出す。HTML は静的ファイルのため再生成不要（変更時は `claude-panel.html` を直接編集）。`mise.toml` の `start-claude-usage` はパネル表示のみ。

### 3a. 表示の検証（headless Chrome）
実ブラウザで値を確認する手順。ブラウザの見た目と食い違う場合は、まず HTML と `usage_data.js` の状態を確認する。
- Chrome: `"C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new --disable-gpu --no-sandbox --virtual-time-budget=10000 --dump-dom "file:///C:/.../claude-panel.html"`（`file:///` の後は Windows 形式の絶対パス。`/c/...` 形式は不可）
- 値の確認: 検証用コピーに `setTimeout` で `document.title` に `now-5h` / `now-1w` の値を入れて `--dump-dom` の出力から読む。
- 注意: 描画は数秒遅れる。使用量チャートは 3 秒では空に見えるため、10〜45 秒の仮想時間で確認する。
- 検証は一時コピー（scratchpad）で行い、リポジトリ内の HTML を書き換えない。
- 🤖 予測線などSVG要素の確認（2026-12-13）: 検証用コピーの `<head>` 直後に、表示範囲と予測表示を localStorage に設定し（`localStorage.setItem('usageRange:usage-chart-1w','3d')`、`'usageShowProj','1'`）、8 秒後に `#usage-chart-1w line title` のテキストを `document.title` に入れるスクリプトを挿入 → `--dump-dom` の `<title>` を読む。`--user-data-dir` も scratchpad に置く（既定プロファイルの localStorage と混ざらない）。Playwright は不要

### 4. フックの動作確認・排他制御
```powershell
node AgUtils/ClaudeCodeTools/usage_hook.js
```
- **排他制御**: `fs.openSync(lock, 'wx')` によるアトミックロック（`.usage_hook.lock`）。複数エージェントが同時に `Stop` しても多重実行されず安全に1プロセスのみが採取を行う（5分以上経過した古いロックは自動解除）。
- **エラーログ**: `~/.claude/usage/usage_hook.log`（採取データ・ロックも `~/.claude/usage/` に置く）
- **再帰防止フラグ**: `USAGE_SAMPLING=1`
- **発火条件**: Stop は応答ターン完了ごと。前回追記から 10 分未満かつ使用率が減っていなければ追記しない（フック失敗ではない）。

## 実装・運用上の注意点
- **環境非依存**: ユーザーディレクトリ（`os.homedir()`）を動的に解決し、特定環境（ユーザー名など）をハードコードしない。
- **データ埋め込み禁止**: `claude-panel.html` にデータを埋め込むと、再読込されず古い値のまま表示される（2026-11-19 の不具合）。データは必ず `usage_data.js` から読む。
- **mise の実行場所**: `start-claude-usage` は `ClaudeCodeTools/mise.toml` にある（開くのは `~/.claude/usage/claude-panel.html`）。配置したフォルダごとに `mise trust` が必要。`AgyTools` 側のタスク（`start-agy-usage`）と混同しない。`mise -C <dir>` の相対パスは実行中のフォルダ基準で解決されるため、絶対パスを推奨。
- **Stop フック設定**: `usage_sample.js` を直接 Stop フックに登録しないこと（`claude -p` が Stop を再帰呼出しするため、必ず `usage_hook.js` を経由する）。
- 🤖 **Windows DOS 窓抑止**（2026-12-11）: `usage_hook.js` の `execFileSync` および `usage_sample.js` の `execSync('claude -p "/usage"')` には `windowsHide: true` を付与し、GUI 親プロセスからの実行時にコンソールウィンドウが開くのを抑止する。


## 🤖 7d グラフのモデル別週次枠（2026-12-10）
- `/usage` の `Current week (Fable)` は `usage_samples.jsonl` に `weekAltPct` / `weekAltLabel` / `weekAltResets` として記録済み。`claude-panel.html` の 7d グラフに紫の線（`--s7`）で重ねて表示する。
- 表示切替: 7d グラフ下の凡例のチップをクリック（使用量グラフの凡例と同じ `cl-toggle`。`localStorage` の `usageShowAlt`、既定は表示）。リセットボタンで既定に戻る。
- 採取できず前の値を引き継いだ記録（`weekAltResets` が記録時刻より前）は描かない。例: 12/08〜12/10 の記録は `76|Fable|Nov 23, 7am` のまま引き継がれていた。
- 公式ヘルプの記述: Max は "a weekly usage limit that applies across all models, and a separate weekly limit for Fable"（support.claude.com/en/articles/11049741）。Fable は "draw from your plan's regular weekly usage limits"（同 15424964）。引用は WebFetch 経由で原文との完全一致は未検証。

## 🤖 5時間セッション枠の仕様・開始時期調整・`/usage` 出力追記（2026-12-26）
- **5時間枠の開始タイミング**: リセット後の初回メッセージ送信時刻を起点とするローリング 5 時間方式（固定時刻リセット・手動リセット設定なし。`/clear` や端末再起動ではリセットされず、Claude Code / claude.ai / Desktop / モバイルで共通枠。外部ドキュメント確認）。
- **開始時期をずらす手順**: リセット時刻経過後、希望の開始時刻まで全クライアントで送信を控え、希望時刻に初回 1 通を送信する（定時固定したい場合は希望時刻に軽量プロンプトを 1 回自動送信するタスク化）。
- **`latest_usage.txt` の追加出力（2026-12-26 確認）**: `Current session` / `Current week (all models)` / `Current week (Fable)` に加え、`What's contributing to your usage?`（`Last 24h` / `Last 7d` のリクエスト数・セッション数・内訳）が含まれる。
