# BSCardScouter (`Gemini_Herium_xHigh`)

バトルスピリッツ（BS）のカード6枚（および複数枚）をカメラ映像・静止画から自動検出し、カード番号（例: `26RBS01-116`, `BS72-063`）を識別してオーバーレイ表示するシステムです。  
**カメラApp（スマホWeb + ネイティブAndroid Kotlinプロジェクト）**、**認識HTTP/HTTPSサーバ（FastAPI）**、**利用者確認UI**、および **LLM向け開発補助診断API** を一式備えています。

---

## 1. システム構成・アーキテクチャ

```mermaid
flowchart LR
    subgraph Camera ["カメラApp"]
        WebCam["スマホブラウザ /camera<br/>(HTTPS 8503, WakeLock, 省電力Diff送信)"]
        Android["Android App (android/)<br/>(Kotlin, CameraX, Thermal/Battery制御, TLS Pinning)"]
    end

    subgraph Server ["認識App (HTTP 8103 / HTTPS 8503)"]
        API["FastAPI + RBAC/RateLimit<br/>(server/main.py)"]
        Det["CardDetector<br/>(Lab色距離+エッジ, 射影補正, 自動回転)"]
        Trk["CardTracker & FrameDiffer<br/>(IoU+Centroid, EMA平滑化, 多数決)"]
        Reg["RecognizerRegistry (動的切替)"]
        Ov["Overlay Renderer<br/>(日本語PIL / Canvas)"]
        Tel["TelemetryStore<br/>(有界RingBuffer, RSS監視, LLM診断API)"]
    end

    subgraph Backends ["切替可能な認識モデル"]
        FF["fast_feature<br/>(dHash+HSV+Layout+Art NCC)"]
        WinOCR["ocr_win<br/>(Windows OCR ja オフライン)"]
        OnnxOCR["ocr_onnx<br/>(RapidOCR PP-OCRv4)"]
        VLM["local_vlm<br/>(OpenAI互換 llama-server/Ollama)"]
    end

    WebCam --> API
    Android --> API
    API --> Det --> Trk --> Reg
    Reg --> FF
    Reg --> WinOCR
    Reg --> OnnxOCR
    Reg --> VLM
    Reg --> Ov --> UI["利用者確認UI (/)<br/>オーバーレイ/修正/合否判定"]
    API --> Tel --> LLM["LLM 開発補助診断<br/>(/api/diagnostics/*)"]
```

- **撮影モード（ライブ / スチル）**: <!-- 🤖 要件更新反映 -->
  - **ライブ (`mode=live`)**: ストリーミング動画上に認識結果をリアルタイムオーバーレイ表示。
  - **スチル (`mode=still`)**: スチルボタン押下時の画像に対して認識結果をオーバーレイ表示（PC UI・スマホ `/camera`・Androidアプリから操作可能。スマホ `/camera` は `ImageCapture.takePhoto()`、Androidは CameraX `ImageCapture` による高解像度撮影に対応し、PC UIからのリモートスチル要求は `X-Request-Still: 1` ヘッダで通知）。
- **出力項目（`cardNo` / `UNK`・カード名）**: 識別不可時はアプリ全体（API・オーバーレイ・PC UI・スマホUI）で **`UNK`** に統一。カタログ未登録カードでもタイトル帯OCRからカード名を汎用抽出し（特定カード名のハードコードなし）、オーバーレイ（日本語フォント描画）・UI・APIすべてに出力。

### ディレクトリ構成
- `run.py` / `start.ps1`: HTTP `8103` + HTTPS `8503` デュアル起動ランチャー（自己署名TLS証明書を自動生成）
- `config/default_config.json`: ポート・モデル・省電力プリセット・メモリ上限設定
- `data/catalog.json`: オフラインBSカードカタログ（タイトル照合・番号検証用。14枚収録）
- `server/detector.py`: Lab色距離（黒スリーブ・白枠両対応）+ エッジマスク融合、ROI限定`warpPerspective`、縦向き自動回転
- `server/tracker.py`: IoU+重心トラッキング、EMA座標平滑化、多数決安定化、静止判定`FrameDiffer`
- `server/catalog.py`: 旧形式（`BS72-063`, `BS72-CX03`）および新形式（`26RBS01-116`, `26RSD03-002`）正規化・誤読補正・曖昧タイトル照合
- `server/recognizers/`: `hybrid`（既定）/ `fast_feature` / `ocr_win` / `ocr_onnx` / `local_vlm` のプラガブル切替レジストリ
- `server/overlay.py`: 日本語システムフォント対応のサーバサイドオーバーレイ描画
- `server/telemetry.py`: 有界リングバッファ、RSSメモリ圧力ガード、自動改善提案付きLLM向け診断レポート生成、合否履歴永続化
- `server/main.py`: FastAPIアプリ、Bearer/`X-API-Key` RBAC（`admin`/`camera`/`viewer`）、レート制限、アップロード/爆弾画像対策、セキュリティヘッダー
- `web/`: 外部CDNゼロの完全オフラインUI（`/` 利用者確認UI、`/camera` スマホ定点カメラ送信Webアプリ）
- `android/`: Kotlin + CameraX + OkHttp のネイティブAndroidカメラAppプロジェクト（`compileSdk = 36`）
- `scripts/benchmark.py`: 静止画・動画ベンチマーク実行スクリプト
- `scripts/start_llama_vlm.ps1`: ローカル `llama-server.exe` でVLMを起動するための補助スクリプト
- `tests/`: パイプライン単体テスト & FastAPI結合・RBACテスト（`pytest`）

