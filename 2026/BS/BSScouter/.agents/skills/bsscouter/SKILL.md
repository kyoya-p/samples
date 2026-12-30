---
name: bsscouter
description: BSScouter（バトルスピリッツ実カード認識サーバ Calude_Opus.5.6_xHigh）のアーキテクチャ・重なり認識(P0-P2)・高速化・ローカル無認証起動・診断手順・WASM 単独識別のリファレンス。「BSScouter」「カード認識」「重なり認識」「Opus版サーバ」「WASM」時に参照。
generated: AI
update: 2026-12-30
---

<!-- 🤖 AI 生成: 2026-12-30 作成（Calude_Opus.5.6_xHigh 実コードおよび data/logs/ai_diag_log.md の実測記録に基づく） -->

# bsscouter — Battle Spirits カード認識サーバ運用・開発リファレンス

## アクティブ実装とファイル構成

- **主対象プロジェクト**: `C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Calude_Opus.5.6_xHigh`
- **規約**: 全ソースファイル `< 50KB`（51,200 B 未満、50KB 制限対策として重なり処理は `occlude.py` へ分離）。AI 追記・新規ファイルには `# 🤖` マーカーを付与し、`data/logs/ai_diag_log.md` を常時同期する。
- **主要モジュール**:
  - `bscouter/__main__.py`: 起動口（HTTP `8102` / HTTPS `8502`）。ローカル利用既定で `no_auth=True`（トークン不要、認証が必要な場合のみ `--require-auth`）。
  - `bscouter/httpd.py`: 標準ライブラリ製 HTTP/HTTPS サーバ。`no_auth=True` 時は全 API・`/camera`・`/login`→`/` を無認証許可し、`/api/pairing`・QR からも `#t=` を除去。認証有効時は役割別トークン＋IP ロックアウト（8 回失敗/60 秒 → 429）。
  - `bscouter/detect.py`: Lab 背景差分＋Canny 輪郭＋非一様背景/チラシ向け適応二値化・寒色マスク補完（`_cluttered`）。
  - `bscouter/catalog.py`: SIFT（128 次元 RootSIFT 風 `uint8`）＋`32×46` 縮小絵柄の保存・FLANN 照合、`extract_grid()` による全画面 1 回 SIFT＋セル均等分割 `locate_in_scene()`、`names.json`（14,691 件）向け 2-gram 転置索引＋濁点正規化あいまい照合（`match_official_name` / `identify_by_title_readings`）。
  - `bscouter/occlude.py`: 重なり・部分遮蔽カード認識（P0/P1/P2）。マスク内正規化畳み込み相関（`masked_similarity_norm`）、前後関係判定（`overlap_front_corr`）、確定カード近傍の 4 自由度相似正面化＋異方スリーブ余白マスク（素カード `1.10/1.06`＋実スリーブ `1.22/1.14`）除外 SIFT＋4 自由度相似/同寸射影 RANSAC＋露出域特徴点一致率・2 位マージン検証（`search_neighbors`）、未説明前景帯 `UNK`（`detect_unexplained_strips`）、静止画発見カードのライブ追跡枠反映（`inject_still_occluded_tracks`）。
  - `bscouter/tracker.py`: ライブ映像フレーム間追跡。識別済みカードが他カードに覆われた場合（単一枠の部分重なり `IoU < 0.65`＋外観変化を含む）は `occluded=True` で `occluded_keep_s=12.0s` 保持し `look_corr` リセットを抑制。上側移動後に下側不在なら速やかに失効。
  - `bscouter/engine.py`: 検出→追跡→非同期識別→結果統合。JPEG 展開時縮小（`IMREAD_REDUCED_COLOR_2/4`、ライブ 1280px・スチル 2400px）、スチル優先（`still_busy` 時のライブ間引き）、OpenCV 4 スレッド化、高確度 `visual` 一致時（`similarity >= sure_sim` かつ `inliers >= 20`）の冗長 OCR 省略、不完全枠での高 inlier 元画像 `exact` 再照合・枠スナップ、自動学習の公式弾チェック＋縦横比ガード（`1.22 <= asp <= 1.62`）。
  - `bscouter/ocr.py`: RapidOCR ONNX による番号 OCR（通常枠＋クラシック最下部枠）と上下 2 方向タイトル OCR（`read_title_candidates`）。
  - `web/`: PC 確認画面（`index.html`, `app.js` — 起動時 QR 自動表示、スチル撮影、手動診断スナップショット保存）、スマホ Web カメラ（`camera.html`, `camera.js` — ライブ 960px 既定、手動スチル `manual=1` の PC 画面自動連動）。

