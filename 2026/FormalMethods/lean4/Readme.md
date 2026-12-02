# Lean 4 による形式検証サンプル

Lean 4 は「定理証明支援系」かつ「純粋関数型プログラミング言語」であるため、以下の2軸で検証。

1. **定理証明:** 数学的帰納法で証明
2. **有界網羅実行・反例探索:** 総当たり実行し、最短違反手順（反例）検出

```mise.toml
[tools]
coreutils = "latest"
"github:leanprover/lean4" = "4.36.0"# lean4/ ディレクトリ内でツール導入
```

## 2. ファイル構成

本実習のファイル構成。のようにモデル定義を分割し結合した。※本来.leanファイル一個で足りる。

```mermaid
flowchart
    Common["Common.lean : 共通部品定義"] --> ModelFixed["ModelFixed.lean : モデル定義"]
    Common --> ModelBuggy["ModelBuggy.lean : バグありモデル"]
    ModelFixed --> Props["Props.lean : 検証性質定義"]
    ModelBuggy --> Props
    Props --> Proof["Proof.lean : 定理証明実行コード"]
    Props --> Runner["Runner.lean 総当たり反例探索実行コード"]
```


| ファイル                           | 役割・内容                                                                                                                                      |
| :--------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------- |
| [mise.toml](mise.toml)             | Lean 4 バージョン固定と`cat                                                                                                                     |
| [Common.lean](Common.lean)         | **共通定義**。キャッシュ構造体 `Entry`（`key`, `ptr`, 検証用 `ts`）、状態 `State`（`Heap` + `table` + 検証用 `tick`）、初期状態 `init`          |
| [StdLib.lean](StdLib.lean)         | **汎用ライブラリ**。リスト補題（`move_front`, `filter_ne_perm`, `count_key`）、OSヒープ機構（`Heap.alloc`/`free`/`use`）と単体検証コード |
| [ModelBuggy.lean](ModelBuggy.lean) | **バグ版モデル**。規則C5で末尾をテーブルから削除するだけで値 `last.ptr` の `free` 漏れ                                                          |
| [ModelFixed.lean](ModelFixed.lean) | **修正版モデル**。規則C5で末尾をテーブルから削除し、値 `last.ptr` を `free`                                                                     |
| [Props.lean](Props.lean)           | **検証性質**。守るべき6つの不変条件 `M1`〜`M6` を `State → Bool` として定義                                                                     |
| [Proof.lean](Proof.lean)           | **定理証明**。具体例検証（`by decide`）、帰納的不変条件 `StateInv` による全要求列での証明（`run_M1`〜`run_M6`）、`#print axioms` による公理監査 |
| [Runner.lean](Runner.lean)         | **反例探索**。全要求列を生成して検査する `holds` / `counterexample` と網羅結果出力（`#eval report`）                                            |

### 検証性質（`Props.lean`）


| 性質     | 内容                                                            | バグ版 (`ModelBuggy`) | 修正版 (`ModelFixed`) |
| :------- | :-------------------------------------------------------------- | :-------------------: | :-------------------: |
| **`M1`** | **メモリリークなし**（heap の全ブロックがテーブルから到達可能） |  違反（反例確認済）  | 成立（全状態証明済） |
| **`M2`** | **テーブル整合性**（キャッシュ件数3件以下・同一キー重複なし）   |   成立（網羅実行）   | 成立（全状態証明済） |
| **`M3`** | **二重解放（Double Free）なし**                                 |   成立（網羅実行）   | 成立（全状態証明済） |
| **`M4`** | **解放後使用（Use-After-Free）なし**                            |   成立（網羅実行）   | 成立（全状態証明済） |
| **`M5`** | **ヒープ上限**（確保中ブロック数が最大 `3` 個以下）             |  違反（反例確認済）  | 成立（全状態証明済） |
| **`M6`** | **LRU順序**（検証用参照時刻 `ts` の降順ソート維持）             |   成立（網羅実行）   | 成立（全状態証明済） |

---

## 3. タスク一覧

`lean4/` ディレクトリ内（親ディレクトリからは `mise -C lean4 run <task>`）で実行。


| タスク                    | 実行コマンド                   | 用途                                                                |
| :------------------------ | :----------------------------- | :------------------------------------------------------------------ |
| **`check-stdlib`**        | `mise run check-stdlib`        | `StdLib.lean` 単体の補題・検証コードを実行                          |
| **`check-memleak-fixed`** | `mise run check-memleak-fixed` | 修正版モデルを連結して定理証明を実行（**合格 / exit 0**）           |
| **`check-memleak-buggy`** | `mise run check-memleak-buggy` | バグ版モデルを連結して定理証明を実行（**バグ検出エラー / exit 1**） |
| **`run-memleak-fixed`**   | `mise run run-memleak-fixed`   | 修正版モデルの有界網羅検査を実行                                    |
| **`run-memleak-buggy`**   | `mise run run-memleak-buggy`   | バグ版モデルの有界網羅検査を実行し反例を出力                        |

---

## 4. 実行結果の見方

### ① 定理証明（`check-memleak-fixed` / `check-memleak-buggy`）

* **`check-memleak-fixed`:** 終了コード `0` で完了。`ModelFixed` においてステップ数・キー値に上限なく全状態で `M1`〜`M5` が成立すること、`#print axioms` 出力が標準公理 `[propext, Classical.choice, Quot.sound]` のみ（`sorryAx` なし）であることを確認。
* **`check-memleak-buggy`:** 同じ `Proof.lean` に `ModelBuggy` を連結して評価するため、具体例 `[1, 2, 3, 4]` の `M1`/`M5` 破綻（`decide` 失敗）および `inv_evict` での解放不足（型不一致エラー）を検出し、終了コード `1` で停止。

### ② 有界網羅検査（`run-memleak-buggy` / `run-memleak-fixed`）

```text
$ mise run run-memleak-buggy
M1: false  反例: (some [4, 3, 2, 1])
M2: true
M3: true
M4: true
M5: false  反例: (some [4, 3, 2, 1])
```

* **`holds`**（性質成立判定）: キー `1〜5`・最大7手までの全 97,656 通りの要求列すべてで性質を満たせば `true`、1つでも破綻すれば `false`。
* **`counterexample`**（反例）: 最初に性質を破った要求手順。`some [4, 3, 2, 1]` は「3件（`4, 3, 2`）でキャッシュ満杯の直後、4種類目のキー `1` を要求して追い出しが発生した瞬間に値ブロックがリークする」ことを示す反例。