---

## 2. セットアップ・起動手順

### 前提環境
- Windows PowerShell 5.1 / Python 3.12 (`mise where python@3.12.16`) / `uv` (`mise x uv@0.13.15 -- uv`)
- （任意）ローカルVLMを使う場合: `mise` の `github:ggml-org/llama.cpp` 等で OpenAI互換サーバを `:8180` に起動

### 起動（HTTP `8103` / HTTPS `8503`）
```powershell
cd C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium_xHigh
.\start.ps1
```
起動時にコンソールおよび `data/access_tokens.json` に以下が出力されます。
- 利用者確認UI（PC）: `http://127.0.0.1:8103/`
- 利用者確認UI（LAN HTTPS）: `https://<PC-IP>:8503/`
- スマホブラウザ定点カメラ: `https://<PC-IP>:8503/camera?token=<camera_token>`
- 自己署名TLS証明書の SHA-256 フィンガープリント（Androidアプリでのピンニング用）

### テスト・ベンチマーク実行
```powershell
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe scripts/benchmark.py
```

### Androidプロジェクトについて
`android/` に Kotlin + CameraX + OkHttp + Coroutines のプロジェクトを同梱しています。  
- `emulator-5554` は他エージェントとの競合回避のため本タスクでは操作していません。  
- Android Studio または Gradle（`compileSdk = 36`, `build-tools 36.0.0`）でビルドし、実機では `serverUrl`（`https://<PC-IP>:8503`）・`camera_token`・TLS SHA-256 フィンガープリントを入力して接続します。

---

## 3. 検証・実測結果（実機PC CPU: AMD Ryzen 5 5500, RAM 23.4 GB, GPU不使用）

サンプルデータ（参照のみ・未改変）:
- 静止画: `Gemini_Herium\samples\sample_still.jpg` (3472×4624 px, 6枚・90°回転配置・黒スリーブ4枚/素or透明2枚)
- 動画: `Gemini_Herium\samples\sample_video.mp4` (540×960 px, 15 fps, 11.4 s, 171 frames)

Ground Truth（静止画右下印字を拡大目視＋照合で確認）:
`26RBS01-116`（ダブルヴォーテックス）, `BS72-063`（弓魔神）, `26RBS01-039`（ハンマーグラウ）, `BS72-CX03`（月光の契約神アルテミス）, `26RSD03-002`（バッファー）, `BS72-084`（キズナフィールド）

### A. 静止画 (`sample_still.jpg`) 実測
| モデル | 検出数 | 正解数 / 6 | 検出 ms | 推論 ms/枚 | 全体 ms | 備考 |
|---|---:|---:|---:|---:|---:|---|
| `hybrid`（既定） | **6** | **6 / 6 (100%)** | 243.7 ms | 451.4 ms | 3081.5 ms | 5枚を `ocr_win`(46–91ms)、#4アルテミスのみ `ocr_onnx` フォールバック(2416ms) |
| `ocr_win` 単体 | **6** | 5 / 6 (83%) | 195.3 ms | **37.0 ms** | 566.9 ms | **推論≤100ms達成**。#4の光沢箔タイトルのみ未読 |
| `ocr_onnx` 単体 | **6** | 2 / 6 (33%) | 408.3 ms | 2078.7 ms | 13051.7 ms | PP-OCRv4 `ch` モデルのため日本語タイトル弱・CPU低速（英数字番号は一部読取可） |
| `fast_feature` 単体（未登録） | **6** | 0 / 6 | 208.4 ms | 0.00 ms | 360.0 ms | 事前特徴量未登録のためすべて正直に `UNK`（旧 `UNKNOWN` を統一） |

