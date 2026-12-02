-- 定理証明 (StdLib.lean + Common.lean + Model*.lean + Props.lean と連結して lean --stdin で評価)

-- ===== 1. 具体例による検証 (decide: M1〜M6 すべてを確認) =====

example : M1 (run [1, 2, 3, 4]) = true := by decide
example : M2 (run [1, 2, 3, 4]) = true := by decide
example : M3 (run [1, 2, 3, 4]) = true := by decide
example : M4 (run [1, 2, 3, 4]) = true := by decide
example : M5 (run [1, 2, 3, 4]) = true := by decide
example : M6 (run [1, 2, 3, 4]) = true := by decide

-- ===== 2. 帰納法による全到達状態(無限ステップ)での証明 =====
def reach (t : List Entry) : List Nat := t.map Entry.ptr

theorem reachable_eq (s : State) : reachable s = reach s.table := rfl

-- 帰納的不変条件
def StateInv (s : State) : Prop :=
  s.table.length ≤ CACHE_MAX ∧
  (s.table.map Entry.key).Nodup ∧
  s.heap.blocks.Perm (reach s.table) ∧
  (reach s.table).Nodup ∧
  (∀ b ∈ reach s.table, b < s.heap.nid) ∧
  (∀ b ∈ s.heap.freed, b < s.heap.nid ∧ b ∉ reach s.table) ∧
  s.heap.dfree = false ∧ s.heap.uaf = false ∧
  (∀ e ∈ s.table, e.ts ≤ s.tick) ∧
  List.Pairwise (fun a b => a.ts > b.ts) s.table

theorem inv_init : StateInv init := by
  simp [StateInv, init, reach, CACHE_MAX]

theorem mem_reach_ptr {t : List Entry} {e : Entry} (he : e ∈ t) : e.ptr ∈ reach t :=
  List.mem_map.mpr ⟨e, he, rfl⟩

theorem inv_hit (s : State) (h : StateInv s) (e : Entry) (req : Nat)
    (hfind : s.table.find? (fun x => x.key == req) = some e) :
    StateInv { heap  := s.heap.use e.ptr,
               table := { e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req),
               tick  := s.tick + 1 } := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu, hts, hpair⟩ := h
  have he : e ∈ s.table := List.mem_of_find?_eq_some hfind
  have hk : e.key = req := by
    have := List.find?_some hfind
    simpa using this
  have P := move_front Entry.key s.table e req hkeys he hk
  have R : (reach s.table).Perm (reach ({ e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req))) := by
    simpa [reach] using P.map Entry.ptr
  have K : (s.table.map Entry.key).Perm (({ e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req)).map Entry.key) := by
    simpa using P.map Entry.key
  dsimp only [Heap.use]
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · have := P.length_eq
    simp only [List.length_cons] at this ⊢
    omega
  · exact K.nodup_iff.mp hkeys
  · exact hheap.trans R
  · exact R.nodup_iff.mp hnd
  · intro b hb; exact hlt b (R.mem_iff.mpr hb)
  · intro b hb
    obtain ⟨h1, h2⟩ := hfr b hb
    exact ⟨h1, fun hm => h2 (R.mem_iff.mpr hm)⟩
  · exact hd
  · have hc2 : e.ptr ∉ s.heap.freed := fun hm => (hfr _ hm).2 (mem_reach_ptr he)
    simp [hu, hc2]
  · intro x hx
    simp only [List.mem_cons, List.mem_filter] at hx
    rcases hx with rfl | ⟨hx, _⟩
    · simp
    · have := hts x hx; simp; omega
  · simp only [List.pairwise_cons, List.mem_filter]
    refine ⟨?_, hpair.filter _⟩
    intro x ⟨hx, _⟩
    have := hts x hx
    omega

-- ミス(件数が上限未満): 新しいエントリを先頭に追加するだけ
theorem inv_miss_small (s : State) (h : StateInv s) (req : Nat)
    (hnone : ∀ x ∈ s.table, x.key ≠ req) (hl : s.table.length + 1 ≤ CACHE_MAX) :
    StateInv { heap  := { s.heap with blocks := s.heap.blocks ++ [s.heap.nid], nid := s.heap.nid + 1 },
               table := { key := req, ptr := s.heap.nid, ts := s.tick + 1 } :: s.table,
               tick  := s.tick + 1 } := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu, hts, hpair⟩ := h
  have hR : reach ({ key := req, ptr := s.heap.nid, ts := s.tick + 1 } :: s.table) = s.heap.nid :: reach s.table := rfl
  have hv : s.heap.nid ∉ reach s.table := fun hm => by have := hlt _ hm; omega
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, hd, hu, ?_, ?_⟩
  · simp; omega
  · simp only [List.map_cons, List.nodup_cons, List.mem_map]
    refine ⟨?_, hkeys⟩
    rintro ⟨x, hx, hxk⟩
    exact hnone x hx hxk
  · rw [hR]
    exact (hheap.append_right [s.heap.nid]).trans (List.perm_append_comm)
  · rw [hR]
    simp [hnd, hv]
  · intro b hb
    dsimp
    rw [hR] at hb
    simp at hb
    rcases hb with rfl | hb
    · omega
    · have := hlt b hb; omega
  · intro b hb
    obtain ⟨h1, h2⟩ := hfr b hb
    dsimp
    rw [hR]
    refine ⟨by omega, ?_⟩
    simp [List.mem_cons]
    exact ⟨by omega, h2⟩
  · intro x hx
    simp only [List.mem_cons] at hx
    rcases hx with rfl | hx
    · simp
    · have := hts x hx; simp; omega
  · simp only [List.pairwise_cons]
    refine ⟨?_, hpair⟩
    intro x hx
    have := hts x hx
    omega

