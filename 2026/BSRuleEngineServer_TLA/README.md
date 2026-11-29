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
├── project.yaml              # Amper プロジェクト定義 (engine, server, tlaengine)
├── mise.toml                 # mise タスク定義 (build, test, test-tla, test-ui-tla, server)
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
├── tlaengine/                # TLA+ (TLC) 選択肢列挙・UI モデル検査
│   ├── module.yaml
│   ├── spec/                 # TLA+ 仕様群
│   ├── src/TlaChoiceEngine.kt
│   └── test/                 # TlaConformanceTest, TlaUiModelTest
└── server/                   # Web UI 配信・HTTP / SSE サーバー
    ├── module.yaml
    ├── src/
    │   ├── main.kt           # HTTP / SSE サーバー (/, /playmat2, /api/*)
    │   ├── WebBoard.kt       # WebGameStateDto、JSON シリアライズ
    │   ├── Session.kt        # セッション管理、アンドゥ/リドゥ、盤面 JSON 復元
    │   └── Evaluation.kt     # TLA+ 選択肢キャッシュ (PlaymatEval)
    └── web/
        └── playmat2.html     # Playmat 2 Web UI
```

---

## 🚀 ビルドと起動

```powershell
# デバッグビルド (全モジュール)
mise run build

# リリースビルド
mise run build-server

# サーバー起動 (既定 Port: 8090)
mise run server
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
