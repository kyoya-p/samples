# 概要

(日記)形式検証言語なにそれ?
Lean 4 は「定理証明支援系」かつ「純粋関数型プログラミング言語」であり、1.数学的帰納法(定理証明)、2.有界網羅実行(総当たり)で検証できる。ここではよりLeanらしい 1.を。

[コード](https://github.com/kyoya-p/samples/tree/365c298ebd72801e4188df58b92694585bc94ed2/2026/FormalMethods/lean4)

# 環境
- OS: Windows 11
- mise 2026.11.14
  - lean 4.36.0

```mise.toml
[tools]
coreutils = "latest"
"github:leanprover/lean4" = "4.36.0"# lean4/ ディレクトリ内でツール導入
```

# ファイル構成

本実習のファイル構成。下記のようにモデル定義を分割し結合した。※本来.leanファイル一個で足りる。

```mermaid
flowchart
    Common["Common.lean : 共通部品定義"] --> Model
    Model["Model.lean : モデル定義"] --> Props
    Props["Props.lean : 検証性質定義"] --> Proof["Proof.lean : 定理証明実行コード"]
```

# モデル定義

```lean: Common.lean - モデル定義(要素定義)
def CACHE_MAX := 3

structure Entry where
  key : Nat
  ptr : Nat
  ts  : Nat := 0 -- 検証用: 最終参照時刻

structure State where
  heap  : Heap       := {}
  table : List Entry := []
  tick  : Nat        := 0 -- 検証用: 論理参照時刻

def init : State := {}
```

```lean: Model.lean - モデル定義(動作定義)
def request (s : State) (req : Nat) : State :=
  let nextTick := s.tick + 1
  match s.table.find? (fun e => e.key == req) with
  | some e => -- C2.1: ヒット(先頭へ移動し、参照を記録)
    { heap  := s.heap.use e.ptr,
      table := { e with ts := nextTick } :: s.table.filter (fun x => x.key != req),
      tick  := nextTick }
  | none =>   -- C2.2: ミス(値vを確保して先頭へ追加)
    let (h, v) := s.heap.alloc
    let t := { key := req, ptr := v, ts := nextTick } :: s.table
    if t.length > CACHE_MAX then -- C5: 超過時は末尾を削除し、値ptrをfree
      let last := t.getLast (by simp)
      { heap := h.free last.ptr, table := t.dropLast, tick := nextTick }
    else { heap := h, table := t, tick := nextTick }

def run (ks : List Nat) : State := ks.foldl request init
```

```lean: Props.lean - 検証性質
def reachable (s : State) : List Nat := s.table.map Entry.ptr

def isDesc : List Entry -> Bool
  | [] => true
  | [_] => true
  | a :: b :: rest => decide (a.ts > b.ts) && isDesc (b :: rest)

-- M1 キャッシュテーブル: 件数3以下、keyユニーク、参照時刻 ts の降順ソート
def M1 (s : State) : Bool :=
  decide (s.table.length <= CACHE_MAX) &&
  s.table.all (fun e => (s.table.filter (fun x => x.key == e.key)).length == 1) &&
  isDesc s.table

-- M2 メモリリークなし: 未解放ヒープ領域がすべてテーブルから到達可能かつ上限以下
def M2 (s : State) : Bool :=
  s.heap.blocks.all (fun b => (reachable s).contains b) &&
  (reachable s).all (fun b => s.heap.blocks.contains b) &&
  decide (s.heap.blocks.length <= CACHE_MAX)

-- M3 2重解放禁止 / M4 解放後参照禁止
def M3 (s : State) : Bool := !s.heap.dfree
def M4 (s : State) : Bool := !s.heap.uaf
```

```lean: Proof.lean - 定理証明(抜粋)
-- 帰納的不変条件
def StateInv (s : State) : Prop :=
  s.table.length <= CACHE_MAX /\
  (s.table.map Entry.key).Nodup /\
  s.heap.blocks.Perm (reach s.table) /\
  (reach s.table).Nodup /\
  (forall b, Membership.mem (reach s.table) b -> b < s.heap.nid) /\
  (forall b, Membership.mem s.heap.freed b -> b < s.heap.nid /\ Not (Membership.mem (reach s.table) b)) /\
  s.heap.dfree = false /\ s.heap.uaf = false /\
  (forall e, Membership.mem s.table e -> e.ts <= s.tick) /\
  List.Pairwise (fun a b => a.ts > b.ts) s.table

-- 到達可能状態の帰納的定義と不変条件保存
inductive Reach : State -> Prop
  | init : Reach init
  | step (s : State) (k : Nat) : Reach s -> Reach (request s k)

theorem reach_inv {s : State} (h : Reach s) : StateInv s := by
  induction h with
  | init => exact inv_init
  | step s k _ ih => exact inv_step s ih k

-- 任意の要求列 ks で M1〜M4 が成立することを証明
theorem run_M1 (ks : List Nat) : M1 (run ks) = true := holds_M1 (reach_run ks)
theorem run_M2 (ks : List Nat) : M2 (run ks) = true := holds_M2 (reach_run ks)
theorem run_M3 (ks : List Nat) : M3 (run ks) = true := holds_M3 (reach_run ks)
theorem run_M4 (ks : List Nat) : M4 (run ks) = true := holds_M4 (reach_run ks)
```

| 性質     | 内容                                                                          | バグ版 (`ModelBuggy`) | 修正版 (`Model`)     |
| :------- | :---------------------------------------------------------------------------- | :-------------------: | :-------------------: |
| **`M1`** | **キャッシュテーブル整合性**（件数3以下・`key` ユニーク・参照時刻 `ts` 降順） |   成立（網羅実行）   | 成立（全状態証明済） |
| **`M2`** | **メモリリークなし**（`heap` の全ブロックが到達可能かつ上限3個以下）           |  違反（反例確認済）  | 成立（全状態証明済） |
| **`M3`** | **2重解放禁止**                                                               |   成立（網羅実行）   | 成立（全状態証明済） |
| **`M4`** | **解放後参照禁止**                                                            |   成立（網羅実行）   | 成立（全状態証明済） |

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

* **`check-memleak-fixed`:** 終了コード `0` で完了。`Model` においてステップ数・キー値に上限なく全状態で `M1`〜`M4` が成立すること、`#print axioms` 出力が標準公理 `[propext, Classical.choice, Quot.sound]` のみ（`sorryAx` なし）であることを確認。
* **`check-memleak-buggy`:** 同じ `Proof.lean` に `ModelBuggy` を連結して評価するため、具体例 `[1, 2, 3, 4]` の `M2` 破綻（`decide` 失敗）および `inv_evict` での解放不足（型不一致エラー）を検出し、終了コード `1` で停止。

### ② 有界網羅検査（`run-memleak-buggy` / `run-memleak-fixed`）

```text
$ mise run run-memleak-buggy
M1: true
M2: false  反例: (some [4, 3, 2, 1])
M3: true
M4: true
```
