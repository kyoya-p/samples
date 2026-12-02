-- Spec_MemoryLeak.md バグ版モデル (規則C5で値ptrのfreeを忘れている)

def request (s : State) (req : Nat) : State :=
  let nextTick := s.tick + 1 -- 検証用: 参照時刻を進める
  match s.table.find? (fun e => e.key == req) with
  | some e => -- C2.1: ヒット(先頭へ移動し、参照を記録)
    { heap  := s.heap.use e.ptr,
      table := { e with ts := nextTick } :: s.table.filter (fun x => x.key != req),
      tick  := nextTick }
  | none =>   -- C2.2: ミス(値vを確保して先頭へ追加)
    let (h, v) := s.heap.alloc
    let t := { key := req, ptr := v, ts := nextTick } :: s.table
    if t.length > CACHE_MAX then -- C5: 超過時は末尾をテーブルから削除(※値ptrのfree忘れ)
      { heap := h, table := t.dropLast, tick := nextTick }
    else { heap := h, table := t, tick := nextTick }

def run (ks : List Nat) : State := ks.foldl request init