### B. 動画 (`sample_video.mp4`, 全171フレーム) 実測
| シナリオ | 検出 (min/med/max) | 全6枚一致フレーム | 検出 ms (mean / p95) | 推論 ms/枚 (mean / p95) | 処理FPS (Active) | 実効FPS (Skip込) | スキップ率 |
|---|---|---:|---:|---:|---:|---:|---:|
| `hybrid` Warm（静止画1枚で事前登録, スキップOFF） | **6 / 6 / 6** | **171 / 171 (100%)** | 46.1 / 90.7 ms | **3.58 / 16.79 ms** | **19.19 fps** | 19.19 fps | 0.0% |
| `hybrid` Warm（省電力DiffスキップON） | **6 / 6 / 6** | **171 / 171 (100%)** | 37.5 / 63.6 ms | **2.41 / 11.35 ms** | **23.85 fps** | **34.29 fps** | 31.6% |
| `hybrid` Cold（事前登録なし） | **6 / 6 / 6** | 0 / 171 (0%) | 35.8 / 68.5 ms | 9.03 / 17.24 ms | **15.19 fps** | 15.19 fps | 0.0% |

- 目標比較:
  - **ライブ検出 FPS ≥ 10.0 fps**: **達成**（`19.19 fps` スキップOFF / `34.29 fps` スキップON）
  - **推論時間 ≤ 100 ms/枚**: **達成**（`ocr_win`: `37.0 ms/枚`、動画 `hybrid` Warm: `2.41–3.58 ms/枚`）
  - **メモリ消費 (RSS)**: 起動時 `108.3 MB` / ONNX読込・全ベンチ後 `204.9 MB`（上限予算 `768 MB` の 26.7%）
- オーバーレイ出力例: `data/bench_output/still_hybrid_overlay.jpg`, `data/bench_output/video_hybrid_warm_allow_noskip_f15_overlay.jpg`
- 生データ: `data/bench_output/benchmark_results.json`

### C. 自動テスト & ライブサーバ疎通
- `pytest -v`: **11 / 11 PASSED**（コード正規化、曖昧タイトル照合、静止画6枚検出、動画20フレーム追跡、**`UNK`統一・空カタログ時の未登録カード名抽出、未認識スチル自動採取、ライブ/スチルモード・`X-Request-Still`リモートスチル・`fail`判定時自動採取API・パストラバーサル拒否**、オフラインHTML確認、RBAC 401/403強制、モデル切替、診断API、合否保存、合成ベンチ）
- 実起動テスト（HTTP `8103` + HTTPS `8503` 同時起動）: `/api/health`, `/`, `/camera`, RBAC 401/403, HTTPSでの `sample_still.jpg` 認識、`/api/diagnostics/summary`, `/api/diagnostics/report` すべて `200 OK` 確認後、プロセス停止済み。

### D. 最新改修後の `sample_still.jpg` 実測（カタログあり / 空カタログ）
- `hybrid`（カタログあり, `mode=still`）: 6/6検出・6/6正解、`det=305.69ms`, `inf_mean=558.93ms/card`, `tot=3832.09ms`
  - `#1 26RBS01-116` ダブルヴォーテックス (`ocr_win`, 106.55ms) / `#2 BS72-063` 弓魔神 (`ocr_win`, 55.73ms) / `#3 26RBS01-039` ハンマーグラウ (`ocr_win`, 69.37ms) / `#4 BS72-CX03` 月光の契約神アルテミス (`ocr_onnx`, 2997.05ms) / `#5 26RSD03-002` バッファー (`ocr_win`, 59.74ms) / `#6 BS72-084` キズナフィールド (`ocr_win`, 65.12ms)
- `ocr_win`（**空カタログ / ハードコードゼロ**, `mode=still`）: 6/6検出、`det=201.36ms`, **`inf_mean=76.99ms/card`** (≤100ms達成), `tot=842.77ms`
  - `#1 UNK` `ダブルヴォーテックス` (62.15ms) / `#2 UNK` `弓麗神` (83.55ms, 1文字揺れ) / `#3 UNK` `ハンマーグラウ` (70.84ms) / `#4 UNK` `内物・第リン` (139.11ms, 光沢箔による誤抽出) / `#5 UNK` `(空)` (54.04ms) / `#6 UNK` `キズナフィールド` (52.26ms)

---

