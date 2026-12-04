# AgShell (Rust)

過去のコマンド履歴（PowerShell PSReadLine 履歴 + AgShell 自身の実行履歴）とカレントディレクトリの状況から `agy -p` を使って「いま何の作業をしているか」をバックグラウンド推測し、次に実行すべきコマンドを提案・挿入できる自分用フック駆動対話シェル（Rust 製シングルバイナリ）。

## 特徴

- **過去履歴からの自動作業推測 (`agy -p`)**
  - `%APPDATA%\Microsoft\Windows\PowerShell\PSReadLine\ConsoleHost_history.txt`（および `~/.bash_history`, `~/.zsh_history`）を読み込み、AgShell の履歴 `~/.agshell/history.jsonl` と統合して作業意図を推測します。
  - 既定モデルは `gemini-3.8-flash-low`（`--model` または `:model` で変更可能）。`AGY_USAGE_SAMPLING=1` を付与して実行するため、バックグラウンド推測で `AgyTools` の Stop フックが連鎖発火しません。
- **入力を邪魔しないインライン提案 & キー操作**
  - プロンプト直下の行に推測中の作業内容と先頭コマンド候補をさりげなく表示します。
  - `Ctrl+G` で候補ピッカーを開き、矢印キーや `1`〜`5` 番でコマンドを選んで入力欄へ挿入できます（自動実行せず確認してから Enter で実行可能）。
  - `Ctrl+F`（または `Alt+Right`）で先頭候補をワンタッチ挿入できます。
- **拡張可能なフックアーキテクチャ**
  - 組み込みフック（`history-logger`, `ai-infer`）に加え、`~/.agshell/hooks/*.json` に外部コマンドフックを配置できます。

## ビルド・クイックスタート

> `rust-toolchain.toml` で `1.99.1-x86_64-pc-windows-gnu` を指定しているため、Visual Studio Build Tools なしでも Windows 上でビルドできます。

```powershell
# 初回のみ mise 設定を信頼
mise trust

# リリースビルド
cargo build --release
# または mise run build

# 対話シェルを起動
.\target\release\agshell.exe
# または mise run agshell

# 現在の履歴とディレクトリから1回だけ推測して結果表示
.\target\release\agshell.exe --infer-only
# または mise run infer
```

### オプション

| オプション | 説明 |
|---|---|
| `--infer-only` | 履歴から作業内容と次コマンドを1回推測して表示し終了 |
| `--json` | `--infer-only` 時に JSON 形式で出力 |
| `--model <name>` | `agy -p` で使用するモデルを指定（既定: `gemini-3.8-flash-low`） |
| `--no-ai` | バックグラウンド AI 推測を OFF にして起動 |

## キーバインド

| キー | 動作 |
|---|---|
| `Ctrl+G` | 推測コマンド候補ピッカーを開く / 閉じる（ピッカー内: `↑↓`/`1-5`で選択、`Enter`で入力欄に挿入、`r`で再推測、`Esc`で閉じる） |
| `Ctrl+F` / `Alt+Right` | 先頭の推測コマンドを入力欄へ挿入 |
| `Ctrl+R` | 統合履歴のインクリメンタル検索（再度 `Ctrl+R` で次候補） |
| `Up` / `Down` | 統合履歴を前後に移動 |
| `Tab` | カレントディレクトリのファイル・フォルダ名補完 |
| `Ctrl+L` | 画面クリア |

## 組み込みコマンド

| コマンド | 説明 |
|---|---|
| `cd [dir]` / `..` | ディレクトリ移動（`onChdir` フック発火） |
| `:infer` (`:i`) | 履歴から今すぐ作業内容と次コマンドを推測・表示 |
| `:suggest` (`:s`) | 最新の推測結果と理由一覧を表示 |
| `:history [n]` (`:h [n]`) | 直近 `n` 件の履歴を表示（既定 20） |
| `:hooks` | ロード済みフックとイベント一覧を表示 |
| `:model [name]` | 推測モデルの確認・変更 |
| `:ai [on\|off]` | バックグラウンド推測の ON / OFF |
| `:help` (`:?`) | ヘルプ表示 |
| `exit` / `quit` | AgShell を終了 |

## 外部フックの作り方 (`~/.agshell/hooks/*.json`)

`~/.agshell/hooks/` に `.json` ファイルを置くと起動時に自動ロードされます。発火時は標準入力にコンテキスト JSON が渡されます（`preExec` で標準出力に `{"cmd":"...","cancel":false}` を返すとコマンド書き換え・中断も可能）。

```json
{
  "name": "my-custom-hook",
  "events": {
    "postExec": "powershell -NoProfile -Command \"$input | Out-File -Append $env:USERPROFILE\\.agshell\\hook.log\""
  }
}
```

対応イベント: `onStart`, `preExec`, `postExec`, `onChdir`, `onInferStart`, `onInferResult`, `onExit`

## 環境変数

- `AGSHELL_HOME`: 履歴・ユーザフックの保存先（既定: `~/.agshell`）
- `AGSHELL_MODEL`: 推測に使う `agy` モデル名（既定: `gemini-3.8-flash-low`）
