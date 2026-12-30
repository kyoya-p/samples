<!-- 🤖 AI生成 (Claude Opus 5.6) -->
# BSCardScouter

定点カメラの映像からバトルスピリッツのカードを見つけ、画像1〜6…のカードNoを重ねて表示する。要件は `../app.md`。

## 構成

```
スマホ (カメラApp)                         PC (認識App  HTTP 8102 / HTTPS 8502)
 a. Android App (android/)     ─ HTTPS ─▶ 検出 → 追跡 → 識別 → 重ね描画 ─▶ 利用者画面 (web/index.html)
 b. ブラウザ (/camera)            映像          └ 診断API /api/diag ─▶ LLM (開発補助)
        ◀── 結果・送信間隔・静止画要求 ──
```

| 場所 | 内容 |
|---|---|
| `bscouter/detect.py` | カード外形の検出。背景色との差 + 輪郭線。隣接カードの連結は他カードの寸法で分割 |
| `bscouter/catalog.py` | 公式カードリスト由来の特徴 (SIFT + 32×46 の縮小絵柄) との照合 |
| `data/catalog/names.json` | 🤖 全収録弾の No → 公式カード名。`tools/fetch_catalog.py --names` で更新 |
| `bscouter/ocr.py` | 右下の No 印字の OCR (PP-OCRv6)。B/8・S/5 等の誤読を実在の収録弾コードで補正 |
| `bscouter/llm.py` | Local LLM (llama.cpp)。必要時だけ起動、空きメモリ不足・5分未使用で終了 |
| `bscouter/engine.py` `tracker.py` | 追跡で No を引き継ぎ、新しいカード・差し替え時だけ識別 |
| `bscouter/httpd.py` `security.py` | HTTP/HTTPS、役割別トークン、自己署名証明書 |
| `android/` | CameraX の定点カメラApp (minSdk 28)。APK は `dist/BSCardScouterCamera-debug.apk` |
| `config/models.json` | モデル構成の定義 |
| `tools/` `tests/` | カタログ取得・実測・結合試験 |

## 起動

```powershell
.\setup.ps1                 # 初回のみ。venv とカタログ (BS72, 26RBS01, 26RSD03)。-Sets で収録弾、-Llm qwen|paddle|all で LLM を追加
.\start.ps1                 # -Local で PC 内のみ
```

1. 表示された「利用者画面」の URL を PC で開く。
2. 「カメラ接続」の QR をスマホで読む (Android App またはブラウザ)。ブラウザは自己署名証明書の警告を承認。
3. 「開始」。カードは全体が写り、互いに離れ、無地に近いマットの上が条件。

スマホから届かない時は、Windows ファイアウォールで 8502 の受信許可 (プライベートネットワーク) が必要。

Android の再ビルドは `pwsh android/build.ps1` (Android SDK platform 37 / build-tools 36.0.0)。

## モデル切替

利用者画面の「モデル」または `POST /api/model {"id": "..."}`。

| id | 段の順序 | 用途 |
|---|---|---|
| `hybrid` (既定) | 特徴照合 → OCR で検算 | 通常 |
| `hybrid_llm` | 上記 → 未解決だけ Local LLM | カタログ外のカードがある時 |
| `visual` | 特徴照合 | 最速 |
| `ocr` | 印字OCR | カタログ無し。カード高さ 620px 以上 |
| `llm_qwen` / `llm_paddle` | Local LLM のみ | 比較用 |

LLM の追加・変更は `config/models.json` の `llm` に追記。`base_url` を書けば起動済みの OpenAI 互換サーバも利用可。

## カード名

<!-- 🤖 AI 追記 (2026-12-28) -->
- 決定順: 公式名 (`names.json`・公式カタログ) → 訂正画面での入力 → 題名の OCR。OCR と入力で得た名称は `learned.npz` に登録済みのカードへ保存
- 名称が空・誤読のまま学習されたカードは、サーバ起動時に公式名へ自動訂正
- 題名の OCR は誤読あり (例 `G∴B モンカラー` → `二G∴Dモンカラー`)。新しい収録弾の発売後は `--names` の再実行を推奨

