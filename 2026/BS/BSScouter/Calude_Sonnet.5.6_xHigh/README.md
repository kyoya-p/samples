<!-- 🤖[AI 生成 (Claude)] ファイル全体。正解番号は AI の目視読み取りで、人の確認が必要 -->
# BSCardScouter

定点カメラの映像から Battle Spirits カードを検出し、カード No を重ねて表示するシステム。

## 合否判定 (人が記入)

- a. `[ ] 合格`
- b. `[ ] 不合格`
- コメント: `________________________`

利用者確認画面 (`/viewer`) からの記録も可能 (保存先 `data/verdicts.jsonl`)。

## 構成

```
カメラ (定点)                        認識サーバ (PC, FastAPI)                 利用者 (ブラウザ)
ブラウザ /camera か Android アプリ ─▶ 検出 → 追跡 → 照合 (同期)          ─▶ /viewer: 重畳映像・確定・合否判定
                 ◀─ 枠と番号 ─         └─ OCR / LLM (別スレッド)
                 ─ 高解像度写真 ─▶ (番号が読めない時にサーバが要求)
                                      /api/v1/diag/*                        ◀─ 開発補助の LLM
```

| 場所 | 内容 |
|---|---|
| `server/bsscouter/detector.py` | 背景の色統計からのカード検出、左上から右下への採番 |
| `server/bsscouter/rectify.py` | 傾き補正 |
| `server/bsscouter/gallery.py` | 登録済み画像との照合 (NCC、ORB) |
| `server/bsscouter/ocr_engine.py`, `cardno.py` | OCR (RapidOCR) の複数切り出し投票、番号の書式補正 |
| `server/bsscouter/llm_engine.py` | Local LLM (llama.cpp + Qwen3.5-0.8B)。OS 割当のループバックポートで起動 |
| `server/bsscouter/pipeline.py` | 追跡、差し替え検知、非同期読み取り、利用者確定 |
| `server/bsscouter/server.py`, `security.py`, `certs.py` | HTTP / HTTPS API、権限、自己署名証明書 |
| `server/bsscouter/diag.py` | 開発補助の診断 |
| `server/bsscouter/static/` | カメラ画面、利用者確認画面 |
| `android/` | Android アプリ (`app`: CameraX、`client-core`: 通信と送信間隔) |
| `tests/`, `tools/` | 単体テスト、実測、ブラウザ E2E、Android 結合試験、モデル取得 |
| `docs/` | 実測結果 (`measurement.json`)、重畳画像、画面の画像 |

## 起動手順 (Windows PowerShell)

```powershell
cd C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Calude_Sonnet.5.6_xHigh
mise x uv@0.13.15 -- uv sync --python 3.12
$env:PYTHONPATH = "server"; $env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe -m bsscouter
```

- `.\run_server.ps1` / `.\stop_server.ps1`: 上記の起動と停止のスクリプト (**未実行**)
- HTTP `8101` / HTTPS `8501`
- PC での利用者確認: `http://127.0.0.1:8101/viewer`
- スマホ: 起動時に表示される `https://<PCのIP>:8501/camera?token=...` を開く。自己署名証明書の警告の承認が必要
- LAN から繋がらない場合は Windows ファイアウォールの 8501 を確認 (実機からの接続は未確認)

### 使い方

1. カメラを固定し、単色の机の上にカードを重ならないように配置
2. カメラ画面で開始。番号が読めない大きさの場合、サーバが写真を要求して自動送信
3. 利用者確認画面で「?」付きと未識別のカードを確定 (確定内容は登録され、以後の照合に使用)

### 主な引数

| 引数 | 内容 |
|---|---|
| `--engine hybrid\|match\|ocr\|llm` | 認識方式 (既定 `hybrid`: 照合 → OCR → LLM)。画面からも切替可 |
| `--ocr-model small\|medium` | OCR モデル |
| `--llm-model <名前>` | `models/llm/<名前>/` のモデル |
| `--llm-url <URL>` | 起動済みの OpenAI 互換サーバを使用 (未試験) |
| `--no-llm-fallback` | hybrid で LLM を不使用 |
| `--require-token` | この PC からの接続にもトークンを要求 |
| `--low-memory` | 保持フレーム 5、カメラ 1 台に制限 (未試験) |

