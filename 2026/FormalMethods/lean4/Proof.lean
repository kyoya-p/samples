-- 定理証明 (StdLib.lean + Common.lean + Model*.lean + Props.lean と連結して lean --stdin で評価)

-- ===== 1. 具体例による検証 (decide: M1〜M4 すべてを確認) =====

example : M1 (run [1, 2, 3, 4]) = true := by decide
example : M2 (run [1, 2, 3, 4]) = true := by decide
example : M3 (run [1, 2, 3, 4]) = true := by decide
example : M4 (run [1, 2, 3, 4]) = true := by decide

-- ===== 2. 帰納法による全到達状態(無限ステップ)での証明 =====
def reach (t : List Entry) : List Nat := t.map Entry.ptr

theorem reachable_eq (s : State) : reachable s = reach s.table := rfl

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

theorem inv_init : StateInv init := by
  simp [StateInv, init, reach, CACHE_MAX]

theorem mem_reach_ptr {t : List Entry} {e : Entry} (he : Membership.mem t e) : Membership.mem (reach t) e.ptr :=
  List.mem_map.mpr (Exists.intro e (And.intro he rfl))

theorem inv_hit (s : State) (h : StateInv s) (e : Entry) (req : Nat)
    (hfind : s.table.find? (fun x => x.key == req) = some e) :
    StateInv { heap  := s.heap.use e.ptr,
               table := { e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req),
               tick  := s.tick + 1 } := by
  have hlen  := h.1
  have hkeys := h.2.1
  have hheap := h.2.2.1
  have hnd   := h.2.2.2.1
  have hlt   := h.2.2.2.2.1
  have hfr   := h.2.2.2.2.2.1
  have hd    := h.2.2.2.2.2.2.1
  have hu    := h.2.2.2.2.2.2.2.1
  have hts   := h.2.2.2.2.2.2.2.2.1
  have hpair := h.2.2.2.2.2.2.2.2.2
  have he : Membership.mem s.table e := List.mem_of_find?_eq_some hfind
  have hk : e.key = req := by
    have hf := List.find?_some hfind
    simpa using hf
  have P := move_front Entry.key s.table e req hkeys he hk
  have R : (reach s.table).Perm (reach ({ e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req))) := by
    simpa [reach] using P.map Entry.ptr
  have K : (s.table.map Entry.key).Perm (({ e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req)).map Entry.key) := by
    simpa using P.map Entry.key
  dsimp only [Heap.use]
  refine And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ ?_))))))))
  { have hpe := P.length_eq
    simp only [List.length_cons] at hpe
    simp only [List.length_cons]
    omega }
  { exact K.nodup_iff.mp hkeys }
  { exact hheap.trans R }
  { exact R.nodup_iff.mp hnd }
  { intro b hb; exact hlt b (R.mem_iff.mpr hb) }
  { intro b hb
    have hfb := hfr b hb
    exact And.intro hfb.1 (fun hm => hfb.2 (R.mem_iff.mpr hm)) }
  { exact hd }
  { have hc2 : Not (Membership.mem s.heap.freed e.ptr) := fun hm => (hfr _ hm).2 (mem_reach_ptr he)
    simp [hu, hc2] }
  { intro x hx
    simp only [List.mem_cons, List.mem_filter] at hx
    rcases hx with rfl | hx
    { simp }
    { have := hts x hx.1; simp; omega } }
  { simp only [List.pairwise_cons, List.mem_filter]
    refine And.intro ?_ (hpair.filter _)
    intro x hx
    have := hts x hx.1
    omega }