## 起動・検証コマンド

```powershell
# サーバ起動（トークン不要・ローカル既定）
Set-Location "C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Calude_Opus.5.6_xHigh"
.\.venv\Scripts\python.exe -X utf8 -m bscouter
# -> PC: http://127.0.0.1:8102/   スマホ: https://<LAN-IP>:8502/camera

# 自動テスト全件実行（test_core + test_http + test_occlude）
.\.venv\Scripts\python.exe -X utf8 -m unittest tests.test_core tests.test_http tests.test_occlude -v
```

- **公式カタログ追加**: `.\.venv\Scripts\python.exe tools\fetch_catalog.py <弾コード>`（例: `BS73`）。原画像は保存せず SIFT＋縮小絵柄 `.npz` のみ生成。
- **Windows 固有の注意点**: `0.0.0.0:8102` 稼働中でも `127.0.0.1:8102` で別ソケットが開けてしまい通信を横取りするため、テストでは必ず空きポート (`0`) を使用する。

## 設計・運用上の実測知見（2026-12-28〜30）

1. **実スリーブ余白と 4 自由度相似正面化（重なり認識の要）**:
   - スリーブ入りカードは内側の公式カード四隅 (`exact`) より横方向が大きく（約 +10〜16%）はみ出すため、狭いマスクでは上側スリーブ縁が下側カードの縮小絵柄相関へ混入して `low_masked_sim` になる。素カード用 (`1.10/1.06`) と実スリーブ用 (`1.22/1.14`) の二重異方マスク＋正規化畳み込み平滑化で解消。
   - `exact` の 2〜4 px コーナー誤差を `getPerspectiveTransform` でカード外へ外挿すると近傍が大きく歪むため、近傍正面化には 4 自由度相似変換 (`_rectify_similarity`) を使う。
2. **不完全枠での不要 OCR・重複認識回避**:
   - 検出枠がカード半分だけを切り出した場合、`crop` 内だけでは欠損により `low_similarity` になっても `inliers` は高い。`catalog.match()` で `full_img` から `inv(crop_M) @ H` 再切出・相関検証することで、不要な `ocr`/`ocr_name`（~2 秒）と後続 `visual_scene` との重複検出を同時に防ぐ。
3. **誤学習 (`learned.npz` 汚染) 防止**:
   - チラシ等の大枠誤読や 2 枚連結枠での誤自動学習を防ぐため、① 公式辞書収録弾の未定義番号を除外（`official_sets` 基準）、② 縦横比 `1.22〜1.62` 外および部分遮蔽枠は自動学習しない。
4. **CPU ボトルネックと実測指標（6 論理コア・CPU のみ）**:
   - 1 枚 `visual` 照合: `37.7 ms`（SIFT `22.1 ms` + FLANN `9.9 ms`）。`OCR read_region`: `83.5 ms`。
   - 重複 3×3 タイル SIFT（9 ピラミッド・2 スレッド: `866.9 ms`）を全画面 1 回 `SIFT.detect`＋セル均等分割（`extract_grid`）＋4 スレッド化へ置換。
   - 実写 `SHOT id=6`（2 枚重なり・`hybrid`）: `count=2`（重複 0）、`identify_per_card=326.7 ms`、`total=1023.6 ms`（`slot=1: 45.5 ms`）。
   - 実カード重なり（462〜463 枚カタログ）: `65%/70%` 全 4 方向 4/4、`75%` 3/4、同一カード 2 枚 2/2、偽陽性 0 件。ライブ `submit_frame` `13.0 fps`（77.1 ms/frame）。自動テスト 56 件（`test_core` 30 + `test_http` 16 + `test_occlude` 10）。
