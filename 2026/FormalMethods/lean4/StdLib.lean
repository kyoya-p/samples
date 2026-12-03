-- 汎用ライブラリ (リスト補題 + OSヒープ機構モデル + 単体検証コード)

-- ===== 1. 汎用リスト補題 =====

-- キーが一意なリストで要素 e を先頭へ移動した結果は、元のリストの並べ替え(Perm)になる
theorem move_front {A B : Type} [BEq B] [LawfulBEq B]
    (key : A -> B) (t : List A) (e : A) (req : B)
    (hnd : (t.map key).Nodup) (he : Membership.mem t e) (hk : key e = req) :
    t.Perm (e :: t.filter (fun x => key x != req)) := by
  induction t with
  | nil => simp at he
  | cons a t ih =>
    simp only [List.map_cons, List.nodup_cons, List.mem_map] at hnd
    have ha := hnd.1
    have hnd' := hnd.2
    rcases List.mem_cons.mp he with rfl | het
    { have : t.filter (fun x => key x != req) = t := by
        apply List.filter_eq_self.mpr
        intro x hx
        have hne : Ne (key x) (key e) := fun h => ha (Exists.intro x (And.intro hx h))
        simpa [hk] using hne
      simp [hk, this] }
    { have hne : Ne (key a) req := fun h => ha (Exists.intro e (And.intro het (h.trans hk.symm).symm))
      have hf : (a :: t).filter (fun x => key x != req) = a :: t.filter (fun x => key x != req) := by
        simp [hne]
      rw [hf]
      exact (List.Perm.cons a (ih hnd' het)).trans (List.Perm.swap e a _) }

-- H が p :: rest の並べ替えで p ∉ rest なら、p を除いた結果は rest の並べ替えになる
theorem filter_ne_perm {A : Type} [BEq A] [LawfulBEq A]
    (H rest : List A) (p : A)
    (hH : H.Perm (p :: rest)) (hp : Not (Membership.mem rest p)) :
    (H.filter (fun x => x != p)).Perm rest := by
  have h1 := hH.filter (fun x => x != p)
  have h2 : (p :: rest).filter (fun x => x != p) = rest := by
    rw [List.filter_cons_of_neg (by simp)]
    apply List.filter_eq_self.mpr
    intro x hx
    have hne : Ne x p := fun h => hp (Eq.subst h hx)
    simp [hne]
  rwa [h2] at h1

-- キーが一意なリストで、ある要素のキーに一致する要素数はちょうど 1 になる
theorem count_key {A B : Type} [BEq B] [LawfulBEq B]
    (key : A -> B) (t : List A) (hnd : (t.map key).Nodup) (e : A) (he : Membership.mem t e) :
    (t.filter (fun x => key x == key e)).length = 1 := by
  induction t with
  | nil => simp at he
  | cons a t ih =>
    simp only [List.map_cons, List.nodup_cons, List.mem_map] at hnd
    have ha := hnd.1
    have hnd' := hnd.2
    rcases List.mem_cons.mp he with rfl | het
    { have : t.filter (fun x => key x == key e) = [] := by
        apply List.filter_eq_nil_iff.mpr
        intro x hx
        have hne : Ne (key x) (key e) := fun h => ha (Exists.intro x (And.intro hx h))
        simp [hne]
      simp [this] }
    { have hne : Ne (key a) (key e) := fun h => ha (Exists.intro e (And.intro het h.symm))
      simp [hne, ih hnd' het] }

-- ===== 2. OSヒープ機構 (H1: alloc / H2: free / 参照時UAF記録) =====

structure Heap where
  blocks : List Nat   := []    -- 確保済み・未解放のブロックID
  nid    : Nat        := 0     -- 次に確保するブロックID
  freed  : List Nat   := []    -- 解放済みID (検証用)
  dfree  : Bool       := false -- 二重解放フラグ (検証用)
  uaf    : Bool       := false -- 解放後使用(Use After Free)フラグ (検証用)

-- H1: 新規ブロックを確保し、更新後のヒープとブロックIDを返す
def Heap.alloc (h : Heap) : Prod Heap Nat :=
  ({ h with blocks := h.blocks ++ [h.nid], nid := h.nid + 1 }, h.nid)

-- H2: 指定ブロック p を解放し、二重解放があれば記録する
def Heap.free (h : Heap) (p : Nat) : Heap :=
  { h with blocks := h.blocks.filter (fun x => x != p),
           freed  := p :: h.freed,
           dfree  := h.dfree || !h.blocks.contains p }

-- ブロック p の参照を記録し、解放後使用(UAF)があれば記録する
def Heap.use (h : Heap) (p : Nat) : Heap :=
  { h with uaf := h.uaf || h.freed.contains p }

-- ===== 3. StdLib 単体検証コード =====

-- リスト補題の検証
example : ([10, 20, 30] : List Nat).Perm (20 :: [10, 20, 30].filter (fun x => x != 20)) :=
  move_front id [10, 20, 30] 20 20 (by decide) (by decide) rfl

example : (([3, 1, 2] : List Nat).filter (fun x => x != 2)).Perm [3, 1] :=
  filter_ne_perm [3, 1, 2] [3, 1] 2 (by decide) (by decide)

example : ([("a", 1), ("b", 2), ("c", 3)].filter (fun x => x.1 == "b")).length = 1 :=
  count_key Prod.fst [("a", 1), ("b", 2), ("c", 3)] (by decide) ("b", 2) (by decide)

-- OSヒープ機構の検証 (正常確保・解放 / 二重解放 / 解放後使用)
example :
  let (h, p) := ({} : Heap).alloc
  let h := h.use p
  let h := h.free p
  h.blocks = [] /\ h.dfree = false /\ h.uaf = false := by decide

example :
  let (h, p) := ({} : Heap).alloc
  let h := (h.free p).free p
  h.dfree = true := by decide

example :
  let (h, p) := ({} : Heap).alloc
  let h := (h.free p).use p
  h.uaf = true := by decide