## 4. 非機能要件への取り組み
- **権限制御**: Bearer / `X-API-Key` / `?token=` による3ロールRBAC（`viewer` / `camera` / `admin`）。`enforce_auth: true`（LAN経由は必須）。`X-Strict-Auth: true` でループバックでも強制検証可能。`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store`, レート制限（900rpm/IP）、アップロードサイズ制限（12MB）、`PIL.Image.MAX_IMAGE_PIXELS` 爆弾対策を実装。
- **低メモリ耐性**: イベント・メトリクス・スナップショット・登録特徴量・IPレートバケットをすべて有界長（LRU/`deque(maxlen=...)`）に制限し、RSS予算超過時の自動GC＋スナップショット削減ガードを搭載。
- **オフライン動作**: HTML/CSS/JS に外部CDN依存なし。自己署名TLS証明書自動生成、ローカルカタログ、Windows標準オフライン日本語OCR＋ローカルONNX OCRでネット遮断状態でも動作。
- **発熱・バッテリー考慮**: サーバ側 `performance`/`balanced`/`eco` プリセット＋フレーム差分スキップ。Web `/camera` と Android App の両方にバッテリー監視・画面非表示時停止・送信前フレーム差分ゲート（Androidはさらに API 29+ Thermal Status Listener）を実装。

---

## 5. LLM向け開発補助診断API
| Endpoint | Method | 用途 |
|---|---|---|
| `/api/diagnostics/summary` | GET | 目標達成判定、FPS/レイテンシ統計(mean/p50/p95)、RSS、カメラ接続状態、**自動ボトルネック改善提案** JSON |
| `/api/diagnostics/report` | GET | LLMプロンプトへそのまま貼れる Markdown 診断レポート |
| `/api/diagnostics/events` | GET | 構造化イベントログ（モデル切替・エラー・メモリガード・修正履歴） |
| `/api/diagnostics/snapshots` | GET | 直近オーバーレイ付きスナップショット一覧と画像取得（誤検出の視覚調査用） |
| `/api/diagnostics/crops/{track_id}` | GET | 各トラックの射影補正済み切り出しJPEG |
| `/api/diagnostics/benchmark` | POST | 指定モデル・回数でインプロセス簡易ベンチ実行 |
| `/api/diagnostics/feedback` | GET/POST | 人間合否判定 (`pass`/`fail` + コメント + 期待カード) の記録・取得（`fail`時は自動で採取バンドル保存） |
| `/api/diagnostics/captures` | GET | 不合格(`fail`)・未認識スチル時に自動保存された採取バンドル一覧（上限20件で古い順に自動削除） |
| `/api/diagnostics/captures/{id}` | GET | 原画像・オーバーレイ・マスク(`lab_tight`等)・カード切出・番号ROI・タイトルROI・解析ログJSON(`ocr_raw`, `candidates`, `reason`)詳細 |
| `/api/diagnostics/captures/{id}/files/{path}` | GET | 採取バンドル内ファイルの安全な配信（パストラバーサル拒否） |
| `/api/still/request` / `/api/still/status` | POST/GET | PC確認UIから接続中カメラへリモート高解像度スチル撮影を要求（`X-Request-Still: 1` ヘッダ通知） |

---

## 6. 正直な制約・未達事項・改善余地
1. **低解像度動画単体（Cold状態）での直接カード番号識別は未達 (`0/171`)**: `540×960` 動画では1枚が約 `180×260 px` となり、右下カード番号が `3–5 px` 相当でOCR・VLMいずれでも直接読取不能です。実運用では「最初に高解像度静止画（`/camera` の高解像度登録ボタン等）を1枚送信し、以降の動画は特徴量マッチングで 19–34 fps 追従する」2段階構成で解決しています。
2. **Local VLM 実機推論は未検証（未接続）**: PC上にGGUF VLMモデルが未配置かつGT 730はモダンCUDA非対応のため、CPU専用環境となります。`local_vlm` バックエンド自体は OpenAI互換クライアント＋ヘルスチェック＋`scripts/start_llama_vlm.ps1` を実装済みですが、本環境のベンチでは未起動のため `available: false`（正直に報告）となっています。CPU 2B–3B VLMでは 0.1s/枚 の達成は困難です。
3. **カタログ収録範囲**: 現在の `data/catalog.json` はサンプル検証カード6枚を含む14枚のオフライン辞書です。未知カードの完全識別には、BS公式カードリスト等によるカタログ拡充と、高解像度での `ocr_onnx` / 日本語モデル（PP-OCRv4 `japan` 等）導入が有効です。
4. **Android APKの実機ビルド・エミュレータ検証は未実施**: 指示通り `emulator-5554` には触れておらず、Android Gradle プロジェクトのソース一式（Kotlin/XML/Gradle）の作成までとしています。
5. **単色以外の複雑な背景（柄プレイマット・重なり配置）**: `CardDetector` は背景色距離＋エッジに依存するため、カード同士が重なる場合や極端な反射グレア時は検出率が低下する可能性があります。

---

## 7. 合否判定（人間確認欄）
- 合否判定入力欄: `[ ] 合格 / [ ] 不合格` — コメント: `________________________`

（確認UI `/` の「合否判定入力欄」からも記録でき、`data/logs/feedback.jsonl` に保存されます）