5. **カメラ側 WASM オフロード検討メモ**:
   - 現行カタログ（463 枚）はディスク `.npz`（ZIP 圧縮）`12.33 MB`、展開後 `uint8` 記述子 `13.04 MB`（`float32` `52.15 MB`）＋縮小絵柄 `2.04 MB`。スマホ側 WASM 化時はカタログ登録カードの照合をカメラ側、`UNK` の OCR/LLM を PC 側とする分担案あり（実機速度未実測）。
   - 🤖 **クライアント単独の識別は成立（2026-12-30 試作、PC の Chrome で計測・スマホ実機は未計測）**: SIFT 入りの既製 WASM `@banou/opencv-wasm` 0.0.6（OpenCV 5.0.0＋contrib、Apache-2.0、48.4 MB・gzip 14.6 MB）へ、`locate_in_scene()` 相当（全画面 SIFT → FLANN → RANSAC → 絵柄相関 → 重なりマスク）を移植。画像はサーバへ送らない。
   - 🤖 精度: 実機の採取画像 51 枚で、サーバ版の記録 延べ 35 種のうち 24 種と一致。サーバ版に無い 13 種も特定し、全て目視で正しい。誤認識 0・重複 0。一致しない 11 種のうち 6 種は 21:21:53 の密な重なり（`search_neighbors` 相当は未移植）。サンプル 16 枚は 91/96・誤認識 0。
   - 🤖 速度: 1 画像の中央値 0.46〜1.87 秒（1 スレッド、サーバ稼働中に 2〜3 並列・低優先度で計測）。初回起動は WASM 1.1〜31 秒＋索引作成 1.0〜6.6 秒で、PC の負荷により大きく変動。
   - 🤖 縮小絵柄だけの方式は不採用: SIFT の無い `@techstark/opencv-js` 5.0.0（docs.opencv.org の配布物と同じ）でも動き、照合は 1 枚 26 ms。サンプルは 94/96 だが、実機画像ではサーバ版 35 種中 8 種しか一致せず、`26RBS01-039` を `26RBS01-105` と誤認識（類似度 0.61）。
   - 🤖 組み込み時の制約: 上記 2 つの既製 WASM は `new Function` を使うため、`httpd.py` の現行 CSP（`default-src 'self'`）では起動しない。`'wasm-unsafe-eval'` だけでも不可で、`'unsafe-eval'` の許可か、これを使わない自前ビルドが必要。
   - 🤖 容量: プログラムは一定、照合データはカード数に比例。1 枚あたり SIFT 29,920 B＋縮小絵柄 4,416 B（gzip 後 約 26.7 KB）。463 件で gzip 12.4 MB、公式全 14,691 件なら比例計算で約 393 MB（展開後 504 MB、`float32` 索引 1.65 GB）。
   - 🤖 カタログ未登録カードは単独版では特定できない（OCR が必要。サーバ版の OCR モデルは計 31.7 MB。ブラウザ用の `@paddleocr/paddleocr-js` 0.4.2 は公開済み・未検証）。
6. **診断情報採取**:
   - 静止画未検出/未認識（10 秒間隔上限）、ライブ連続 UNK 20 フレーム（60 秒間隔上限）、`POST /api/verdict` (`fail`)、および PC 画面「いまの状態を保存」で `data/snapshots/*.zip` を採取。
   - 🤖 上限 20 件で古い順に自動削除。事後検証に使う分は先に別フォルダへ複製する。室内や書類も写り込むため、内容を外部へ送らない。
