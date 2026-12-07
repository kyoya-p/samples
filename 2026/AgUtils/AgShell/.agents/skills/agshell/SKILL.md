---
name: agshell
description: Rust製フック駆動対話シェル AgShell (コマンド履歴とカレントディレクトリから agy -p で作業意図と次コマンドをバックグラウンド推測・提案) の構成・ビルド・キー操作・フック仕様。AgShell の改修・ビルド・テスト時に参照。
generated: AI
update: 2026-12-05
---

<!-- 🤖 AI 生成: 2026-12-05 作成。2026/AgUtils/AgShell の実ソースコード・Cargo.toml・mise.toml に基づく -->

# agshell — Rust 製フック駆動対話シェル

過去のコマンド履歴とカレントディレクトリの状況から `agy -p` を使って現在の作業意図をバックグラウンド推測し、次に実行すべきコマンドを提案・挿入できるシングルバイナリ対話シェル。

## ディレクトリ・ツールチェーン構成

- ルート: `C:\Users\kyoya\projs\samples\2026\AgUtils\AgShell`
- `rust-toolchain.toml`: `1.99.1-x86_64-pc-windows-gnu`（Visual Studio Build Tools 不要）
- `Cargo.toml` 依存クレート: `regex-lite`, `serde`, `serde_json`, `unicode-width`

## ソースモジュール (`src/`)

- `main.rs`: CLI オプション解析（`--infer-only`, `--json`, `--model <name>`, `--no-ai`）
- `repl.rs` / `term.rs`: プロンプト直下のインライン提案表示、キー操作処理
  - `Ctrl+G`: 候補ピッカー開閉（`↑↓` / `1`〜`5` で選択、`Enter` で入力欄に挿入、`r` で再推測、`Esc` で閉じる）
  - `Ctrl+F` / `Alt+Right`: 先頭候補を入力欄へワンタッチ挿入
  - `Ctrl+R`: 統合履歴のインクリメンタル検索
  - `Tab`: カレントディレクトリのファイル・フォルダ名補完
  - `Ctrl+L`: 画面クリア
- `history.rs`: PowerShell PSReadLine 履歴（`%APPDATA%\Microsoft\Windows\PowerShell\PSReadLine\ConsoleHost_history.txt`）、`~/.bash_history`、`~/.zsh_history`、および `~/.agshell/history.jsonl`（環境変数 `AGSHELL_HOME` で上書き可）を統合管理
- `context.rs`: カレントディレクトリのファイル構成と `mise.toml` タスク名（`load_mise_task_names`）を取得
- `infer.rs`: バックグラウンドスレッドで `agy -p` を実行して作業内容・次コマンドを推測（既定モデル `gemini-3.8-flash-low`、環境変数 `AGSHELL_MODEL` で上書き可）。`AGY_USAGE_SAMPLING=1` を付与し、`AgyTools` Stop フックの連鎖発火を防止
- `executor.rs`: 組み込みコマンド（`cd` / `..`, `:infer` / `:i`, `:suggest` / `:s`, `:history` / `:h`, `:hooks`, `:model`, `:ai [on|off]`, `:help` / `:?`, `exit` / `quit`）と外部コマンド実行
- `hooks.rs`: 組み込みフック（`history-logger`, `ai-infer`）および外部 JSON フック（`~/.agshell/hooks/*.json`）を管理。対応イベント: `onStart`, `preExec`（標準出力に `{"cmd":"...","cancel":false}` を返してコマンド書き換え・中断可）, `postExec`, `onChdir`, `onInferStart`, `onInferResult`, `onExit`

## ビルド・タスク (`mise.toml`)

- `mise run build`: `cargo build --release`
- `mise run agshell`: `build` 後に `target/release/agshell.exe` を起動
- `mise run infer`: `build` 後に `agshell.exe --infer-only` を実行
- `mise run test`: `cargo test`
