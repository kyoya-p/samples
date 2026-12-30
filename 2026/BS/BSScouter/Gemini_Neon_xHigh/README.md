# BSCardScouter (`Gemini_Neon_xHigh`)

Battle Spirits（バトルスピリッツ）のカードを定点カメラ（Androidスマホカメラ / スマホブラウザ）からリアルタイム共有し、PC側の認識HTTP/HTTPSサーバ上で **BSカードNo**（現行 `26R...` 形式および従来 `BS72-...` / `SD...` 形式の両方）を自動検出・識別してオーバーレイ表示するシステムです。

---

## 1. システム構成（アーキテクチャ）

```mermaid
flowchart LR
    subgraph Camera["カメラApp（Android / ブラウザ）"]
        A1["Android Native (Kotlin + CameraX)\nandroid-camera/"]
        A2["スマホブラウザ定点カメラ\nHTTPS :8504 /camera"]
    end

    subgraph Server["認識App サーバ (FastAPI HTTP :8104 / HTTPS :8504)"]
        WS["/ws/camera (最新1フレーム保持・ドロップバックプレッシャ)\n/api/v1/frames, /api/v1/recognize"]
        DET["CardDetector\n多手がかり高速検出 + 遠近補正 + 黒スリーブ自動除去"]
        TRK["CardTracker\nIoU + 64bit dHash 追跡キャッシュ"]
        ENG["切替可能認識エンジン群\nhybrid_v2 / ocr_fast / ocr_dbnet / visual_hash / local_vlm"]
        OV["Overlay Renderer\n回転枠 + #1..#6 + BSカードNo + HUD"]
        DIAG["DiagnosticsStore + MemoryGuard\nLLM向け診断JSON/MD + 失敗ROIクロップ + RSS監視"]
        DB[("SQLite (data/scouter.db)\n合否判定ログ + 視覚インデックス")]
    end

    subgraph User["利用者・開発者 / LLM"]
        UI["利用者確認UI (/) — オフライン動作\nライブ映像 + モデル切替 + 合否判定フォーム"]
        LLM["開発補助 LLM\n/api/v1/diag/summary, /report.md, /frames/{id}/roi/{i}.jpg"]
    end

    A1 -- "JPEG Stream + Telemetry\n(Adaptive FPS / Keyframe)" --> WS
    A2 -- "JPEG Stream + Telemetry" --> WS
    WS --> DET --> TRK --> ENG --> OV
    ENG <--> DB
    OV -- "MJPEG / WS JSON / JPEG" --> UI
    UI -- "合否判定 (Pass/Fail + コメント)" --> DB
    DIAG --> LLM
```

### 主要ファイル一覧

