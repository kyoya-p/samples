-- Spec_MemoryLeak.md バグ版モデル (規則C5で値ptrのfreeを忘れている)
import Memleak.Common

namespace Memleak.Buggy

def request (s : State) (req : Nat) : State :=
  match s.table.find? (·.key == req) with
  | some e => -- C2.1: ヒット(先頭へ移動)
    { s with table := e :: s.table.filter (·.key != req), uaf := s.uaf || s.freed.contains e.ptr }
  | none =>   -- C2.2: ミス(値vと構造体cを確保して先頭へ追加)
    let (s, v) := alloc s
    let (s, c) := alloc s
    let t := { key := req, ent := c, ptr := v } :: s.table
    if t.length > CACHE_MAX then -- C5: 超過時は末尾を削除(※last.ptrのfree漏れ)
      let last := t.getLast (by simp)
      free { s with table := t.dropLast } last.ent
    else { s with table := t }

def run (ks : List Nat) : State := ks.foldl request init

end Memleak.Buggy
