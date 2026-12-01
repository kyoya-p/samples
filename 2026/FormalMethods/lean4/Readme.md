# Lean 4 による形式検証サンプル

共通題材 [../Spec_MemoryLeak.md](../Spec_MemoryLeak.md)（LRUキャッシュのメモリリーク仕様）を **Lean 4** でモデル化・検証するサンプルです。

Lean 4 は「定理証明支援系」であると同時に「純粋関数型プログラミング言語」でもあるため、本サンプルでは以下の2つのアプローチを両方実装しています。

1. **定理証明（[Memleak/Proof.lean](Memleak/Proof.lean)）:** 修正版モデルにおいて、**要求回数やキーの種類に上限なく（無限ステップで）** メモリリーク等のバグが絶対に起きないことを数学的帰納法で証明
2. **有界網羅実行・反例探索（[Memleak/Runner.lean](Memleak/Runner.lean)）:** バグ版モデルを実際に総当たり実行し、メモリリークが発生する最短手順（反例）を自動検出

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
    Proof["Memleak/Proof.lean : 定理証明 (無限ステップ保証)"] --> Props
    Runner["Memleak/Runner.lean : 総当たり実行・反例探索 (main)"] --> Props
    Props["Memleak/Props.lean : 検証性質 (M1〜M5)"] --> Model["Memleak/Model.lean : 仕様モデル (State, request)"]
```

| ファイル | 役割・内容 |
| :--- | :--- |
| [mise.toml](mise.toml) | Lean 4 バージョン固定と検証・実行タスク定義 |
| [lakefile.toml](lakefile.toml) | 公式ビルドツール `lake` のパッケージ設定（`Cargo.toml` / `package.json` 相当。モジュール依存解決と実行バイナリ定義） |
| [lake-manifest.json](lake-manifest.json) | `lake` が自動生成する依存ロックファイル（外部パッケージ未使用のため空定義） |
| [Memleak/Model.lean](Memleak/Model.lean) | **仕様モデル本体**。状態 `State`、初期状態 `init`、要求処理 `request`（`fix=false`: 値ポインタ解放忘れのバグ版 / `fix=true`: 修正版） |
| [Memleak/Props.lean](Memleak/Props.lean) | **検証性質**。守るべき5つの不変条件 `M1`〜`M5` を `State → Bool` として定義（Quint 版 `memleak_props.qnt` と同一） |
| [Memleak/Proof.lean](Memleak/Proof.lean) | **定理証明**。具体例の決定手続き検証（`by decide`）と、帰納的不変条件 `Inv` を用いた修正版の全状態証明（`fixed_M1`〜`fixed_M5`） |
| [Memleak/Runner.lean](Memleak/Runner.lean) | **反例探索・CLI 実行**。全要求列を生成して性質が成り立つか調べる `holds`、違反手順を返す `counterexample`、エントリポイント `main` |

### 検証している5つの性質（`Props.lean`）

| 性質 | 内容 | バグ版 (`fix=false`) | 修正版 (`fix=true`) |
| :--- | :--- | :---: | :---: |
| **`M1`** | **メモリリークなし**（ヒープ上の全ブロックがキャッシュから到達可能） | 違反 | 成立（証明済） |
| **`M2`** | **テーブル整合性**（キャッシュ件数3件以下・同一キー重複なし） | 成立 | 成立（証明済） |
| **`M3`** | **二重解放（Double Free）なし** | 成立 | 成立（証明済） |
| **`M4`** | **解放後使用（Use-After-Free）なし** | 成立 | 成立（証明済） |
| **`M5`** | **ヒープ上限**（確保中ブロック数が最大 `2 × 3 = 6` 個以下） | 違反 | 成立（証明済） |

---

## 3. タスク一覧と使い分け

`lean4/` ディレクトリ内（親ディレクトリからは `mise -C lean4 run <task>`）で実行します。

| タスク | 実行コマンド | 用途・ユースケース |
| :--- | :--- | :--- |
| **`check-memleak`** | `mise run check-memleak` | `Memleak/*` 全モジュールの型検査・定理証明を差分ビルドで一括検証 |
| **`run-memleak`** | `mise run run-memleak` | `Runner.lean` をネイティブバイナリ化して総当たり検査・反例探索を高速実行 |
| **`lean-check`** | `mise run lean-check [file]` | 指定した `.lean` ファイル（省略時 `Memleak/Proof.lean`）を依存先ごと検証 |
| **`lean-run`** | `mise run lean-run [file]` | 指定した `.lean` ファイル（省略時 `Memleak/Runner.lean`）の `main` 関数を実行 |

---

## 4. 各タスクで「何が保証されるか」と注意点

### ① `check-memleak` / `lean-check` が通ったときに言えること
* **定理（`theorem` / `example`）の数学的な正しさ:** 証明項が Lean の信頼境界（カーネル）で検証され、推論に飛躍や矛盾がないことが保証されます。修正版（`fix=true`）ではステップ数やキー値に一切上限を設けず、到達可能な全状態で `M1`〜`M5` が常に成り立つことが確定します。
* **型安全性と関数の停止性（全域性）:** すべての型が整合し、再帰関数が無限ループしないことが保証されます。

> **確認上の注意点**
> 1. **`sorry`（未証明の穴埋め）の有無:** 証明中に `sorry` があると終了コードは `0` のまま警告が出ます。末尾に `#print axioms Memleak.fixed_M1` 等を書いた際、出力が標準公理 `[propext, Classical.choice, Quot.sound]` のみで **`sorryAx` が含まれないこと** を確認すれば完全な証明と言えます。
> 2. **モデルの妥当性:** Lean が保証するのは「記述したモデルに対して定理が成り立つこと」です。元仕様や実コードとの乖離がないかは人間がレビューします。

### ② `run-memleak` / `lean-run` のユースケースと実行結果の見方
定理証明は「バグが無いことの証明」には最強ですが、「バグがあるモデルでどう破綻するか」を観察するには実際にモデルを動かす方が直感的です。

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