### 追加モデル (任意)

標準の OCR (small) はパッケージ同梱。以下は取得時のみネットワークが必要。

```powershell
.\.venv\Scripts\python.exe tools\fetch_models.py llm          # 約 0.74GB
.\.venv\Scripts\python.exe tools\fetch_models.py ocr-medium   # 約 0.14GB
mise install github:ggml-org/llama.cpp@b13171                 # llama-server
```

### Android アプリ

`android\local.properties` に `sdk.dir` を設定して実行。

```powershell
cd android
mise x java@temurin-21.0.13.1+2.0.LTS gradle@9.6.1 -- gradle :app:assembleDebug
```

APK: `android\app\build\outputs\apk\debug\app-debug.apk`。アプリにサーバ URL、camera トークン (`data\tokens.json`)、証明書の指紋 (起動時に表示) を入力。

## 開発補助の診断 API (admin)

最初に `/api/v1/diag/report.md` を読む (気づき、処理時間、カードの状態、直近の出来事、API 一覧)。

| API | 内容 |
|---|---|
| `GET /api/v1/diag` | API 一覧 |
| `GET /api/v1/diag/summary` | 状況 (JSON) |
| `GET /api/v1/diag/events` | 識別・読み取り・エラーの履歴 |
| `GET /api/v1/diag/frames`, `/frames/{camera}/{seq}.jpg` | 保持中のフレーム |
| `GET /api/v1/cameras/{camera}/tracks/{id}/crop.jpg` | 補正後のカード画像 |
| `POST /api/v1/diag/replay` | 保持フレームを別方式で再解析 |
| `POST /api/v1/diag/client` | 端末状態の受信 (電池、発熱、送信 fps、エラー) |

## 非機能要件

| 項目 | 対応 | 限界 |
|---|---|---|
| 権限 | admin / camera の 2 トークン、Host・Origin 検査、CSP、本文と画素数の上限、Android は証明書の指紋固定 | この PC からの接続はトークンなしで admin (`--require-token` で無効化)。Android アプリは暗号化なしの http も接続可 |
| オフライン | 認識はローカルのモデルのみ | ネットワーク遮断状態での試験は未実施 |
| 低メモリ | 読取待ち 12、履歴・カメラ数の上限、`--low-memory` | メモリ不足状態の試験は未実施 |
| 発熱・電池 | 静止時の間引き、非表示時の送信停止、電池 20% 未満と高温・高負荷で減速 | 実機の発熱・電池消費は未計測 |

保存されるデータ: 登録カード画像 (`data\gallery`)、トークン、合否判定、ログ、証明書 (`certs`)。受信フレームはメモリ上のみ。

## 実測結果 (2026-12-27)

環境: Windows 11、AMD Ryzen 5 5500、RAM 約 23GB、CPU のみ。測定中の PC 全体の CPU 使用率 76% (他の処理を含む)。通信は同一 PC 内。

### sample_still.jpg (3472x4624)

検出 6/6 (検出 169ms)。

| # | 目視の番号 | OCR | LLM 単体 |
|---|---|---|---|
| 1 | 26RBS01-116 | 一致 | 一致 (要確認) |
| 2 | BS72-063 | **BS72-053** (要確認) | BS79-063 (要確認) |
| 3 | 26RBS01-039 | 一致 | 25RBS01-009 (要確認) |
| 4 | BS72-CX03 | 一致 | 読取不可 |
| 5 | 26RSD03-002 | 一致 | 28RSD03-002 (要確認) |
| 6 | BS72-084 | 一致 | 一致 (要確認) |
| 正解 | | 5/6 | 2/6 |
| 1 枚の時間 p50 / p95 | | 1.14s / 2.93s | 10.1s / 24.9s |
| 全体 | | 9.3s | 75.0s |

