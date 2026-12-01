-- Spec_MemoryLeak.md 共通定義 (キャッシュ構造体・状態・H1 alloc・H2 free)
namespace Memleak

def CACHE_MAX := 3

structure Entry where (key ent ptr : Nat)

structure State where
  heap  : List Nat   := []
  table : List Entry := []
  nid   : Nat        := 0
  freed : List Nat   := []    -- 検証用: 解放済みID
  dfree : Bool       := false -- 検証用: 二重解放フラグ
  uaf   : Bool       := false -- 検証用: 解放後使用フラグ

def init : State := {}

-- H1: alloc / H2: free
def alloc (s : State) : State × Nat := ({ s with heap := s.heap ++ [s.nid], nid := s.nid + 1 }, s.nid)
def free (s : State) (p : Nat) : State :=
  { s with heap := s.heap.filter (· != p), freed := p :: s.freed, dfree := s.dfree || !s.heap.contains p }

end Memleak
