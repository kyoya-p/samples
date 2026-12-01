-- 🤖 AI生成: 検証性質 M1〜M5 (quint/memleak_props.qnt と同じ定義)
import Memleak.Model

namespace Memleak

def reachable (s : State) : List Nat := s.table.flatMap (fun e => [e.ent, e.ptr])

-- M1 リークなし: heapの全ブロックがテーブルから到達可能(集合として一致)
def M1 (s : State) : Bool :=
  s.heap.all (fun b => (reachable s).contains b) && (reachable s).all (fun b => s.heap.contains b)
-- M2 テーブルの整合: 件数が上限以内、keyが重複しない
def M2 (s : State) : Bool :=
  decide (s.table.length ≤ CACHE_MAX) &&
  s.table.all (fun e => (s.table.filter (fun x => x.key == e.key)).length == 1)
-- M3 二重解放なし
def M3 (s : State) : Bool := !s.dfree
-- M4 解放後使用なし
def M4 (s : State) : Bool := !s.uaf
-- M5 上限: heapの大きさが 2*CACHE_MAX 以下
def M5 (s : State) : Bool := decide (s.heap.length ≤ 2 * CACHE_MAX)

end Memleak