### sample_video.mp4 (540x960, 15fps, 171 フレーム)

送信は試験スクリプト (ブラウザのカメラ画面の値は表の下)。全条件で全フレーム 6 枚を検出。時間は p50 / p95 (ms)。検出時間は検出を実行したフレームのみ。識別はカード 6 枚 × フレーム数の延べ。

| 条件 | 識別 (正 / 要確認 / 未識別 / 誤) | 検出 ms | 照合 ms | サーバ全体 ms | 往復 ms | fps |
|---|---|---|---|---|---|---|
| 未登録、10fps 送信 | 0 / 0 / 684 / 0 | 20 / 48 | 20 / 54 | 43 / 101 | 48 / 107 | 10.0 |
| 静止画を登録後、10fps | 570 / 114 / 0 / 0 | 15 / 34 | 19 / 38 | 36 / 69 | 42 / 76 | 10.0 |
| 利用者確定後、10fps | 684 / 0 / 0 / 0 | 13 / 22 | 8 / 20 | 25 / 48 | 29 / 53 | 10.1 |
| 利用者確定後、連続送信 | 1026 / 0 / 0 / 0 | 14 / 21 | 8 / 25 | 26 / 46 | 29 / 51 | 30.7 |

- 静止画の登録 (6 枚の読み取り): 4.7s
- 静止画を 962x1280 に縮小して 30 回送信: 180/180 正、サーバ全体 26 / 91ms、10.2fps
- ブラウザのカメラ画面 (Edge の疑似カメラに sample_video を入力): 送信 **8.5fps**、往復 65ms

### テスト

| 内容 | 結果 |
|---|---|
| `pytest` | 46 件合格 (非推奨警告 1 件) |
| `tools/e2e_browser.py` | 全項目合格 |
| `tools/android_it.py` (Android の通信部と実サーバ) | 4 件合格 |
| 同 (Android の画面、Robolectric) | 3 件合格。設定画面、入力の拒否、権限拒否時の表示、認識結果の重畳 |

画面テストは端末・エミュレータを使わず PC 上で実行し、映像と写真は `sample_still.jpg` から渡す。画面の画像は `docs/android_screen_start.png`, `android_screen_live.png` (映像はテストが合成。往復時間の表示はテスト用の時計で、実測値ではない)。

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe tools\evaluate.py --llm
.\.venv\Scripts\python.exe tools\e2e_browser.py
.\.venv\Scripts\python.exe tools\android_it.py
```

サンプルは `..\Gemini_Herium\samples` を参照 (環境変数 `BSSCOUTER_SAMPLES` で変更可)。

## 未達・未確認

| 項目 | 状況 |
|---|---|
| 映像だけでの番号識別 | 不可。540x960 の映像ではカードが約 110x160px で番号が読めず、写真での登録か利用者の確定が必要 |
| 誤読 | BS72-063 を BS72-053 と読む (「?」付きで表示) |
| 推論 0.1s/枚 | ライブの照合はフレーム単位で中央値 0.1s 以内 (未登録時の p95 は 101ms)。OCR (約 1.1s/枚) と LLM (約 10s/枚) は未達 |
| ライブ 10fps | スクリプト送信は達成。ブラウザのカメラ画面は 8.5fps で未達 |
| LLM の精度 | 単体で 2/6 |
| 汎用性 | OCR の切り出し位置と照合の閾値はサンプル 6 枚で調整。他のカードの精度は未確認。同じ絵柄で番号が違う再録は照合で区別不可 |
| 正解番号 | AI の目視。人の確認が必要 |
| Android アプリ | カメラ機器 (CameraX) の動作と実機表示は未確認。エミュレータは不使用 (`emulator-5554` は操作禁止、測定時の空き RAM 約 5GB)。lint 未実行、Gradle Wrapper なし |
| 実機のスマホ | ブラウザ版も含め、LAN 接続・写真撮影・発熱・電池は未確認 |
| `run_server.ps1` / `stop_server.ps1` | 未実行 |