7. 🤖 **同一カードの多重出力（2026-12-30 確認・コード未修正）**:
   - 現象: 実物 4 枚の重なりのスチル（21:21:54）で `26RSD03-013` が 3 件（枠どうしの IoU 0.96〜0.98）＋確定カード内側の `UNK` 断片 2 件。21:48:15 のスチルでも `26RSD03-013` が 2 件。上記 4 の「重複 0」は `SHOT id=6` に限った結果。
   - 原因: `detect.py` の `_split_even` が等分した `split` 断片が、それぞれ `catalog.match()` の元画像再照合で同じカード全体の枠へスナップされる。`engine.py` の `recognize()` にスナップ後の重複除去が無く、`occlude.py` の `rescue_still()` の除去は `visual` 以外の枠だけが対象。
   - 修正条件（隔離コピー・スチル 4 件で確認）: 重複除去（同一 No・IoU 0.8 以上）だけでは探索の起点が減り、21:21:54 で `26RSD03-007` を取り逃す。重複除去＋面積の 85% 以上が確定枠内にある `UNK` 断片の除去＋`search_neighbors(max_rounds=3)` で 4 枚ちょうど・重複 0。残り 3 件に悪化なし。
8. 🤖 **実機の処理速度（2026-12-30・Android Chrome 159・スマホ Web カメラ）**:
   - 接続全体の平均処理は 19:45 回 5.15 fps、21:08 回 6.34 fps、21:45 回 5.98 fps（接続約 8 分時点）で、目標 10 fps に未達。上記 4 の `13.0 fps` はオフライン計測値。スチル処理が無い間は 11〜12 fps。
   - `still_busy` の間はライブのフレームを全て破棄する。スチル所要の中央値/最大は 3.9/14.6 秒、5.3/20.0 秒、1.5/7.9 秒（21:45 回は接続約 8 分時点）。時計・キーボード・紙などを `UNK` として検出し、自動スチルと OCR が起動していた。
   - 計測時は IntelliJ IDEA (`idea64`) が PC 全体の CPU の 43.7%、サーバが 8.9% を使用。fps を測る時は他アプリの CPU 使用も記録する。
9. 🤖 **無認証既定 (`no_auth`) の影響（コード未修正）**:
   - `Handler.auth()` が `X-BSS` 検査より前に `admin` を返すため、別サイトの `Origin`・`X-BSS` 無しの `POST /api/diag/params`・`/api/model` が 200。`--require-auth` では 401（隔離コピーに HTTP クライアントで確認、実ブラウザは未確認）。
   - 無認証時の App 用 QR には `t=` が無い一方、`PairInfo.kt` は `t` 16 文字以上を必須とするため、Android App の新規ペアリングは不可（コード確認、実機は未確認）。
10. 🤖 **テストと文書**:
    - `test_pairing_qr` は OpenCV の QR 復号が乱数 URL で時々失敗する（各 238 回中、App 認証付き 16・Web 認証付き 6・App 無認証 7）。失敗したら単独で再実行して判別する。
    - 自動テストは隔離コピーで 3 組同時に実行できる（`test_core` 72.0 秒、`test_occlude` 36.0 秒、全体 73 秒）。
    - 公式カードリストとの照合（2026-12-30）: 収録弾 274 件の増減なし。名称は 5 弾（`BS72`・`BS73`・`26RBS01`・`26RSD03`・`BS61`）だけを照合し、欠落と相違なし。カタログは 463 件（公式 460＋学習 3）・377 No。
    - `README.md` の未反映: 自動スナップショット、無認証既定と `--require-auth`、`occlude.py`・`ocr_name`、同じ顔ぶれの自動スチル上限（記載 3 回・実装 8 回）、OCR の最小カード高（記載 620px・実装 450px、`diag.py` の所見文も 620px）、カタログ件数（記載 352 件・268 No）。
    - `C:\Users\kyoya\projs\samples\2026\BS\BSScouter\LLMs.md` の `Calude_Opus.5.6_Max` は、実フォルダ `Calude_Opus.5.6_xHigh` と不一致。