-- ミス(満杯=3件): 先頭に追加し、末尾 c の値 ptr を free する
theorem inv_evict (s : State) (h : StateInv s) (a b c : Entry) (req : Nat)
    (htab : s.table = [a, b, c]) (hnone : ∀ x ∈ s.table, x.key ≠ req) :
    let h1 : Heap := { s.heap with blocks := s.heap.blocks ++ [s.heap.nid], nid := s.heap.nid + 1 }
    StateInv { heap  := h1.free c.ptr,
               table := [{ key := req, ptr := s.heap.nid, ts := s.tick + 1 }, a, b],
               tick  := s.tick + 1 } := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu, hts, hpair⟩ := h
  have hna := hnone a (by simp [htab])
  have hnb := hnone b (by simp [htab])
  have ha_ts : a.ts ≤ s.tick := hts a (by simp [htab])
  have hb_ts : b.ts ≤ s.tick := hts b (by simp [htab])
  rw [htab] at hkeys hheap hnd hlt hfr hpair
  simp only [List.pairwise_cons, List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp] at hpair
  obtain ⟨⟨hab_ts, _⟩, _, _⟩ := hpair
  have hr : reach [a, b, c] = [a.ptr, b.ptr, c.ptr] := rfl
  rw [hr] at hheap hnd hlt hfr
  have hR : reach [{ key := req, ptr := s.heap.nid, ts := s.tick + 1 }, a, b] = [s.heap.nid, a.ptr, b.ptr] := rfl
  have ha_lt : a.ptr < s.heap.nid := hlt _ (by simp)
  have hb_lt : b.ptr < s.heap.nid := hlt _ (by simp)
  have hc_lt : c.ptr < s.heap.nid := hlt _ (by simp)
  simp only [List.nodup_cons, List.mem_cons, List.not_mem_nil, or_false, not_or] at hnd
  obtain ⟨⟨hab, hac⟩, hbc, _⟩ := hnd
  have hP0 : (s.heap.blocks ++ [s.heap.nid]).Perm (c.ptr :: [s.heap.nid, a.ptr, b.ptr]) := by
    have hp1 := (hheap.append_right [s.heap.nid]).trans List.perm_append_comm
    have hp2 : ([s.heap.nid, a.ptr, b.ptr, c.ptr]).Perm [c.ptr, s.heap.nid, a.ptr, b.ptr] := by
      have : [s.heap.nid, a.ptr, b.ptr, c.ptr] = [s.heap.nid, a.ptr, b.ptr] ++ [c.ptr] := rfl
      rw [this]
      exact List.perm_append_comm
    exact hp1.trans hp2
  have hcp_not : c.ptr ∉ [s.heap.nid, a.ptr, b.ptr] := by
    simp [List.mem_cons]
    omega
  have hP1 := filter_ne_perm _ _ c.ptr hP0 hcp_not
  dsimp only [Heap.free]
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, hu, ?_, ?_⟩
  · simp [CACHE_MAX]
  · simp [List.nodup_cons] at hkeys ⊢
    grind
  · rwa [hR]
  · rw [hR]
    simp [hab]
    omega
  · intro b' hb
    dsimp
    rw [hR] at hb
    simp only [List.mem_cons, List.not_mem_nil, or_false] at hb
    rcases hb with rfl | rfl | rfl <;> omega
  · intro x hx
    dsimp
    rw [hR]
    simp only [List.mem_cons] at hx
    rcases hx with rfl | hx
    · exact ⟨by omega, hcp_not⟩
    · obtain ⟨h1, h2⟩ := hfr x hx
      refine ⟨by omega, ?_⟩
      simp at h2 ⊢
      grind
  · have hm : c.ptr ∈ s.heap.blocks := hheap.mem_iff.mpr (by simp)
    simp [hd, hm]
  · intro x hx
    simp only [List.mem_cons, List.not_mem_nil, or_false] at hx
    rcases hx with rfl | rfl | rfl <;> simp <;> omega
  · simp only [List.pairwise_cons, List.mem_cons, List.not_mem_nil, or_false]
    refine ⟨?_, ?_, ?_, List.Pairwise.nil⟩
    · intro x hx; rcases hx with rfl | rfl <;> simp <;> omega
    · intro _ hx; subst hx; exact hab_ts
    · intro _ hx; exact hx.elim

