---
name: formal-methods
description: FormalMethods_MB ワークスペース（Firestore 仕様 Spec_Database.md / IoTDvM v9 仕様 Spec_IoTApp_v9.md と、その Lean 4 モデル Database.lean / IoTApp.lean）の構成・実行手順・性質番号・Lean 記述上の注意。仕様追加・Lean 改修・検証実行時に参照。
generated: AI
update: 2026-12-13
---

<!-- 🤖 AI 生成: 2026-12-13 更新。2026/FormalMethods_MB 配下の実ファイルに基づく (旧版は 2026/FormalMethods の memleak 内容の複製) -->

# formal-methods — FormalMethods_MB

テーマ: 「形式検証言語なにそれ? Vol.2 実用的には何ができる? Firestoreを例に」(Readme.md)。

## 構成

| パス | 内容 |
| :--- | :--- |
| C:\Users\kyoya\projs\samples\2026\FormalMethods_MB\Readme.md | 概要・実行方法 (CRLF 改行。sed の `$` 不可、Edit ツール使用) |
| C:\Users\kyoya\projs\samples\2026\FormalMethods_MB\Spec_Database.md | Firestore のアプリ関連仕様 (前提 P1-4, データモデル D1-8, 制限値, 書込み W1-7, オフライン O1-5, ルール S1-7, 参照 URL)。Web 公式ドキュメント由来 |
| C:\Users\kyoya\projs\samples\2026\FormalMethods_MB\Spec_IoTApp_v9.md | IoTDvM v9 のみの仕様 (コレクション C1-5, DBルール R1-5, 機器監視 E1-4, アクション要求 Q1-7, 性質 V1-8, readme と実装の差異)。各項目に v9 の出典 (ファイル:行) |
| C:\Users\kyoya\projs\samples\2026\FormalMethods_MB\lean4\Database.lean | Firestore モデル (assoc-list ストア, set/delete, バッチ, トランザクション, オフライン, ルール照合) と D/W/O/S 定理 |
| C:\Users\kyoya\projs\samples\2026\FormalMethods_MB\lean4\IoTApp.lean | v9 モデル。§1 ルール, §2 要求実行 (Agent/Frontend インタリーブ), §3 snapshot 処理, §4 heartBeat/bootTime, §5 cleanup |
| C:\Users\kyoya\projs\samples\2026\FormalMethods_MB\lean4\mise.toml | `coreutils`, `"github:leanprover/lean4" = "4.36.0"` のみ (タスクなし) |
| C:\Users\kyoya\projs\samples\2026\FormalMethods_MB\quint\mise.toml | 環境定義のみ (node, java temurin-21, quint 0.35.0)。モデル未作成 |

## 実行

```sh
cd C:/Users/kyoya/projs/samples/2026/FormalMethods_MB/lean4
mise install
mise exec -- lean Database.lean   # 出力なし・rc=0 = 全成功
mise exec -- lean IoTApp.lean
```

- elan / lake 不使用。単一ファイルを `lean` で直接検査。
- `mise exec -C` はカレント変更のため相対パス不可、絶対パス指定。
- エラーを含む状態で全体検査が 600 秒超停止した例あり。正常時は約 2 秒。

## IoTApp.lean 検証結果 (v9)

- 成立: V1 (書込みに upTime 必須), V2 (期限 2026-12-01 以降全拒否), V3 (snapshot 処理の排他・重複なし), V5 (claim 経由で running), V6 (poll 経路の書込み間隔), V7 (bootTime + upTime = now), V8 (24h 超の queries 削除)
- 不成立: V4 — `claimQuery` → `markRunning` → 送信が別 DB 操作のため、claim 後のキャンセル (削除 / state 変更) でも送信。`decide` による反例 2 件。
- 修正版モデル (トランザクション化) は「v9 のみ」指示で破棄済み。
- `sorry` / `native_decide` 不使用。

## v9 で判明した事項 (出典 v9 実ソース)

- firestore.rules の期限 `timestamp.date(2026, 12, 1)` 経過 → 2026-12-13 時点で全アクセス拒否。`request.auth` 検査なし。
- readme の `state=error` に対し実装は `done` + `result=error`。
- polling-interval: readme 3600000 / 実装 60000。
- bootTime は書込み毎に再計算。キャンセルは Frontend では削除のみ。スロットリングは poll 経路のみ。
- applyDeviceClone: readme は未実装、実装は advanced-settings / network 対応。

## v9 参照の制約

- 参照元: C:\Users\kyoya\projs\priv2\2026\IoTDvM\v9 (priv2 リポジトリ)。読み取りのみ。
- v9 の readme.md は AI 編集禁止 (frontmatter 指定)。確認はコピーに対して行う。
- samples は GitHub 公開リポジトリ。v9 固有情報 (フィールド名・関数名・行番号) の push は人間判断。

## Lean 記述上の注意 (Lean 4.36.0)

- `Id` はコアの Id モナドと衝突 → `FsId` に改名。
- `decide` は DecidableEq 必須。`Option Store = none` 不可 → `.isNone`。
- 非推奨名: `if_true`→`ite_true`, `if_false`→`ite_false`, `List.Sublist.cons₂`→`cons_cons`。
- `List.contains_eq_false_iff_not_mem` は存在しない → `simp at h`。
- 補題に `_ _` を渡すとメタ変数エラー → 引数を明示。
- Python 不在。一括置換は sed (`sed -i -E 's/\bId\b/FsId/g'`) か Edit ツール。