11. 🤖 **カードを差し替えても前の番号が残る（2026-12-30 実機の記録で確認・修正はコード未反映）**:
    - 現象: 22:41:35 と 22:45:21 の採取で、画面は `26RSD03-X01` のまま、実物は `26RSD03-007` と `26RBS01-039`（目視）。
    - 原因（コードの確認。テストでの再現は未実施）: ライブで識別するのは `PENDING`・`UNKNOWN` の枠だけ（`engine.py:556`）。識別済みの枠は、見た目の相関が `swap_corr=0.45` を 3 フレーム続けて下回った時だけやり直す（`tracker.py:122`）。
    - 実測の相関: 同じ場所に置いた別カードは 0.60〜0.80（7 組）で、0.45 では検知できない。差し替えていないカードは中央値 0.941、0.85 未満は 498 回中 67 回（`sample_video.mp4`）。
    - 差し替えを検知しても `Track.history` を消さない（`tracker.py:127`）ため、前の番号との多数決になる（コードの確認）。
    - 修正案（隔離コピー、テスト未実施）: 相関 0.85 未満で画像照合だけをやり直し、3 回続けて確かめられなければ `UNK` に戻す。やり直しで 22:45:21 は正しい `26RBS01-039` になるが、22:41:35 は反射のため候補なし。
12. 🤖 **自動学習が上下逆の画像を登録する（2026-12-30 確認・修正はコード未反映）**:
    - `learned.npz` 6 件のうち、`26RSD03-007`（22:06 登録）と `26RSD03-013`（22:24 登録）が上下逆。公式画像との一致度は -0.249 / -0.082、180 度回すと 0.462 / 0.437。登録済みの 2 件は未処理。
    - 原因（コードの確認。テストでの再現は未実施）: カード名 OCR（`ocr_name`）の記録に `flip` が無く（`engine.py:331`）、`_after_still` が「逆さではない」として登録する（`engine.py:458`）。
    - 修正案（隔離コピー、テスト未実施）: `flip` を記録し、公式画像がある番号は一致度 `min_sim`（0.64）以上の向きでだけ登録する。
13. 🤖 **PC が混んでいる時の検証**: CPU が埋まっている間、優先度 `BELOW_NORMAL` の検証はほとんど進まない（2026-12-30、経過 1315 秒で CPU 使用 1.0 秒）。並行数を増やす前に負荷を確認する。

## 🤖 他モデル SubAgent 報告ログ要約（2026-12-30 終了・本エージェント未再検証）

- **Gemini Neon xHigh Builder (`Gemini_Neon_xHigh`, 終了済)**:
  - **ログ記載内容**: `/ws/camera` の `len(b) > 350_000` 誤スチル判定と 4 秒自動 `takePhoto()` 撤廃による LIVE/STILL 厳格分離、遠景 550px カード向け両向きタイトル OCR＋公式辞書 14,691 件 2-gram 照合。
  - **SubAgent 報告値（未再検証）**: `pytest` 12/12 PASSED、実機 1080×1920 ライブ `15.28 FPS`（推論 `2.25 ms/枚`, 合計 `62.31 ms/frame`）、`sample_still.jpg` 6/6、`sample_video.mp4` `38.53 FPS`、実機遠景スナップショット 4 件で最大 4/6（誤認識 0）。
- **Gemini Helium xHigh Builder (`Gemini_Herium_xHigh`, 終了済)**:
  - **ログ記載内容**: `mode`（`live`/`still`）切替、`UNKNOWN_CARD_NO = "UNK"` 統一、未登録カード向け汎用タイトル帯 OCR（`extract_title_candidate()`）、未認識スチル・`fail` 判定時の自動採取バンドル（`data/captures/<id>/`・上限 20 件・参照 API）。
  - **SubAgent 報告値（未再検証）**: `pytest` 11/11 PASSED、`sample_still.jpg` `hybrid` 6/6（`det=305.69 ms`, `inf_mean=558.93 ms/card`, `tot=3832.09 ms`）、空カタログ `ocr_win` `inf_mean=76.99 ms/card`（`tot=842.77 ms`）。