| パス | 役割 |
|---|---|
| `server/main.py` | FastAPI アプリ本体。HTTP `8104` + HTTPS `8504` 同時待受、WS/MJPEG/REST/診断/合否判定API |
| `server/config.py` | モデル仕様定義（5種）、ポート・メモリ制限・ロール別トークン管理 |
| `server/security.py` | RBACトークン認証 (`admin`/`camera`/`viewer`)、レート制限、画像マジックヘッダ検証、セキュリティヘッダ |
| `server/memory_guard.py` | `psutil` によるRSS/ホスト空きRAM監視、メモリ圧迫時のデバッグクロップ退避・GC・クライアントFPS抑制指示 |
| `server/pipeline.py` | 検出→追跡→認識→オーバーレイの統合パイプライン、モデルホットスワップ（旧モデルアンロード） |
| `server/diagnostics.py` | LLM向け構造化診断リングバッファ、p50/p95統計、自動改善ヒント生成、Markdownレポート生成 |
| `server/storage.py` | SQLite 永続化（人間合否判定履歴、自動学習された視覚インデックス） |
| `server/vision/detector.py` | 多手がかり高速カード検出（Lab背景モード+HSV+Canny+内部テクスチャ判定）、遠近補正、黒スリーブ連続除去 |
| `server/vision/tracker.py` | IoU + dHash 安定追跡器（静止カードの重複推論スキップで低発熱・高FPS化） |
| `server/vision/bs_parser.py` | バトスピカードNo正規化パーサ（`26RBS01-116` / `26RSD03-002` / `BS72-CX03` / `BS72-063` 等対応） |
| `server/vision/overlay.py` | 回転ポリゴン枠・番号バッジ・BSカードNo(`UNK`統一)・**PIL日本語フォントによるカード名**・モードHUD描画 |
| `server/vision/title_ocr.py` | 🤖 未登録カード・遠景スチル向け 0°/180° 両向き日本語タイトル帯OCR（`data/models/japan_PP-OCRv4_rec_mobile.onnx` + RapidOCRフォールバック） |
| `server/vision/catalog.py` | 🤖 公式BSカード辞書（`data/catalog/names.json`, 14,691件）ローダー・公式カード名補完・2-gram転置索引＋濁点正規化ファジー照合器（<5ms） |
| `server/vision/engines/ocr_engine.py` | `ocr_fast`（PP-OCRv4 Rec ONNX を38文字語彙に制約した高速バッチCTC認識）と `ocr_dbnet`（汎用DBNet+Rec） |
| `server/vision/engines/visual_engine.py` | `visual_hash`（LAB空間配置 + dHash + HSV + ORB、180°反転不変、<3ms/枚、低解像度動画対応） |
| `server/vision/engines/vlm_engine.py` | `local_vlm`（`llama-server` / `Ollama` 等のOpenAI互換Vision APIクライアント） |
| `server/vision/engines/hybrid_engine.py` | `hybrid_v2`（高画質OCR + 視覚インデックス自動学習 + 低画質動画高速照合 + キーフレーム要求 + 任意VLMフォールバック） |
| `server/web/index.html`, `assets/viewer.js` | 利用者確認UI（外部CDNゼロ・完全オフライン、モデル切替、静止画/動画解析、合否判定UI、診断レポート表示） |
| `server/web/camera.html`, `assets/camera.js` | スマホブラウザ定点カメラApp（`getUserMedia`背面カメラ、動き検知スキップ、バッテリー監視、OLED省電力暗転、ローカル動画シミュレータ） |
| `android-camera/` | ネイティブ Android 定点カメラApp（Kotlin + CameraX + OkHttp WS + `ThermalBatteryMonitor` + `TelemetryReporter`） |
| `scripts/gen_certs.ps1`, `scripts/start_server.ps1` | 自己署名TLS証明書生成（HTTPS `8504`用）およびサーバ起動スクリプト |
| `scripts/run_benchmark.py` | 実サーバ起動→HTTP/HTTPS/WS疎通→静止画・動画実測→自動停止を行うE2Eベンチマーク |
| `tests/` | RBAC・モデル切替・Local VLMモック・`sample_still.jpg`・`sample_video.mp4`・WS配信の自動テスト（5件） |

---

## 2. セットアップ・起動手順（Windows PowerShell）

### 2.1 Python 3.12 仮想環境構築

```powershell
cd C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Neon_xHigh
$py = (mise where python@3.12.16) + "\python.exe"
mise x uv@0.13.15 -- uv venv --python $py .venv
mise x uv@0.13.15 -- uv pip install --python .venv\Scripts\python.exe `
  fastapi "uvicorn[standard]" python-multipart websockets httpx `
  opencv-python-headless numpy pillow rapidocr-onnxruntime psutil pytest
```

### 2.2 HTTPS（ポート `8504`）用 自己署名証明書の生成

Android スマホブラウザの `getUserMedia` は LAN IP 上では HTTPS が必須です。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\gen_certs.ps1
```

### 2.3 認識サーバの起動（HTTP `8104` / HTTPS `8504`）

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_server.ps1
```

- **利用者確認UI**: `http://127.0.0.1:8104/`（ループバック接続時はトークンが自動ブートストラップされます）
- **スマホ定点カメラWeb App**: `https://<PCのLAN IP>:8504/camera?token=<cameraトークン>`（確認UI下部の「Androidカメラ接続情報」欄にURL表示）
- **トークン保存先**: 初回起動時に `data/tokens.json` へ自動生成（環境変数 `BS_ADMIN_TOKEN` / `BS_CAMERA_TOKEN` / `BS_VIEWER_TOKEN`、または `BS_AUTH_MODE=lan_open` で変更可能）

### 2.4 Local VLM（`llama-server` / `Ollama`）を接続する場合

本環境には `llama.cpp` が `mise` 経由で利用可能です。任意のローカルVLM GGUF（例: Qwen2.5-VL-3B / SmolVLM2）を起動した上で、確認UIまたは `POST /api/v1/models/select` から `local_vlm` へ切り替えられます。

