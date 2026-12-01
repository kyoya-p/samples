# Lean 4 による形式検証サンプル

共通題材 [../Spec_MemoryLeak.md](../Spec_MemoryLeak.md)（LRUキャッシュのメモリリーク仕様）について、**ミスのあるモデル（バグ版）** と **ミスのないモデル（修正版）** を別ファイルに分け、**Lean 4** で検証・比較するサンプルです。

Lean 4 は「定理証明支援系」であると同時に「純粋関数型プログラミング言語」でもあるため、以下の2軸で検証しています。

1. **定理証明（[Memleak/Proof.lean](Memleak/Proof.lean)）:** バグ版に違反手順が存在することの確認と、修正版では**要求回数やキーの種類に上限なく（無限ステップで）**バグが絶対に起きないことの数学的帰納法による証明
2. **有界網羅実行・反例探索（[Memleak/Runner.lean](Memleak/Runner.lean)）:** 両モデルを総当たり実行し、バグ版の最短違反手順（反例）検出と修正版の通過を確認

---

## 1. 環境構成

[mise.toml](mise.toml) で `"github:leanprover/lean4" = "4.36.0"` を指定し、GitHub Releases から Lean 本体・ビルドツール `lake`・ネイティブコンパイラ一式を直接導入しています。
Lean 専用のバージョン管理ツール `elan` を挟まないことで、`mise` 単独でバージョン固定が完結し二重管理を防いでいます。

```powershell
# lean4/ ディレクトリ内でツール導入
mise install
```

---

## 2. ファイル構成と依存関係

```mermaid
flowchart BT
    Proof["Memleak/Proof.lean : 定理証明 (無限ステップ保証)"] --> ModelB & ModelF & Props
    Runner["Memleak/Runner.lean : 総当たり実行・反例探索 (main)"] --> ModelB & ModelF & Props
    ModelB["Memleak/ModelBuggy.lean : バグ版モデル (値ptr解放漏れ)"] --> Common
    ModelF["Memleak/ModelFixed.lean : 修正版モデル (両方free)"] --> Common
    Props["Memleak/Props.lean : 検証性質 (M1〜M5)"] --> Common["Memleak/Common.lean : 共通状態・alloc/free"]
```

| ファイル | 役割・内容 |
| :--- | :--- |
| [mise.toml](mise.toml) | Lean 4 バージョン固定と検証・実行タスク定義 |
| [lakefile.toml](lakefile.toml) | 公式ビルドツール `lake` のパッケージ設定（モジュール依存解決と実行バイナリ定義） |
| [lake-manifest.json](lake-manifest.json) | `lake` が自動生成する依存ロックファイル |
| [Memleak/Common.lean](Memleak/Common.lean) | **共通定義**。キャッシュ構造体 `Entry`、状態 `State`、初期状態 `init`、H1 `alloc` / H2 `free` |
| [Memleak/ModelBuggy.lean](Memleak/ModelBuggy.lean) | **バグ版モデル**。規則C5で構造体 `last.ent` のみ解放し、値 `last.ptr` の解放を忘れている実装 |
| [Memleak/ModelFixed.lean](Memleak/ModelFixed.lean) | **修正版モデル**。規則C5で `last.ent` と `last.ptr` の両方を解放する実装 |
| [Memleak/Props.lean](Memleak/Props.lean) | **検証性質**。守るべき5つの不変条件 `M1`〜`M5` を `State → Bool` として定義（Quint 版と同一） |
| [Memleak/Proof.lean](Memleak/Proof.lean) | **定理証明**。バグ版の反例存在定理と、帰納的不変条件 `Inv` による修正版の全状態証明（`fixed_M1`〜`fixed_M5`） |
| [Memleak/Runner.lean](Memleak/Runner.lean) | **反例探索・CLI 実行**。全要求列を生成して検査する `holds` / `counterexample` と、モデル別・比較実行の `main` |

### 検証している5つの性質（`Props.lean`）

