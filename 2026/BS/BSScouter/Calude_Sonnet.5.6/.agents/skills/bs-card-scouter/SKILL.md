---
# 🤖 AI 生成 (ファイル全体)
name: bs-card-scouter
description: >-
  バトルスピリッツのカード番号をカメラ映像から読み取る Android アプリ BSCardScouter
  (CameraX + LiteRT-LM の Gemma 4 E2B) の構成・ビルド・エミュレータ確認手順と実測した注意点。
  本アプリの改修、LiteRT-LM での端末内推論、Android エミュレータのカメラ確認で使用。
generated: AI
update: 2026-12-27
---
<!-- 🤖 AI生成(2026-12-27、実測に基づく) -->

# BSCardScouter

要件: `2026/BS/BSScouter/Requirement.md`。利用手順: `2026/BS/BSScouter/Calude_Sonnet.5.6/README.md`。

## 構成 (`app/src/main/java/jp/local/bscardscouter/`)

- `MainActivity`: CameraX の 3 系統 (Preview / ImageAnalysis 1280×960 / ImageCapture)。`ViewPort` で表示範囲を一致。解析スレッドで毎フレーム枠を検出、推論スレッドで撮影画像から 1 枚ずつ番号を読取
- `CardDetector`: OpenCV 4.14.0。長辺 960 に縮小 → Canny 50/150 → close 5×5 → `minAreaRect` (短辺/長辺 0.62–0.82、面積 1–50%) → 内側の矩形を除外、最大 6。`crop` は射影変換で縦向きに補正
- `CardTracker`: 中心の距離で同じカードを対応付け、番号を保持。5 フレーム超の未検出で削除。未読を優先し、読了後は古い順に再読取 (失敗時は以前の番号を維持)
- `CardScanner`: Gemma で番号を読取。右下 (幅 55–100%、高さ 83–100%) を 3 倍に拡大、0 度と 180 度を試行
- `CardParser`: 番号の形式は正規表現と `CardParserTest` を参照。補正はハイフン欠け、`8S`/`85`/`B5`→`BS`、26R 系の `R`/`B`/`S` (見本の誤読に合わせて追加、他の画像では未確認)
- `OverlayView`: 枠と番号 (`…` 読取待ち、`?` 読取失敗)
- 認識枚数は 6 (`Requirement.md` と一致)
- 制限: 読取済のカードを同じ位置で差し替えると、再読取まで前の番号を表示

## ビルド・テスト

```sh
mise x java@temurin-21.0.13.1+2.0.LTS gradle@9.6.1 -- gradle testDebugUnitTest assembleDebug assembleDebugAndroidTest
```

- AGP 9.5.3 / Kotlin 2.4.20 / compileSdk 37 / minSdk 31 / CameraX 1.7.0 / litertlm-android 0.21.0
- `CardDetectorTest` はモデル不要 (`sample.jpg` のみ、前面の画面を奪わない)
- 端末内テスト (`CardScannerTest`) は `am instrument` で実行。`connectedAndroidTest` はアプリごとモデルが消えるため使わない

## LiteRT-LM 0.21.0

- `SamplerConfig` は `topP`・`temperature` を省略するとコンパイルエラー (GitHub main の `Config.kt` は全て省略可で食い違い)
- 応答本文は `sendMessage(...).toString()`
- エミュレータは GPU の初期化に失敗するため `Backend.CPU(threadCount = 4)` に切替
- モデル: [litert-community/gemma-4-E2B-it-litert-lm](https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm) の `gemma-4-E2B-it.litertlm`
  - 2,481,831,936 bytes、SHA-256 `3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415`
  - 取得済: `C:\Users\kyoya\AppData\Local\BSCardScouter\model\`

## エミュレータ (AVD `bsscouter_pixel7`)

- RAM 8GB の設定で PC 側の確保量は 9.6GB。2026-12-26 に PC のメモリ不足で Claude Code が停止させた
- `-camera-back videofile:<mp4>` は映像の一部だけが映る (元映像の幅 7–47%、高さ 28–70%)。9:16 のキャンバスを作り、この範囲に対象を配置 (1440×2560 なら x 96–672、y 704–1787)
- カメラの撮影は最大 1280×960 (アプリで使う画像は 686×1280)
- 端末内テストはカメラ不要 (`-camera-back none`)
- System UI の応答なしダイアログが出ることがある (`Wait` を押下)。`adb shell settings put global hide_error_dialogs 1` を併用した場合は終了後に `delete`
- 他のエージェントが同じエミュレータを使うことがある。kill・前面の切替の前に `dumpsys activity activities` の `topResumedActivity` を確認

## 不具合と対処

- `preview.post` 内の `viewPort` が null で起動直後に強制終了 → `doOnLayout`
- `apply` 内の `overlay` は `View.getOverlay()` と衝突 → `cardOverlay`
- Git Bash から `adb shell` に `/data` などを渡す時は `export MSYS_NO_PATHCONV=1`

## 実測 (Pixel 7 エミュレータ、CPU、2026-12-27)

| 入力 | 検出 | 番号の一致 |
|---|---|---|
| 見本の静止画 (3472×4624、6 枚、端末内テスト) | 6/6 (約 1.1 秒) | 5/6 (`BS72-063` を `BS79-063` と誤読) |
| 見本の動画 171 フレーム (PC の OpenCV 試作、同じ条件値) | 170 フレームで 6 枚 | 未測定 |

- 番号の読取は約 10 秒/回
- 右下の切り出し比較 (左端/上端/倍率 → 一致): 0.5/0.8/2 → 4/6、0.55/0.83/3 → 5/6、0.65/0.84/4 → 3/6、0.55/0.83/2 → 3/6
- 未確認: 今回の版のカメラ経由の表示と追従、実機

## 見本カードの番号 (2026-12-27 に遊々亭の一覧ページで照合)

| カード名 | 番号 |
|---|---|
| ダブルヴォーテックス | 26RBS01-116 |
| 弓魔神 | BS72-063 |
| ハンマーグラウ | 26RBS01-039 |
| 月光の契約神アルテミス | BS72-CX03 |
| パッファー | 26RSD03-002 |
| キズナフィールド | BS72-084 |

出典: [26RBS01](https://yuyu-tei.jp/sell/bs/s/26rbs01)、[BS72](https://yuyu-tei.jp/sell/bs/s/bs72)、[26RSD03](https://yuyu-tei.jp/buy/bs/s/26rsd03)