-- ミス(件数が上限未満): 新しいエントリを先頭に追加するだけ
theorem inv_miss_small (s : State) (h : StateInv s) (req : Nat)
    (hnone : forall x, Membership.mem s.table x -> Ne x.key req) (hl : s.table.length + 1 <= CACHE_MAX) :
    StateInv { heap  := { s.heap with blocks := s.heap.blocks ++ [s.heap.nid], nid := s.heap.nid + 1 },
               table := { key := req, ptr := s.heap.nid, ts := s.tick + 1 } :: s.table,
               tick  := s.tick + 1 } := by
  have hlen  := h.1
  have hkeys := h.2.1
  have hheap := h.2.2.1
  have hnd   := h.2.2.2.1
  have hlt   := h.2.2.2.2.1
  have hfr   := h.2.2.2.2.2.1
  have hd    := h.2.2.2.2.2.2.1
  have hu    := h.2.2.2.2.2.2.2.1
  have hts   := h.2.2.2.2.2.2.2.2.1
  have hpair := h.2.2.2.2.2.2.2.2.2
  have hR : reach ({ key := req, ptr := s.heap.nid, ts := s.tick + 1 } :: s.table) = s.heap.nid :: reach s.table := rfl
  have hv : Not (Membership.mem (reach s.table) s.heap.nid) := fun hm => by have := hlt _ hm; omega
  refine And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro hd (And.intro hu (And.intro ?_ ?_))))))))
  { simp; omega }
  { simp only [List.map_cons, List.nodup_cons, List.mem_map]
    refine And.intro ?_ hkeys
    intro hex
    cases hex with
    | intro x hxx => exact hnone x hxx.1 hxx.2 }
  { rw [hR]
    exact (hheap.append_right [s.heap.nid]).trans (List.perm_append_comm) }
  { rw [hR]
    simp [hnd, hv] }
  { intro b hb
    dsimp
    rw [hR] at hb
    simp at hb
    rcases hb with rfl | hb
    { omega }
    { have := hlt b hb; omega } }
  { intro b hb
    have hfb := hfr b hb
    dsimp
    rw [hR]
    refine And.intro (by omega) ?_
    simp [List.mem_cons]
    exact And.intro (by omega) hfb.2 }
  { intro x hx
    simp only [List.mem_cons] at hx
    rcases hx with rfl | hx
    { simp }
    { have := hts x hx; simp; omega } }
  { simp only [List.pairwise_cons]
    refine And.intro ?_ hpair
    intro x hx
    have := hts x hx
    omega }

-- ミス(満杯=3件): 先頭に追加し、末尾 c の値 ptr を free する
theorem inv_evict (s : State) (h : StateInv s) (a b c : Entry) (req : Nat)
    (htab : s.table = [a, b, c]) (hnone : forall x, Membership.mem s.table x -> Ne x.key req) :
    let h1 : Heap := { s.heap with blocks := s.heap.blocks ++ [s.heap.nid], nid := s.heap.nid + 1 }
    StateInv { heap  := h1.free c.ptr,
               table := [{ key := req, ptr := s.heap.nid, ts := s.tick + 1 }, a, b],
               tick  := s.tick + 1 } := by
  have hlen  := h.1
  have hkeys := h.2.1
  have hheap := h.2.2.1
  have hnd   := h.2.2.2.1
  have hlt   := h.2.2.2.2.1
  have hfr   := h.2.2.2.2.2.1
  have hd    := h.2.2.2.2.2.2.1
  have hu    := h.2.2.2.2.2.2.2.1
  have hts   := h.2.2.2.2.2.2.2.2.1
  have hpair := h.2.2.2.2.2.2.2.2.2
  have hna := hnone a (by simp [htab])
  have hnb := hnone b (by simp [htab])
  have ha_ts : a.ts <= s.tick := hts a (by simp [htab])
  have hb_ts : b.ts <= s.tick := hts b (by simp [htab])
  rw [htab] at hkeys hheap hnd hlt hfr hpair
  simp only [List.pairwise_cons, List.mem_cons, List.not_mem_nil, or_false, forall_eq_or_imp] at hpair
  have hab_ts : a.ts > b.ts := hpair.1.1
  have hr : reach [a, b, c] = [a.ptr, b.ptr, c.ptr] := rfl
  rw [hr] at hheap hnd hlt hfr
  have hR : reach [{ key := req, ptr := s.heap.nid, ts := s.tick + 1 }, a, b] = [s.heap.nid, a.ptr, b.ptr] := rfl
  have ha_lt : a.ptr < s.heap.nid := hlt _ (by simp)
  have hb_lt : b.ptr < s.heap.nid := hlt _ (by simp)
  have hc_lt : c.ptr < s.heap.nid := hlt _ (by simp)
  simp only [List.nodup_cons, List.mem_cons, List.not_mem_nil, or_false, not_or] at hnd
  have hab := hnd.1.1
  have hac := hnd.1.2
  have hbc := hnd.2.1
  have hP0 : (s.heap.blocks ++ [s.heap.nid]).Perm (c.ptr :: [s.heap.nid, a.ptr, b.ptr]) := by
    have hp1 := (hheap.append_right [s.heap.nid]).trans List.perm_append_comm
    have hp2 : ([s.heap.nid, a.ptr, b.ptr, c.ptr]).Perm [c.ptr, s.heap.nid, a.ptr, b.ptr] := by
      have : [s.heap.nid, a.ptr, b.ptr, c.ptr] = [s.heap.nid, a.ptr, b.ptr] ++ [c.ptr] := rfl
      rw [this]
      exact List.perm_append_comm
    exact hp1.trans hp2
  have hcp_not : Not (Membership.mem [s.heap.nid, a.ptr, b.ptr] c.ptr) := by
    simp [List.mem_cons]
    omega
  have hP1 := filter_ne_perm _ _ c.ptr hP0 hcp_not
  dsimp only [Heap.free]
  refine And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro ?_ (And.intro hu (And.intro ?_ ?_))))))))
  { simp [CACHE_MAX] }
  { simp [List.nodup_cons] at hkeys
    simp [List.nodup_cons]
    grind }
  { rwa [hR] }
  { rw [hR]
    simp [hab]
    omega }
  { intro b' hb
    dsimp
    rw [hR] at hb
    simp only [List.mem_cons, List.not_mem_nil, or_false] at hb
    rcases hb with rfl | rfl | rfl <;> omega }
  { intro x hx
    dsimp
    rw [hR]
    simp only [List.mem_cons] at hx
    rcases hx with rfl | hx
    { exact And.intro (by omega) hcp_not }
    { have hfx := hfr x hx
      refine And.intro (by omega) ?_
      have hfx2 := hfx.2
      simp at hfx2
      simp
      grind } }
  { have hm : Membership.mem s.heap.blocks c.ptr := hheap.mem_iff.mpr (by simp)
    simp [hd, hm] }
  { intro x hx
    simp only [List.mem_cons, List.not_mem_nil, or_false] at hx
    rcases hx with rfl | rfl | rfl <;> simp <;> omega }
  { simp only [List.pairwise_cons, List.mem_cons, List.not_mem_nil, or_false]
    refine And.intro ?_ (And.intro ?_ (And.intro ?_ List.Pairwise.nil))
    { intro x hx; rcases hx with rfl | rfl <;> simp <;> omega }
    { intro _ hx; subst hx; exact hab_ts }
    { intro _ hx; exact hx.elim } }