| 性質 | 内容 | バグ版 (`ModelBuggy`) | 修正版 (`ModelFixed`) |
| :--- | :--- | :---: | :---: |
| **`M1`** | **メモリリークなし**（ヒープ上の全ブロックがキャッシュから到達可能） | 違反（反例確認済） | 成立（全状態証明済） |
| **`M2`** | **テーブル整合性**（キャッシュ件数3件以下・同一キー重複なし） | 成立 | 成立（全状態証明済） |
| **`M3`** | **二重解放（Double Free）なし** | 成立 | 成立（全状態証明済） |
| **`M4`** | **解放後使用（Use-After-Free）なし** | 成立 | 成立（全状態証明済） |
| **`M5`** | **ヒープ上限**（確保中ブロック数が最大 `2 × 3 = 6` 個以下） | 違反（反例確認済） | 成立（全状態証明済） |

---

## 3. タスク一覧と使い分け

`lean4/` ディレクトリ内（親ディレクトリからは `mise -C lean4 run <task>`）で実行します。

| タスク | 実行コマンド | 用途・ユースケース |
| :--- | :--- | :--- |
| **`check-memleak`** | `mise run check-memleak` | `Proof.lean` を含む全モジュールの型検査・定理証明を一括検証 |
| **`run-memleak-buggy`** | `mise run run-memleak-buggy` | バグ版モデルの有界網羅検査を実行し、反例を出力 |
| **`run-memleak-fixed`** | `mise run run-memleak-fixed` | 修正版モデルの有界網羅検査を実行 |
| **`run-memleak`** | `mise run run-memleak` | バグ版・修正版の両方を連続実行して結果を比較 |
| **`lean-check`** | `mise run lean-check [file]` | 任意の `.lean` ファイル（省略時 `Memleak/Proof.lean`）を依存先ごと検証 |
| **`lean-run`** | `mise run lean-run [file]` | 任意の `.lean` ファイル（省略時 `Memleak/Runner.lean`）の `main` 関数を実行 |

---

## 4. 各タスクで「何が保証されるか」と注意点

### ① `check-memleak` / `lean-check` が通ったときに言えること
* **定理（`theorem` / `example`）の数学的な正しさ:** 証明項が Lean の信頼境界（カーネル）で検証され、推論に飛躍や矛盾がないことが保証されます。修正版ではステップ数やキー値に一切上限を設けず、到達可能な全状態で `M1`〜`M5` が常に成り立つことが確定します。
* **型安全性と関数の停止性（全域性）:** すべての型が整合し、再帰関数が無限ループしないことが保証されます。

> **確認上の注意点**
> 1. **`sorry`（未証明の穴埋め）の有無:** 証明中に `sorry` があると終了コードは `0` のまま警告が出ます。末尾に `#print axioms Memleak.Fixed.fixed_M1` 等を書いた際、出力が標準公理 `[propext, Classical.choice, Quot.sound]` のみで **`sorryAx` が含まれないこと** を確認すれば完全な証明と言えます。
> 2. **モデルの妥当性:** Lean が保証するのは「記述したモデルに対して定理が成り立つこと」です。元仕様や実コードとの乖離がないかは人間がレビューします。

### ② `run-*` の実行結果の見方

```text
$ mise run run-memleak
バグ版 M1: false  反例: (some [4, 3, 2, 1])
バグ版 M2: true
バグ版 M3: true
バグ版 M4: true
バグ版 M5: false  反例: (some [4, 3, 2, 1])
修正版 M1: true
...
```

* **`holds`**（成り立つか）: キー `1〜5`・最大7手までの全 97,656 通りの要求列すべてで性質を満たせば `true`、1つでも破綻すれば `false`。
* **`counterexample`**（反例）: 最初に性質を破った要求手順。`some [4, 3, 2, 1]` は「3件（`4, 3, 2`）でキャッシュが満杯になった直後、4種類目のキー `1` を要求して追い出しが発生した瞬間に値ブロックがリークする」ことを示しています。

---

## 5. モデル検査（Quint）との比較

| 観点 | Quint（状態遷移モデル検査） | Lean 4（定理証明 ＋ 関数実行） |
| :--- | :--- | :--- |
| **バグ発見（反例探索）** | 仕様と性質を書くだけで全自動で反例を発見できる | `Runner.lean` のように探索処理を書けば同様に反例を出せる |
| **正しさの保証範囲** | 指定した有限範囲（例: 20ステップ・キー5種）まで | **無限ステップ・任意の自然数キーすべて** に対して完全に保証可能 |
| **記述コスト** | 低い（証明記述が不要） | 高い（不変条件 `Inv` の設計と補題・タクティクによる手動証明が必要） |