```powershell
# 例: llama-server (OpenAI互換 /v1/chat/completions)
llama-server -m <vlm-model.gguf> --mmproj <mmproj.gguf> --host 127.0.0.1 --port 8080
# 例: Ollama の場合は確認UIの VLM Base URL に http://127.0.0.1:11434/v1 を指定
```

### 2.5 自動テスト & E2Eベンチマーク実行

```powershell
# 自動テスト（5件）
.venv\Scripts\python.exe -m pytest -v tests/

# HTTP 8104 + HTTPS 8504 実サーバ E2Eベンチマーク（終了時にサーバ自動停止）
.venv\Scripts\python.exe scripts\run_benchmark.py
```

---

## 3. 切替可能なモデル仕様

Web UI および `POST /api/v1/models/select`（`admin`ロール）から再起動なしでホットスワップ可能です。

| `model_id` | 方式 | オフライン | 特徴・適性 |
|---|---|:---:|---|
| `hybrid_v2` *(既定)* | 高速制約語彙ONNX OCR + 視覚インデックス自動学習 + ライブ追跡 + 任意VLMフォールバック | 〇 | 高画質静止画/キーフレームから自動学習し、540p/720p低画質ライブ動画でも **20+ FPS / <1ms/枚** で6枚同時識別 |
| `ocr_fast` | PP-OCRv4 Rec ONNX 制約語彙（38文字）バッチCTC認識 | 〇 | 事前辞書・学習なしで直接BSカードNoを識別。汎用DBNet比で約7〜10倍高速かつ高精度 |
| `ocr_dbnet` | RapidOCR フルパイプライン（DBNetテキスト検出 + 日本語/英数認識） | 〇 | 非定型レイアウトやカード名（日本語）抽出向けの比較ベースライン（低速） |
| `visual_hash` | OpenCV 視覚特徴照合（LAB 4×6 + dHash + HSV + ORB、180°反転不変） | 〇 | ニューラルネットRAM不要、**<3ms/枚**。事前登録/学習済みカードの超高速追跡向け |
| `local_vlm` | OpenAI互換 Local VLM Vision API（`llama-server` / `Ollama`） | 〇 | カード全体＋右下フッター拡大の合成画像をローカルVLMへ送信しJSON抽出。URL/モデル/タイムアウトを動的変更可能 |

---

## 4. 非機能要件への対策

- **権限制御（RBAC）**: `admin` / `camera` / `viewer` の3ロール分離トークン認証（`Bearer` / `X-API-Key` / `?token=`）。`viewer` はモデル変更やフレーム投入不可、`camera` はモデル変更不可。IP別トークンバケットレート制限、アップロードサイズ上限（16MB）、画像マジックバイト検証、セキュリティヘッダ付与。
- **低メモリ耐性**: `MemoryGuard` が `psutil` でRSSとホスト空きRAMを監視し、Soft/Hard閾値超過時に診断デバッグクロップ自動解放・`gc.collect()`・未使用モデル（`ocr_dbnet`）アンロード・カメラ側FPS抑制ヒント返却を実行。WebSocketは「最新1フレームのみ保持（古いフレーム破棄）」でキュー滞留OOMを防止。実測RSSは **`239〜322 MB`**（`ocr_dbnet` から切替時に約110MB即時解放を確認）。
- **オフライン動作**: Web UIは外部CDN・外部フォント一切不使用。ONNXモデルはローカルパッケージ内包、SQLite・視覚インデックス・Local VLMすべてローカル/LAN完結。
- **発熱・バッテリー考慮**:
  - **カメラApp（Android / Web）**: 動き検知による静止フレーム間引き、OLED省電力暗転オーバーレイ、Android `BatteryManager`（残量・温度）+ `PowerManager.THERMAL_STATUS` 監視による自動FPSスロットリング、低解像度ストリーム＋必要時のみ高画質キーフレーム送信プロトコル（`request_keyframe`）。
  - **サーバ側**: `CardTracker` により位置・見た目が安定したカードの重複OCRをスキップしCPU発熱を抑制。

---

## 5. LLM 向け開発補助診断API & 人間合否判定

実機での動作・誤認識・発熱・遅延を LLM が直接読み取って原因分析・改善できるよう、以下のAPIを実装しています。

