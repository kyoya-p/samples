# BS Rule Engine Server (TLA+ & playmat2 専用版)

バトルスピリッツ（Battle Spirits / バトスピ）のルールエンジンおよびリアルタイム盤面配信 API サーバー。
`server/web/playmat2.html` と TLA+ 仕様 (`tlaengine/spec/`) に必要なコードのみで構成されています。

<!-- 🤖 AI 更新: 2026-11-29 不要コード (rl/, index.html, CardScriptRegistry, LevelActions, CompactActions, Rearrange, tests/e2e) を削除 -->
## 🤖 TLA+ による選択肢列挙 (`tlaengine/`, 既定・単独稼働)

| 構成 | 内容 |
|---|---|
| `tlaengine/spec/BSEngineRules.tla` | 基本ルールの選択肢 (Lv判定・軽減・コア供給元・プレイ・コア移動/交換・アタック・フラッシュ・ブロック/強制ブロック) |
| `tlaengine/spec/BSCard_<カード番号>.tla` | カード固有ルール (TLA+ 単独定義、1カード1ファイル、カード番号のハイフンは `_`)。現在 13 枚 (`26RSD03_001`〜`014`, `X01`, `X02`) |
| `tlaengine/spec/BSCardCommon.tla` | カード固有ルールの共通定義 (系統「甲魚」、`HandOf` / `FieldOf` / `NotUsed`) |
| `tlaengine/spec/BSCardRules.tla` | カードごとのルールを EXTENDS して、未解決効果・ステップ開始時効果・追加の選択肢・置き換えられる通常の選択肢にまとめる |
| `tlaengine/spec/BSEngineChoices.tla` / `.cfg` | トップ。未解決効果 → ステップ開始時効果 → (基本 − 置換) ∪ カード固有 の順に合成し、ASSUME 内の `PrintT` で `<<"BSCHOICE", 選択肢>>` と `<<"BSTRIGGER", ...>>` を出力 |
| `tlaengine/src/TlaChoiceEngine.kt` | 局面を `BSEngineState.tla` に書き出し → TLC 実行 → 出力を解析 → `GameAction` (`tlaEffect` 汎用命令付き) に変換 |
| `tlaengine/test/TlaConformanceTest.kt` | 基本ルール・TLA+ 単独定義カード 13 枚すべての列挙と `applyTlaEffects` のエンドツーエンド検証 |
| `tlaengine/spec/BSPlaymatUI.tla` / `.cfg` | Web UI (`playmat2.html`) の状態遷移・操作排他・キーボード操作・安全性の不変条件モデル (`mise run test-ui-tla` / `TlaUiModelTest`) |

- 実行: `mise run server` (`--port`, `--java`, `--tla-jar`, `--tla-spec` を指定可)
- テスト: `mise run test` (全ユニット・TLA テスト) / `mise run test-tla` / `mise run test-ui-tla`
- TLC 作業ファイルは `%TEMP%\bs_tla_<pid>\` に出力

---

## 📁 ディレクトリ構成

```
BSRuleEngineServer_TLA/
├── project.yaml              # Amper プロジェクト定義 (engine, server-core, server, server-linux, tlaengine)
├── mise.toml                 # mise タスク定義 (build, build-server, build-server-linux, test, test-tla, test-ui-tla, server)
├── kotlin.bat / kotlin       # Kotlin Toolchain (Amper) ランチャー
├── README.md                 # 本ドキュメント
├── decks/                    # デッキ定義 (YAML)
├── engine/                   # BS ルールエンジン本体 (状態モデル・遷移・カードマスターデータ)
│   ├── module.yaml
│   ├── src/
│   │   ├── Model.kt          # 盤面・カード・プレイヤー・コア・ステップ定義
│   │   ├── Rules.kt          # 状態遷移 (applyAction, applyTlaEffects, advanceStep, resolveBattle 等)
│   │   ├── GameSetup.kt      # 初期盤面生成・デッキ展開
│   │   ├── CardLoader.kt     # カード・デッキ定義ローダー
│   │   ├── OfficialCards.kt  # 公式カードマスターデータ集約
│   │   └── cards/            # 個別カードデータ (CardData のみ)
│   └── test/                 # 基本ルール・状態遷移テスト
├── tlaengine/                # TLA+ (TLC) 選択肢列挙・UI モデル検査 (mingwX64 / linuxX64)
│   ├── module.yaml
│   ├── spec/                 # TLA+ 仕様群
│   ├── src/                  # TlaChoiceEngine.kt, Platform.kt
│   ├── src@mingw/            # Windows 用プロセス・パス実装
│   ├── src@linux/            # Linux 用プロセス・パス実装
│   └── test/                 # TlaConformanceTest, TlaUiModelTest
├── server-core/              # クロスプラットフォーム共通 HTTP / SSE サーバー (mingwX64 / linuxX64)
│   ├── module.yaml
│   ├── src/                  # PlaymatServer.kt, PlatformSocket.kt, WebBoard.kt, Session.kt, Evaluation.kt
│   ├── src@mingw/            # WinSock2 実装
│   └── src@linux/            # POSIX socket / poll 実装
├── server/                   # Windows サーバーエントリポイント & Web UI
│   ├── module.yaml
│   ├── src/main.kt
│   └── web/
│       └── playmat2.html     # Playmat 2 Web UI
└── server-linux/             # Linux (linuxX64) サーバーエントリポイント
    ├── module.yaml
    └── src/main.kt
```

---

## 🚀 ビルドと起動

```powershell
# デバッグビルド (全モジュール)
mise run build

# リリースビルド
mise run build-server

# Linux (linuxX64) クロスコンパイル
mise run build-server-linux