-- 1ステップで不変条件が保たれる
theorem inv_step (s : State) (h : StateInv s) (k : Nat) : StateInv (request s k) := by
  unfold request Heap.alloc
  dsimp only
  split
  · rename_i e hfind
    exact inv_hit s h e k hfind
  · rename_i hnone
    have hn : ∀ x ∈ s.table, x.key ≠ k := by
      intro x hx hk
      have := List.find?_eq_none.mp hnone x hx
      simp [hk] at this
    split
    · rename_i hgt
      have hlen3 : s.table.length = 3 := by
        have := h.1
        simp [CACHE_MAX] at hgt this
        omega
      obtain ⟨a, b, c, htab⟩ : ∃ a b c, s.table = [a, b, c] := by
        cases ht : s.table with
        | nil => simp [ht] at hlen3
        | cons a t =>
          cases t with
          | nil => simp [ht] at hlen3
          | cons b t =>
            cases t with
            | nil => simp [ht] at hlen3
            | cons c t =>
              cases t with
              | nil => exact ⟨a, b, c, rfl⟩
              | cons d t => simp [ht] at hlen3
      simp only [htab, List.dropLast]
      exact inv_evict s h a b c k htab hn
    · rename_i hle
      exact inv_miss_small s h k hn (by simp [CACHE_MAX] at hle ⊢; omega)

theorem reach_length (t : List Entry) : (reach t).length = t.length :=
  List.length_map _

theorem pairwise_isDesc {t : List Entry} (hp : List.Pairwise (fun a b => a.ts > b.ts) t) :
    isDesc t = true := by
  induction t with
  | nil => rfl
  | cons a t ih =>
    cases t with
    | nil => rfl
    | cons b rest =>
      have hp2 := hp.tail
      simp only [List.pairwise_cons, List.mem_cons, forall_eq_or_imp] at hp
      simp [isDesc, hp.1.1, ih hp2]

-- 到達可能な状態の定義
inductive Reach : State → Prop
  | init : Reach init
  | step (s : State) (k : Nat) : Reach s → Reach (request s k)

theorem reach_inv {s : State} (h : Reach s) : StateInv s := by
  induction h with
  | init => exact inv_init
  | step s k _ ih => exact inv_step s ih k

-- 到達可能な全ての状態でM1〜M6を満たす(要求列の長さに上限なし)
theorem holds_M1 {s : State} (h : Reach s) : M1 s = true := by
  obtain ⟨_, _, hheap, _⟩ := reach_inv h
  simp only [M1, reachable_eq, Bool.and_eq_true, List.all_eq_true, List.contains_iff_mem]
  exact ⟨fun b hb => hheap.mem_iff.mp hb, fun b hb => hheap.mem_iff.mpr hb⟩

theorem holds_M2 {s : State} (h : Reach s) : M2 s = true := by
  obtain ⟨hlen, hkeys, _⟩ := reach_inv h
  simp only [M2, Bool.and_eq_true, List.all_eq_true, decide_eq_true_eq, beq_iff_eq]
  exact ⟨hlen, fun e he => count_key Entry.key s.table hkeys e he⟩

theorem holds_M3 {s : State} (h : Reach s) : M3 s = true := by
  obtain ⟨_, _, _, _, _, _, hd, _⟩ := reach_inv h
  simp [M3, hd]

theorem holds_M4 {s : State} (h : Reach s) : M4 s = true := by
  obtain ⟨_, _, _, _, _, _, _, hu, _⟩ := reach_inv h
  simp [M4, hu]

theorem holds_M5 {s : State} (h : Reach s) : M5 s = true := by
  obtain ⟨hlen, _, hheap, _⟩ := reach_inv h
  have := hheap.length_eq
  rw [reach_length] at this
  simp only [M5, decide_eq_true_eq]
  omega

theorem holds_M6 {s : State} (h : Reach s) : M6 s = true := by
  obtain ⟨_, _, _, _, _, _, _, _, _, hpair⟩ := reach_inv h
  exact pairwise_isDesc hpair

-- 任意の要求列 ks に対する run ks が Reach に含まれることの接続定理
theorem reach_foldl (s : State) (hs : Reach s) (ks : List Nat) : Reach (ks.foldl request s) := by
  induction ks generalizing s with
  | nil => exact hs
  | cons k ks ih => exact ih (request s k) (Reach.step s k hs)

theorem reach_run (ks : List Nat) : Reach (run ks) :=
  reach_foldl init Reach.init ks

theorem run_M1 (ks : List Nat) : M1 (run ks) = true := holds_M1 (reach_run ks)
theorem run_M2 (ks : List Nat) : M2 (run ks) = true := holds_M2 (reach_run ks)
theorem run_M3 (ks : List Nat) : M3 (run ks) = true := holds_M3 (reach_run ks)
theorem run_M4 (ks : List Nat) : M4 (run ks) = true := holds_M4 (reach_run ks)
theorem run_M5 (ks : List Nat) : M5 (run ks) = true := holds_M5 (reach_run ks)
theorem run_M6 (ks : List Nat) : M6 (run ks) = true := holds_M6 (reach_run ks)

-- 公理チェック (sorryAx が含まれず標準公理のみであることを確認)
#print axioms run_M1
#print axioms run_M2
#print axioms run_M3
#print axioms run_M4
#print axioms run_M5
#print axioms run_M6