- `GET /api/v1/diag/summary` — モデル設定、p50/p95/maxレイテンシ、FPS、RSS/CPU、接続端末バッテリー/温度/サーマル状態、未識別理由内訳、人間合否判定履歴、**自動診断ヒント**を統合した構造化JSON
- `GET /api/v1/diag/report.md` — LLMへそのまま渡せるMarkdown診断レポート
- `GET /api/v1/diag/frames` / `GET /api/v1/diag/frames/{frame_id}` — 直近フレームの各ステージ計測値と生OCR候補リスト
- `GET /api/v1/diag/frames/{frame_id}/card/{idx}.jpg` & `/roi/{idx}.jpg` — 補正済みカード画像およびカード番号領域ROIクロップ（誤認識の視覚デバッグ用）
- `GET /api/v1/diag/snapshots` / `GET /api/v1/diag/snapshots/{snapshot_id}` / `GET /api/v1/diag/snapshots/{snapshot_id}/files/{filename}` / `POST /api/v1/diag/snapshots/capture` — 🤖 不合格(`fail`)判定時・スチル未認識(`UNK`/0枚)時・手動採取時に、`raw.jpg` / `overlay.jpg` / `card_{i}_0deg.jpg` / `card_{i}_180deg.jpg` / `roi_{i}_0deg.jpg` / `roi_{i}_180deg.jpg` / `title_{i}_0deg.jpg` / `analysis.json` を `data/snapshots/` へ自動保存し、LLMから参照できるAPI
- `GET /api/v1/capture/mode` / `POST /api/v1/capture/mode` / `POST /api/v1/capture/still` / `GET /api/v1/still/overlay.jpg` — 🤖 撮影モード（ライブ / スチル）切替、スマホ/PC双方からの高解像度スチル撮影（`ImageCapture.takePhoto()`対応）およびライブ復帰API
- `POST /api/v1/diag/client-telemetry` — Android/ブラウザ端末からのバッテリー・温度・実測FPS・RTT・ドロップ数受信
- `POST /api/v1/eval/judgment` / `GET /api/v1/eval/export.md` — 人間による `[ ] 合格 / [ ] 不合格` とコメントの永続記録・エクスポート

---

## 6. 実測結果（`sample_still.jpg` / `sample_video.mp4`）

測定環境: Windows 11 / AMD Ryzen 5 5500 (3C/6T, 並列稼働中の共有ホスト) / Python 3.12.16 / CPU推論（GPUオフロードなし） / HTTP `8104` + HTTPS `8504` 実サーバ起動にて `scripts/run_benchmark.py` および `pytest` を実行。

### 6.1 自動テスト結果
- `pytest -q tests/`: **12 / 12 PASSED**（45.24s — 既存9件＋re-ck新規3件: 26Rサフレアリティ/公式辞書補完・350KB超ライブWS高速維持・実機スナップショット再認識＋誤検出ゼロ検証）
  - 🤖 最新改修後（2026-12-29 re-ck）のインプロセス実測（`hybrid_v2`）:
    - `sample_still.jpg`: 検出 **6/6**、識別 **6/6**（`26RBS01-116`, `BS72-063`, `26RBS01-039`, `BS72-CX03`, `26RSD03-002`, `BS72-084` 全6枚の `cardNo` + 公式 `cardName`）、検出 **67.43 ms**、オーバーレイ **28.17 ms**
    - `sample_video.mp4`（Warm 60f）: **38.53 FPS**、検出 **6.07/6**（**15.79 ms**）、推論 **0.32 ms/枚**、6種すべて識別
- HTTPS `8504` TLS疎通確認: **PASS**（`https_8504_verified: true`）

### 6.4 🤖 実機スナップショット再検証（`re-ck` 2026-12-29 改修後）

実機テスト時に `data/snapshots/` へ自動採取された `3024×4032` スチルおよび `1080×1920` ライブフレーム（改修前: 認識率 `0%`, `rolling_live_fps=0.87`, `RTT=8025ms`）に対し、根本原因（①遠景カード550px高でフッター文字高が6〜7pxに潰れる物理限界、②木目テーブル傷・畳背景の誤検出/検出漏れ、③`server/main.py` の `len(b)>350KB` による全ライブフレームの `still` 誤判定、④`camera.js` での4秒毎自動 `takePhoto()` ブロック）を修正後、同一 `raw.jpg` でコールド再計測した結果:

