<!-- 🤖 AI生成: eval_jp_quality.ps1 による自動生成 -->

# Gemma 4 E4B モデルオプション総合評価

## 1. 検証条件・再現コマンド

- 検証動画: Internet Archive `20100312-final-lecture-prof-ichikawa`（京都大学・市川光雄教授 最終講義「人類進化研究から地域環境問題へ」、CC BY-NC-SA 4.0）
- URL: <https://archive.org/download/20100312-final-lecture-prof-ichikawa/20100312_final_lecture_prof_ichikawa.mp4>
- 切り出し: `300s`〜`3300s` を 5 分刻み × 10 本（計 50 分）
- モデル: `gemma-4-E4B-it-Q4_0.gguf` + `mmproj-gemma-4-E4B-it-Q8_0.gguf`（`llama-cli` b13171、参照: `whisper-cli` `ggml-large-v3-turbo.bin`）
- 対策前 (`before`): 28s 固定分割 + 日本語プロンプト + `--temp 0 -n 300`（DRY/RP なし）
- 対策後 (`after`): 無音分割 `-35dB`/`0.6s` 上限 `18s` + 動的 `-n`（12 tok/s, 64–300） + 公式英語プロンプト + `--temp 0 --dry-multiplier 0.8 --dry-base 1.75 --dry-allowed-length 2 --dry-penalty-last-n 512 --repeat-penalty 1.08 --repeat-last-n 64`
- 再現コマンド: `mise run bench-all`（評価再生成: `mise run bench-eval`）

## 2. 全体サマリー

| 指標 |  | 対策前 (before) | 対策後 (after) | 参照 (whisper) |
| --- | --- | --: | --: | --: |
| 平均 日本語文法スコア (0-100) |  | 62.2 | 69.2 | 67.3 |
| 平均 内容スコア (0-100) |  | 75.8 | 71.7 | 67.4 |
| 平均 総合スコア (0-100) |  | 69.0 | 70.4 | 67.4 |
| 無関係ハルシネーション合計件数 |  | 0 | 3 | 0 |
| プロンプト混入合計件数 |  | 29 | 3 | 0 |
| 反復検出合計件数 |  | 2 | 2 | 8 |
| 平均 不要スペース率 (%) |  | 44.2 | 31.6 | 0.0 |
| 平均 正味文字数 |  | 1922 | 1853 | 1029 |
| 平均 3系統語彙カバー率 (%) |  | 66.0 | 67.0 | 37.3 |
| 平均 Bigram F1 vs Whisper |  | 0.560 | 0.549 | 1.000 |
| 合計処理時間 (s) |  | 4760.3 | 5164.4 | 2133.9 |
