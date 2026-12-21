<!-- 🤖 AI生成: recon_pipeline.ps1 report による自動生成 -->

# 会議録画 テキスト化→動画再現 OpenLLM 比較レポート

- 対象: `G:\マイドライブ\tmp\1218\*.webm` × 5 ファイル（各先頭 60 秒、30秒セグメント×2本）
- 視覚評価: 上下比較画像 `1024x1080`（上=元画面、赤線、下=再現画面）、対象セグメント `0,1`
- 動画再現: 各モデルのテキスト出力のみから `scene.json` 生成 → Node HTML + ヘッドレス Chrome (`1624x842`) + `Microsoft Haruka Desktop` TTS + ffmpeg
- 共通評価モデル: `gemma-4-12B-it-Q4_0.gguf` (+ `mmproj-gemma-4-12B-it-Q8_0.gguf`) + ffmpeg SSIM
- スコア式: `総合 = 0.4 * 視覚V + 0.4 * 音声A + 0.2 * SSIM S`（判定: `>=80` A (高評価) / `60-79.9` B / `<60` C）
- 再現コマンド: `mise run recon-all`
- 機密保護: 社外送信なし（すべてローカル実行）。本レポートにはスコア・判定・処理時間のみを記載。

## 1. モデル構成一覧

| Profile | 音声認識 (ASR) | 画面記述・シーン生成 (VLM/LLM) | 評価モデル |
|---|---|---|---|
| `gemma4_e4b` | Gemma 4 E4B | Gemma 4 E4B | Gemma 4 12B + SSIM |
| `gemma4_e2b` | Gemma 4 E2B | Gemma 4 E2B | Gemma 4 12B + SSIM |
| `whisper_gemma4` | Whisper turbo | Gemma 4 E4B | Gemma 4 12B + SSIM |
| `whisper_qwen3vl` | Whisper turbo | Qwen3-VL-4B | Gemma 4 12B + SSIM |
| `whisper_internvl3` | Whisper turbo | InternVL3-2B | Gemma 4 12B + SSIM |
| `whisperv3_qwen3vl` | Whisper large-v3 | Qwen3-VL-4B | Gemma 4 12B + SSIM |
| `whisper_minicpmv4` | Whisper turbo | MiniCPM-V-4 | Gemma 4 12B + SSIM |
| `whisper_qwen3vl8b` | Whisper turbo | Qwen3-VL-8B | Gemma 4 12B + SSIM |
| `whisper_glm46v` | Whisper turbo | GLM-4.6V-Flash | Gemma 4 12B + SSIM |

## 2. モデル別 総合比較サマリー（総合スコア降順）

| モデル構成 | 音声ASR | 画面・再現LLM | 視覚 V | 音声 A | SSIM S | 総合スコア | 判定 | layout | text | people | content | coverage | fallback数 | 平均処理秒/本 |
|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `whisper_glm46v` | Whisper turbo | GLM-4.6V-Flash | 36 | 89 | 62.8 | **62.5** | B | 3.3 | 4.1 | 4 | 9 | 8.7 | 0 | 1310.6 |
| `whisper_qwen3vl8b` | Whisper turbo | Qwen3-VL-8B | 35 | 89 | 64 | **62.4** | B | 2.7 | 3.1 | 5.1 | 9 | 8.7 | 0 | 1225.4 |
| `whisper_qwen3vl` | Whisper turbo | Qwen3-VL-4B | 29 | 89 | 64.3 | **60** | B | 2.6 | 3 | 3.8 | 9 | 8.7 | 0 | 822.3 |
| `whisper_gemma4` | Whisper turbo | Gemma 4 E4B | 28 | 89 | 64.5 | **59.7** | C | 2.2 | 2.6 | 3.5 | 9 | 8.7 | 0 | 851.2 |
| `whisperv3_qwen3vl` | Whisper large-v3 | Qwen3-VL-4B | 29 | 88 | 64.3 | **59.6** | C | 2.6 | 3 | 3.8 | 8.8 | 8.8 | 0 | 926.2 |
| `whisper_internvl3` | Whisper turbo | InternVL3-2B | 23 | 89 | 65 | **57.8** | C | 2.3 | 3.1 | 1.6 | 9 | 8.7 | 0 | 659.8 |
| `whisper_minicpmv4` | Whisper turbo | MiniCPM-V-4 | 18 | 89 | 64.9 | **55.8** | C | 2 | 2.5 | 0 | 9 | 8.7 | 0 | 819.8 |
| `gemma4_e4b` | Gemma 4 E4B | Gemma 4 E4B | 28 | 63 | 64.5 | **49.3** | C | 2.2 | 2.6 | 3.5 | 6.3 | 7 | 0 | 917.3 |
| `gemma4_e2b` | Gemma 4 E2B | Gemma 4 E2B | 25 | 61 | 61.5 | **46.7** | C | 2.5 | 3.3 | 1.7 | 6 | 6.6 | 0 | 722.4 |

## 3. ファイル×モデル 総合スコア一覧

| ファイル | `gemma4_e4b` | `gemma4_e2b` | `whisper_gemma4` | `whisper_qwen3vl` | `whisper_internvl3` | `whisperv3_qwen3vl` | `whisper_minicpmv4` | `whisper_qwen3vl8b` | `whisper_glm46v` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| rec_20261218_100141_0004 | 39.6 | 47.3 | 63.6 | 67.7 | 59.7 | 69.7 | 57.3 | 67.7 | 63.5 |
| rec_20261218_101141_1004 | 53.2 | 49.1 | 57.2 | 53.4 | 53.6 | 55.4 | 49.8 | 53.1 | 69.1 |
| rec_20261218_102143_2006 | 64.4 | 43.6 | 64.4 | 59.7 | 56.7 | 59.7 | 56.2 | 68.1 | 59.8 |
| rec_20261218_103220_3043 | 47.5 | 53 | 59.5 | 65.5 | 62.1 | 65.5 | 58.3 | 69.3 | 63.4 |
| rec_20261218_104222_4045 | 41.7 | 40.6 | 53.7 | 53.9 | 56.9 | 47.9 | 57.3 | 53.8 | 56.9 |
| **平均** | **49.3** | **46.7** | **59.7** | **60** | **57.8** | **59.6** | **55.8** | **62.4** | **62.5** |