| スナップショット（`data/snapshots/`） | 解像度 | 検出数 | 識別成功数 *(誤認識)* | 識別された `cardNo` / 公式カード名 | 検出 (ms) | 推論/枚 (ms) |
|---|---|---:|---:|---|---:|---:|
| `164744_..._397b7e` *(改修前 0/5+畳誤検出)* | 3024×4032 | **6 / 6** *(畳誤検出0)* | **3 / 6** *(0)* | `BS72-035` ムーンライト・レッサーパンダ, `26RBS01-039` ハンマーグラウ, `26RSD03-X01` 甲手スクィード | 116.48 | 991.75 |
| `164730_..._1bc7cc` *(改修前 0/5)* | 3024×4032 | 7 *(うちカード6)* | **4 / 6** *(0)* | `BS72-035` ムーンライト・レッサーパンダ, `26RBS01-039` ハンマーグラウ, `26RSD03-X01` 甲手スクィード, `BS61-022` G∴B モンカラー | 65.24 | 966.09 |
| `164735_..._ef41d9` *(改修前 0/5)* | 3024×4032 | **6 / 6** | **3 / 6** *(0)* | `26RSD03-X01` 甲手スクィード, `BS61-022` G∴B モンカラー, `26RBS01-039` ハンマーグラウ | 118.02 | 924.69 |
| `164740_..._4aeab2` *(改修前 0/5)* | 3024×4032 | **6 / 6** | **1 / 6** *(0)* | `26RBS01-039` ハンマーグラウ *(手ぶれ大)* | 69.54 | 911.17 |
| **実機ライブ再現** (`397b7e`学習→`44fd58` `412.9KB`×20f) | 1080×1920 | 6〜7 | **15.28 FPS** | 検出 **17.61 ms**, 推論 **2.25 ms/枚**, 合計 **62.31 ms/frame**（改修前 `0.87 FPS / 275.5ms/枚 / p95 3165ms` から大幅改善） | 17.61 | **2.25** |

> 残る未識別2枚（上段のホログラム光沢カード `BS73-X04` 月光聖鹿メガケイローダ / `BS73-038` ムーンライト・パンティラス）は、遠景550px枠内でタイトル文字高が約11〜13pxかつスリーブ白反射が直撃しており、誤同定を防ぐ厳格ゲートにより正直に `UNK` を返却しています（カメラを近づけて撮影するか、スチル1枚学習後のVisualMemory追従で識別可能）。

### 6.5 🤖 Android Debug APK ビルド結果（2026-12-29）
- `android-camera/` を `Java 21 (temurin-21.0.13.1)` + `Gradle 9.6.1` + `AGP 9.0.1` + `Android SDK 37 / build-tools 36.0.0` でビルド成功（`BUILD SUCCESSFUL`）。
- 出力APK: `android-camera/app/build/outputs/apk/debug/app-debug.apk`（**7.23 MB**）。※規約により `emulator-5554` へのインストール・操作は未実施。

### 6.2 静止画 `sample_still.jpg`（3472×4624、6枚配置・事前インデックス空のCold計測）

| モデル | 検出数 | 識別成功数 | 検出 (ms) | 推論/枚 (ms) | 合計 (ms) | RSS (MB) | 識別結果（#1〜#6） |
|---|---:|---:|---:|---:|---:|---:|---|
| **`ocr_fast`** | **6 / 6** | **6 / 6** | **36.10** | 244.05 | 1976.53 | 314.7 | `26RBS01-116`, `BS72-063`, `26RBS01-039`, `BS72-CX03`, `26RSD03-002`, `BS72-084` |
| **`hybrid_v2`** | **6 / 6** | **6 / 6** | **42.69** | 386.94 *(※学習含)* | 3250.95 | 321.8 | 同上 全6枚一致（+ 視覚インデックスへ6枚自動学習） |
| `ocr_dbnet` *(比較)* | 6 / 6 | 2 / 6 | 90.13 | 2591.02 | 16881.88 | 351.5 | `26RBS01-116`, `BS72-084` のみ |

> 生成オーバーレイ画像: `data/bench_outputs/still_overlay.jpg`（全6枚の回転枠・カードNo重畳を目視確認済み）

### 6.3 動画 `sample_video.mp4`（540×960、15fps、全171フレーム）& WebSocket ライブ配信

