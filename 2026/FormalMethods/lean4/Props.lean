-- 検証性質 M1〜M6

def reachable (s : State) : List Nat := s.table.map Entry.ptr

def isDesc : List Entry → Bool
  | [] => true
  | [_] => true
  | a :: b :: rest => decide (a.ts > b.ts) && isDesc (b :: rest)

-- M1 リークなし: heapの全ブロックがテーブルから到達可能(集合として一致)
def M1 (s : State) : Bool :=
  s.heap.blocks.all (fun b => (reachable s).contains b) && (reachable s).all (fun b => s.heap.blocks.contains b)
-- M2 テーブルの整合: 件数が上限以内、keyが重複しない
def M2 (s : State) : Bool :=
  decide (s.table.length ≤ CACHE_MAX) &&
  s.table.all (fun e => (s.table.filter (fun x => x.key == e.key)).length == 1)
-- M3 二重解放なし
def M3 (s : State) : Bool := !s.heap.dfree
-- M4 解放後使用なし
def M4 (s : State) : Bool := !s.heap.uaf
-- M5 上限: heapの大きさが CACHE_MAX 以下
def M5 (s : State) : Bool := decide (s.heap.blocks.length ≤ CACHE_MAX)
-- M6 LRU順序: テーブルが検証用参照時刻 ts の降順に並んでいる
def M6 (s : State) : Bool := isDesc s.table