## 実測結果

正解Noは [公式カードリスト](https://www.battlespirits.com/cardlist/) と目視で照合 (`tests/expected.json`)。
PC: 物理3コア / GPU不使用。計測中も他の処理が動作 (開始時の CPU 使用率 30.9%)。サーバを起動し HTTP 経由で計測した値。

**静止画 `sample_still.jpg`** (3472×4624、5回の中央値、`results/bench.json`)

| モデル | 検出 | 正 / 誤 | 検出 | 推論 / 枚 | 合計 (6枚) |
|---|---|---|---|---|---|
| hybrid (既定) | 6/6 | 6 / 0 | 52.7 ms | 85.8 ms | 566.2 ms |
| visual | 6/6 | 6 / 0 | 54.4 ms | 43.8 ms | 323.9 ms |
| ocr | 6/6 | 4 / 1 | 50.6 ms | 294.1 ms | 1815.3 ms |
| llm_qwen (1回、CPU 57%) | 6/6 | 2 / 1 | 401.0 ms | 7,278 ms | 44.1 秒 |
| llm_paddle (1回、CPU 34%) | 6/6 | 2 / 0 | 263.4 ms | 25,059 ms | 150.6 秒 |

識別結果 (hybrid): 1 `26RBS01-116` ◎、2 `BS72-063` ○、3 `26RBS01-039` ◎、4 `BS72-CX03` ◎、5 `26RSD03-002` ◎、6 `BS72-084` ◎。重ね描画は `results/still_hybrid.jpg`。

**映像 `sample_video.mp4`** (540×960、HTTPS で25秒送信、`results/bench.json`)

| 項目 | 値 |
|---|---|
| 処理 FPS | 12.07 (302 フレーム、破棄 0。送信間隔の上限は 12 FPS) |
| 6枚検出 | 301 / 302 フレーム (残り1は先頭フレーム) |
| 表示された No | 正 1787 / 誤 0 / 識別前の空欄 19 |
| 全6枚の識別まで | 0.58 秒 |
| 検出 | 中央値 24.4 ms / 95% 41.0 ms |
| 推論 / 枚 (初回のみ) | 中央値 52.1 ms |
| 1フレーム全体 / 往復 | 中央値 31.6 ms / 33.0 ms |
| サーバ使用メモリ | 324 MB |

**負荷の影響**: 開始時の CPU 使用率 74.9% では hybrid 111.6 ms/枚・映像 11.71 FPS (`results/bench_load75.json`)、98.5% では 182.2 ms/枚・10.43 FPS (`results/bench_busy.json`)。どちらも画像縮小の高速化前のコード。

**撮影条件の悪化** (静止画を長辺1280pxにして加工、`results/stress.json`): 18条件すべて誤答 0。

| 条件 | 正 / 6 |
|---|---|
| 縮小 (960・640px)、回転 45・90・180°、斜め 10・20%、明るさ ×0.4・×1.6、ノイズ、JPEG 品質20 | 6 |
| 反射 | 5 |
| 明るさ ×0.2、ぼけ σ2 | 4 |
| 手ぶれ 9px | 2 |
| ぼけ σ3.5、手ぶれ 17px | 0 (「不明」表示) |

**結合試験**: Android App の通信コード × 実サーバで 171 フレーム 11.18 FPS・6枚一致、偽の証明書とトークンを拒否。実 Chrome でカメラページ → 認識 → 利用者画面 (訂正・合否記録・モデル切替・画像確認) が動作。同じ PC で Chrome を動かした時のカメラページは 8.6〜11.7 FPS。

状態の記号: ◎ 絵柄と印字が一致 / ○ 一方で識別 / △ 要確認 (LLM のみ・印字が不鮮明) / ★ 人が確定 / ？ 不明

## 未達・制約

- **推論 0.1 秒/枚は PC の負荷しだい**。CPU 使用率 31% では達成 (85.8 ms)、75% 以上と、同じ PC で Chrome を動かした時 (101.8 ms) は超過。カード1枚あたりの値で、6枚まとめた静止画1枚では約 0.6 秒
- **Local LLM 単独は速度・精度とも目標未達**。このため既定では特徴照合を主とし、LLM は切替で利用
- 🤖 Android App のカード名表示 (2026-12-28) はソース修正のみ。ビルド・単体テスト未実施のため `dist/` の APK は旧版。`pwsh android/build.ps1` で再ビルドが必要
- **Android 実機は未検証**。発熱・電池・撮影 FPS・画質は不明 (エミュレータも割り当て上、未使用)。APK はビルドと通信試験まで
- `BS72-063` は印字がぼけて OCR で検算できず ○ 止まり。`ocr` 単独では `BS72-053` と誤答 (△ 要確認と表示)、`BS72-084` は不明
- 映像サンプルは 540×960 で印字を読めず、映像だけでは全カードが ○。◎ には高解像度静止画が必要 (Android App は自動撮影)
- カタログは 3 弾・352 件 (268 No) のみ。全弾での速度と精度は未確認。カタログ外は「不明」となり、訂正で学習
- 照合のしきい値は同じサンプルで決定。別の部屋・照明・カードでの精度は未確認
- 背景は無地に近いマットが前提。画面端の物を1枚余分に検出することがある (斜め 10・20% で各1件)。斜め 20% 以上では1枚を2枚に分割することがある
- LLM は 1.1〜1.7 GB のメモリを使用。空きが足りない時は起動しない

## 非機能

- 権限: camera (送信のみ) / viewer (閲覧・訂正・合否) / admin (設定・診断) のトークン。Android は QR の証明書指紋だけを信頼し、LAN 外の宛先を拒否
- 映像は PC のメモリ上のみ。保存は `POST /api/diag/snapshot` を呼んだ時だけ (最大20件)
- 低メモリ: 空き 400MB 未満で LLM 終了と送信抑制。フレームは溜めず、処理中に来た分は破棄
- オフライン: 起動後は LAN 内で完結。通信は `setup.ps1` / `fetch_catalog.py` の時だけ
- 発熱・電池: 端末の熱状態 severe 以上で 3fps、電池 15% 以下 (非充電) で 5fps。通信失敗時は待ち時間を倍増 (最大8秒)
- 高解像度静止画: 未検算のカードがある時だけ自動撮影。同じ顔ぶれでは3回まで
- 公式画像は保存せず、特徴と縮小絵柄だけを保持

## 開発補助 API (LLM 向け)

`Authorization: Bearer <data/secrets.json の admin>`。一覧は `GET /api/diag/schema`。

| 入口 | 内容 |
|---|---|
| `GET /api/diag` | 最初に見る。FPS・段ごとの ms・端末の電池/熱・`findings[]` (数値から導いた所見と確認先) |
| `GET /api/diag/tracks` | カードごとの候補・得点・棄却理由・OCR 生文字 |
| `GET /api/diag/events?since=` | 構造化ログ (端末側のエラーを含む) |
| `GET /api/diag/frame.jpg` `card.jpg` | 原画像・検出マスク・カード切り出し |
| `POST /api/diag/params` `camera` | しきい値の変更、端末への指示 (解像度・画質・ライト・静止画) |
| `POST /api/diag/snapshot` | 再現用一式を zip 保存 |
| `POST /api/diag/evaluate?expect=No,No` | 画像1枚を全モデルで比較 |

## 試験

```powershell
.venv\Scripts\python -m unittest tests.test_core tests.test_http
.venv\Scripts\python tools\bench.py --still <jpg> --video <mp4> --profiles hybrid,visual,ocr --out results/bench.json
.venv\Scripts\python tools\stress.py <jpg>                       # 撮影条件の悪化
.venv\Scripts\python tools\app_client_check.py <mp4> <jpg>       # Android App の通信コード × 実サーバ
.venv\Scripts\python tools\ui_check.py <mjpeg> <jpg> work\ui     # 要 playwright と Chrome。mjpeg は疑似カメラ用に変換した映像
```

## 合否判定 (人間)

利用者画面の「合否判定」に入力 (`data/verdicts.jsonl` へ性能値と共に記録)、または以下に記入。

`[ ] 合格 / [ ] 不合格` — コメント: `________________________`