| シナリオ（`hybrid_v2`） | 処理フレーム | 実測 FPS *(目標≥10)* | 平均検出数 | 平均識別数 | 平均検出 (ms) | 平均推論/枚 (ms) *(目標≤100)* | 備考 |
|---|---:|---:|---:|---:|---:|---:|---|
| **Cold（事前学習なし）** | 171 | **21.60 fps** | **5.99 / 6** | 0.00 / 6 | **25.74** | **0.03** | 540pでは番号文字高が約4〜5pxで物理的に判読不能のため `needs_keyframe=true` を返却 |
| **Warm（高画質キーフレーム1枚学習後）** | 171 | **27.57 fps** | **5.99 / 6** | **5.67 / 6** | **22.62** | **0.47** | 全6種識別（`BS72-CX03`:171, `26RSD03-002`:171, `BS72-084`:171, `26RBS01-039`:169, `BS72-063`:161, `26RBS01-116`:126） |
| **WS `/ws/camera` E2E ライブ送信** | 30 | **16.23 fps** | **6.00 / 6** | **5.37 / 6** | p50: **17.49** / p95: **30.50** | p50: **0.46** / p95: **1.86** | JPEG送受信+検出+追跡+オーバーレイJPEG生成+ACK往復込み、ドロップ0件、RSS **239.7 MB** |

---

## 7. 未達事項・制約の正直な記載

1. **高画質静止画の初回 Cold OCR 推論時間（目標 `0.1s/枚` に対する未達）**:
   - ライブ動画追跡・視覚照合時は **`0.47 ms/枚`**（p95 `1.86 ms/枚`）と目標を大幅に達成していますが、**事前学習なしの初回静止画（`sample_still.jpg`）に対するCPU直接OCR** は本計測環境（3コアCPU・他プロセス並列稼働下）で **`244.05 ms/枚`**（`ocr_fast`）/ **`386.94 ms/枚`**（`hybrid_v2`、視覚特徴登録込み）となり、単発Cold推論では `100 ms/枚` を超過しています。
   - 単独の軽量負荷下での Pass 1（18ストリップ一括バッチ）単体は約 `70 ms/枚` ですが、黒枠カード（`BS72-063`）の Pass 2 フォールバック実行とCPU競合により実測が伸びています。さらなる高速化には INT8 量子化 ONNX モデルまたは GPU/DirectML 実行プロバイダ利用が有効です。
2. **低解像度動画（540×960）単体での Cold 識別限界**:
   - `sample_video.mp4` ではカード1枚が約 `180×240 px`、カード番号フォント高さが約 `4〜5 px` に潰れるため、事前情報なしでの直接OCR/VLM識別は物理的に不可能です。本システムは `request_keyframe=true` をカメラAppへ返却し、1枚だけ高画質フレームを取得して `VisualMemoryIndex` に自動登録する設計で解決しています。
3. **動画終盤のフレームアウト・黒スリーブ反射による一部フレーム取りこぼし**:
   - `sample_video.mp4`（Warm 171フレーム）では、左上カード `26RBS01-116` に天井照明の強い白反射が乗る区間および終盤のカメラパンによる左端見切れのため、126/171フレームの識別（平均 `5.67/6` 枚）に留まりました。
4. **Local VLM 実モデルでの推論実測未実施**:
   - 本ホストの空きメモリ制約（約2〜3.7GB）とローカルGGUF重み未配置のため、実VLM（Qwen2.5-VL等）でのベンチマークは未実施です。`LocalVLMEngine` の OpenAI互換 Vision API 通信・複合画像生成・JSON/正規表現パースは `pytest` 内のローカルモックVision HTTPサーバで結合検証済みです。
5. **Android ネイティブアプリの実機・エミュレータ検証未実施**:
   - 🤖 **2026-12-29 更新**: `android-camera/app/build/outputs/apk/debug/app-debug.apk`（7.23 MB）のデバッグAPKビルドは完了済みです。他エージェントとの競合回避規約により `emulator-5554` の操作・実機インストール試験は未実施です。Android実機相当のカメラ送信フローは同一プロトコル（`/ws/camera` + HTTPS `8504`）を用いるスマホブラウザ定点カメラApp（`/camera`）と実WebSocketクライアントで結合検証済みです。

---

## 8. 合否判定（人間確認欄）

確認UI（`http://127.0.0.1:8104/`）の「合否判定」パネルからも記録・Markdown出力できます。

- 合否判定入力欄: `[ ] 合格 / [ ] 不合格` — コメント: `________________________`