# サーバー起動 (既定 Port: 8090)
mise run server
```

---

<!-- 🤖 AI 追記: 2026-12-20 i2606 (Linux x64) クロスコンパイル・systemd デプロイ手順を追記 -->
## ☁️ GCP (`i2606`) へのデプロイ手順

### 環境・制約
- **対象 VM**: `i2606`（GCP プロジェクト `road-to-iot` / ゾーン `us-east1-c` / `e2-micro` / Ubuntu 26.04 x86_64 / `shokkaa.wjg.jp` = `34.26.66.71`）
- **配置先**: `/home/kyoya/works/bs-playmat2`（`~` は `home26` 管理のため `~/works/` 配下に配置）
- **待受ポート**: `8080`（既存 FW `default-allow-ssh` で開放済み・追加課金なし。既存 DPS `127.0.0.1:8790/8791`・TPM `2321..2372` と非干渉）
- **Java 実行パス**: `i2606` 上で `mise` の `auto_prune` を避けるため Temurin OpenJDK 21 をフルパス直指定
  `/home/kyoya/.local/share/mise/installs/java/21.0.13.1+2.0.LTS/bin/java`

### 1. ローカル (Windows) でクロスコンパイル

```powershell
mise run build-server-linux
# 出力: build\tasks\_server-linux_linkLinuxX64Debug\server-linux.kexe
```

### 2. `i2606` 上の既存サービス停止・ディレクトリ作成

```powershell
ssh -i "$env:USERPROFILE\.ssh\google_compute_engine" -o BatchMode=yes kyoya@34.26.66.71 'sudo systemctl stop bs-playmat2 2>/dev/null || true; mkdir -p ~/works/bs-playmat2/server/web ~/works/bs-playmat2/tlaengine/spec ~/works/bs-playmat2/decks'
```

### 3. `scp` で成果物アップロード

```powershell
$k = "$env:USERPROFILE\.ssh\google_compute_engine"
$h = "kyoya@34.26.66.71"
scp -i $k -o BatchMode=yes 'build\tasks\_server-linux_linkLinuxX64Debug\server-linux.kexe' "${h}:~/works/bs-playmat2/server-linux.kexe"
scp -i $k -o BatchMode=yes 'server\web\playmat2.html' "${h}:~/works/bs-playmat2/server/web/playmat2.html"
scp -i $k -o BatchMode=yes 'tlaengine\spec\*' "${h}:~/works/bs-playmat2/tlaengine/spec/"
scp -i $k -o BatchMode=yes 'decks\*' "${h}:~/works/bs-playmat2/decks/"
# 初回のみ
scp -i $k -o BatchMode=yes 'C:\Users\kyoya\AppData\Local\mise\installs\http-tla2tools\1.8.0\tla2tools.jar' "${h}:~/works/bs-playmat2/tla2tools.jar"
```

> `playmat2.html` や `BSCard_*.tla` のみの更新なら再ビルド・サービス再起動不要で即反映。

### 4. systemd ユニット配置・起動

```powershell
ssh -i "$env:USERPROFILE\.ssh\google_compute_engine" -o BatchMode=yes kyoya@34.26.66.71 'chmod +x ~/works/bs-playmat2/server-linux.kexe && sudo tee /etc/systemd/system/bs-playmat2.service >/dev/null <<EOF
[Unit]
Description=BS Rule Engine Server (playmat2)
After=network.target

[Service]
Type=simple
User=kyoya
WorkingDirectory=/home/kyoya/works/bs-playmat2
ExecStart=/home/kyoya/works/bs-playmat2/server-linux.kexe --port 8080 --java /home/kyoya/.local/share/mise/installs/java/21.0.13.1+2.0.LTS/bin/java --tla-jar /home/kyoya/works/bs-playmat2/tla2tools.jar --tla-spec /home/kyoya/works/bs-playmat2/tlaengine/spec
Restart=always
RestartSec=3
Environment=TMPDIR=/tmp

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload && sudo systemctl enable --now bs-playmat2'
```

再デプロイ時は `sudo systemctl restart bs-playmat2`。

### 5. 稼働・外部疎通確認

- ブラウザ: `http://shokkaa.wjg.jp:8080/playmat2`（または `http://34.26.66.71:8080/playmat2`）

```powershell
curl.exe -sS -w "\nHTTP=%{http_code}\n" --max-time 10 http://shokkaa.wjg.jp:8080/api/status
curl.exe -sS -o NUL -w "HTTP=%{http_code} SIZE=%{size_download}\n" --max-time 10 http://shokkaa.wjg.jp:8080/playmat2
curl.exe -sS --max-time 10 http://shokkaa.wjg.jp:8080/api/cards
curl.exe -sS --max-time 30 "http://shokkaa.wjg.jp:8080/api/state?room=gcp_test"
ssh -i "$env:USERPROFILE\.ssh\google_compute_engine" -o BatchMode=yes kyoya@34.26.66.71 'journalctl -u bs-playmat2 -n 30 --no-pager'
```

---

## 🌐 API エンドポイント (`playmat2.html` 使用分)

- `GET /`, `/playmat2`, `/playmat2.html`: `server/web/playmat2.html` を配信
- `GET /api/events` / `/api/subscribe`: SSE リアルタイム盤面配信
- `GET /api/state`: 現在盤面 DTO 取得
- `POST /api/act`: アクション実行 (`index`, ステップ終了は `999`)
- `POST /api/new` / `POST /api/restart`: 新規ゲーム・リスタート
- `POST /api/undo` / `POST /api/redo`: アンドゥ・リドゥ
- `GET /api/state-json`: 盤面編集用 JSON 取得 (`SavedBoardDto`)
- `POST /api/load`: 盤面 JSON 読込
- `GET /api/status`: サーバー稼働状態
