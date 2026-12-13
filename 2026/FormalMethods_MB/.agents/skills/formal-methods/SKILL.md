---
name: formal-methods
description: FormalMethods ワークスペース（メモリリーク仕様 Spec_MemoryLeak.md と Lean 4 定理証明・Quint/Apalache モデル検査・Alloy/CBMC/Dafny/Astrée 環境定義）の構成・検証手順・性質番号対応。形式検証サンプルの実行・比較・改修時に参照。
generated: AI
update: 2026-12-05
---

<!-- 🤖 AI 生成: 2026-12-05 作成。2026/FormalMethods 配下の実ソース・mise.toml に基づく -->

# formal-methods — 形式検証ワークスペース

共通の仕様題材 [Spec_MemoryLeak.md](file:///C:/Users/kyoya/projs/samples/2026/FormalMethods/Spec_MemoryLeak.md) を各形式検証手法・ツールで検証するための比較・学習用ワークスペース。

## 共通仕様 (`Spec_MemoryLeak.md`)

- 題材: 最大 3 件 (`CACHE_MAX = 3`) の LRU 風キャッシュ `request(req)`
- 規則 C1〜C5: キャッシュ作成時に 16 Bytes のヒープ領域を確保し、新設・参照順に並べる。規則 C5 により 3 件超過時に末尾キャッシュを削除するが、**意図的にヒープポインタの解放（`free`）を忘れているバグ**を含む。
- 不変条件:
  - `M1`: キャッシュテーブル整合（3 件以下・`key` ユニーク・最新順）
  - `M2`: メモリリークなし（確保済み未解放ヒープがすべてテーブルから到達可能）
  - `M3`: 2 重解放禁止
  - `M4z`（`Props.lean` では `M4`）: 解放後参照禁止

## 実装済み検証環境

### 1. `lean4/` (Lean 4 定理証明)
- ツールチェーン (`mise.toml`): `"github:leanprover/lean4" = "4.36.0"`, `coreutils = "latest"`（`elan` / `lake` は不使用）
- ファイル構成:
  - `StdLib.lean`: List・Heap モデル定義（非検証対象）
  - `Model.lean`: `request` ロジック定義
  - `Props.lean`: 検証性質 `M1`〜`M4` 定義
  - `Proof.lean`: `M1` / `M3` / `M4` の成立と `M2`（メモリリークなし）の反例による不成立を証明
- 実行タスク:
  - `mise run check-stdlib`: `lean StdLib.lean`
  - `mise run check-memleak`: `cat StdLib.lean Model.lean Props.lean Proof.lean | lean --stdin`

### 2. `quint/` (Quint + Apalache モデル検査)
- ツールチェーン (`mise.toml`): `node = "lts"`, `java = "temurin-21"`, `"npm:@informalsystems/quint" = "0.35.0"`
- ファイル構成: `memleak.qnt`, `memleak_actions.qnt`, `memleak_props.qnt`
- 実行タスク:
  - `mise run mem-typecheck`: `quint typecheck memleak_props.qnt`
  - `mise run mem-random <inv>`: ランダムシミュレーション（`mem-random-M1`〜`M5`）
  - `mise run mem-verify <inv>`: Apalache モデル検査（`mem-verify-M1`〜`M5`, `mem-verify-all`）

## 環境定義のみのサブディレクトリ (`mise.toml` のみ・検証コード未作成)

- `alloy/`: `java = "temurin-21"`, `"github:AlloyTools/org.alloytools.alloy" = "6.2.0"`
- `cbmc/`: `"github:diffblue/cbmc" = "cbmc-6.11.0"`
- `dafny/`: `"github:dafny-lang/dafny" = "4.11.0"`
- `astree/`: 商用ツールのため PATH 上の `astree --version` 確認タスク `check-astree` のみ定義

## 既知の齟齬・注意点

- **性質番号の対応ズレ**: `Spec_MemoryLeak.md` / `lean4/Props.lean` では `M1` = テーブル整合・`M2` = リークなし・`M3` = 二重解放禁止・`M4`（仕様書表記 `M4z`）= 解放後参照禁止だが、`quint/memleak_props.qnt` では `M1` = リークなし (`heap == reachable`)・`M2` = テーブル整合・`M3` = 二重解放なし・`M4` = 解放後使用なし・`M5` = `heap.size() <= 2 * CACHE_MAX` と `M1`/`M2` が逆転している。
- `quint/_apalache-out/` に Apalache 実行時の出力ログが残存している。