-- 1ステップで不変条件が保たれる
theorem inv_step (s : State) (h : StateInv s) (k : Nat) : StateInv (request s k) := by
  unfold request Heap.alloc
  dsimp only
  split
  { rename_i e hfind
    exact inv_hit s h e k hfind }
  { rename_i hnone
    have hn : forall x, Membership.mem s.table x -> Ne x.key k := by
      intro x hx hk
      have := List.find?_eq_none.mp hnone x hx
      simp [hk] at this
    split
    { rename_i hgt
      have hlen3 : s.table.length = 3 := by
        have := h.1
        simp [CACHE_MAX] at hgt this
        omega
      have hex : Exists (fun a => Exists (fun b => Exists (fun c => s.table = [a, b, c]))) := by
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
              | nil => exact Exists.intro a (Exists.intro b (Exists.intro c rfl))
              | cons d t => simp [ht] at hlen3
      cases hex with
      | intro a ha =>
        cases ha with
        | intro b hb =>
          cases hb with
          | intro c htab =>
            simp only [htab, List.dropLast]
            exact inv_evict s h a b c k htab hn }
    { rename_i hle
      simp [CACHE_MAX] at hle
      exact inv_miss_small s h k hn (by simp [CACHE_MAX]; omega) } }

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
inductive Reach : State -> Prop
  | init : Reach init
  | step (s : State) (k : Nat) : Reach s -> Reach (request s k)

theorem reach_inv {s : State} (h : Reach s) : StateInv s := by
  induction h with
  | init => exact inv_init
  | step s k _ ih => exact inv_step s ih k

-- 到達可能な全ての状態でM1〜M4を満たす(要求列の長さに上限なし)
theorem holds_M1 {s : State} (h : Reach s) : M1 s = true := by
  have hi := reach_inv h
  have hlen  := hi.1
  have hkeys := hi.2.1
  have hpair := hi.2.2.2.2.2.2.2.2.2
  simp only [M1, Bool.and_eq_true, List.all_eq_true, decide_eq_true_eq, beq_iff_eq]
  exact And.intro (And.intro hlen (fun e he => count_key Entry.key s.table hkeys e he)) (pairwise_isDesc hpair)

theorem holds_M2 {s : State} (h : Reach s) : M2 s = true := by
  have hi := reach_inv h
  have hlen  := hi.1
  have hheap := hi.2.2.1
  have hlen_eq := hheap.length_eq
  rw [reach_length] at hlen_eq
  simp only [M2, reachable_eq, Bool.and_eq_true, List.all_eq_true, List.contains_iff_mem, decide_eq_true_eq]
  exact And.intro (And.intro (fun b hb => hheap.mem_iff.mp hb) (fun b hb => hheap.mem_iff.mpr hb)) (by omega)

theorem holds_M3 {s : State} (h : Reach s) : M3 s = true := by
  have hi := reach_inv h
  have hd := hi.2.2.2.2.2.2.1
  simp [M3, hd]

theorem holds_M4 {s : State} (h : Reach s) : M4 s = true := by
  have hi := reach_inv h
  have hu := hi.2.2.2.2.2.2.2.1
  simp [M4, hu]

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

-- 公理チェック (sorryAx が含まれず標準公理のみであることを確認)
#print axioms run_M1
#print axioms run_M2
#print axioms run_M3
#print axioms run_M4
