-- 検証性質 M1〜M4 (Spec_MemoryLeak.md の不変条件に対応)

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

-- M3 2重解放禁止
def M3 (s : State) : Bool := !s.heap.dfree

-- M4 解放後参照禁止
def M4 (s : State) : Bool := !s.heap.uaf
