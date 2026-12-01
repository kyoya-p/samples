-- 🤖 AI生成: ../Spec_MemoryLeak.md の仕様モデル本体(状態・初期状態・request遷移)
-- fix=false がバグ版(規則C5で値ptrをfreeし忘れ)、fix=true が修正版
namespace Memleak

def CACHE_MAX : Nat := 3

-- C1: キャッシュ = keyとvalueへのポインタからなる構造体。ent: 構造体のブロックID、ptr: 値のブロックID
structure Entry where
  key : Nat
  ent : Nat
  ptr : Nat
  deriving Repr

structure State where
  heap  : List Nat   -- 確保済み・未解放のブロック
  table : List Entry -- キャッシュテーブル。先頭が最新(C3)
  nid   : Nat        -- 次に確保するブロックID
  -- 検証用の履歴変数(仕様外)
  freed : List Nat   -- 解放済みのブロック
  dfree : Bool       -- 二重解放が起きたか
  uaf   : Bool       -- 解放後使用が起きたか
  deriving Repr

def init : State := { heap := [], table := [], nid := 0, freed := [], dfree := false, uaf := false }

def removeAll (xs ys : List Nat) : List Nat := xs.filter (fun x => !ys.contains x)

-- request(req): C2で検索し、ヒットなら先頭へ移動、ミスなら確保して先頭に追加(C4)
-- fix=false: バグ版(C5で構造体だけfree)。fix=true: 修正版(値もfree)
def request (fix : Bool) (s : State) (req : Nat) : State :=
  match s.table.find? (fun e => e.key == req) with
  | some e =>
    -- C2.1: ヒット。削除して先頭へ追加し直す(確保・解放なし)
    { s with table := e :: s.table.filter (fun x => x.key != req),
             uaf := s.uaf || s.freed.contains e.ptr }
  | none =>
    -- C2.2: ミス。H1で値、C1.1で構造体を確保
    let v := s.nid
    let c := s.nid + 1
    let h1 := s.heap ++ [v, c]
    let t1 : List Entry := { key := req, ent := c, ptr := v } :: s.table
    if t1.length > CACHE_MAX then
      match t1.getLast? with
      | some last =>
        -- C5: 末尾のキャッシュを削除する
        let fr := if fix then [last.ent, last.ptr] else [last.ent]
        { heap := removeAll h1 fr, table := t1.dropLast, nid := s.nid + 2,
          freed := s.freed ++ fr,
          dfree := s.dfree || !(fr.all (fun b => s.heap.contains b)),
          uaf := s.uaf }
      | none => s
    else
      { s with heap := h1, table := t1, nid := s.nid + 2 }

def run (fix : Bool) (ks : List Nat) : State := ks.foldl (request fix) init

end Memleak
