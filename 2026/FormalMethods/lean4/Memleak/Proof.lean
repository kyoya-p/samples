-- 🤖 AI生成: 具体例の確認(decide)と、修正版(fix=true)の全ステップ帰納法による定理証明
import Memleak.Props

open Memleak

-- ===== 具体的な実行による確認(decide: Leanのカーネルが評価) =====
-- バグ版: 4種類のキーを要求すると、末尾を追い出す際に値がリークする(M1違反)。3件までは違反しない。
example : M1 (run false [1, 2, 3]) = true := by decide
example : M1 (run false [1, 2, 3, 4]) = false := by decide
-- バグ版: 同様に heap が 6 を超える(M5違反)
example : M5 (run false [1, 2, 3, 4]) = false := by decide
-- 修正版: 同じ要求列でも M1・M5 を満たす
example : M1 (run true [1, 2, 3, 4]) = true := by decide
example : M5 (run true [1, 2, 3, 4]) = true := by decide

-- ===== 修正版(fix=true)の全ステップでの証明(帰納法) =====
namespace Memleak

def reach (t : List Entry) : List Nat := t.flatMap (fun e => [e.ent, e.ptr])

theorem reachable_eq (s : State) : reachable s = reach s.table := rfl

-- 帰納的不変条件
def Inv (s : State) : Prop :=
  s.table.length ≤ CACHE_MAX ∧
  (s.table.map Entry.key).Nodup ∧
  s.heap.Perm (reach s.table) ∧
  (reach s.table).Nodup ∧
  (∀ b ∈ reach s.table, b < s.nid) ∧
  (∀ b ∈ s.freed, b < s.nid ∧ b ∉ reach s.table) ∧
  s.dfree = false ∧ s.uaf = false

theorem inv_init : Inv init := by
  simp [Inv, init, reach, CACHE_MAX]

-- ヒット: keyが一意なら、e を先頭へ移動した表は元の表の並べ替え
theorem move_front (t : List Entry) (e : Entry) (req : Nat)
    (hnd : (t.map Entry.key).Nodup) (he : e ∈ t) (hk : e.key = req) :
    t.Perm (e :: t.filter (fun x => x.key != req)) := by
  induction t with
  | nil => simp at he
  | cons a t ih =>
    simp only [List.map_cons, List.nodup_cons, List.mem_map] at hnd
    obtain ⟨ha, hnd'⟩ := hnd
    rcases List.mem_cons.mp he with rfl | het
    · have : t.filter (fun x => x.key != req) = t := by
        apply List.filter_eq_self.mpr
        intro x hx
        have : x.key ≠ e.key := fun h => ha ⟨x, hx, h⟩
        simp [hk] at this ⊢
        omega
      simp [hk, this]
    · have hne : a.key ≠ req := fun h => ha ⟨e, het, by omega⟩
      have hf : (a :: t).filter (fun x => x.key != req) = a :: t.filter (fun x => x.key != req) := by
        simp [hne]
      rw [hf]
      exact (List.Perm.cons a (ih hnd' het)).trans (List.Perm.swap e a _)

theorem mem_reach_ptr {t : List Entry} {e : Entry} (he : e ∈ t) : e.ptr ∈ reach t := by
  simp only [reach, List.mem_flatMap]
  exact ⟨e, he, by simp⟩

theorem inv_hit (s : State) (h : Inv s) (e : Entry) (req : Nat)
    (hfind : s.table.find? (fun x => x.key == req) = some e) :
    Inv { s with table := e :: s.table.filter (fun x => x.key != req),
                 uaf := s.uaf || s.freed.contains e.ptr } := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu⟩ := h
  have he : e ∈ s.table := List.mem_of_find?_eq_some hfind
  have hk : e.key = req := by
    have := List.find?_some hfind
    simpa using this
  have P := move_front s.table e req hkeys he hk
  have R : (reach s.table).Perm (reach (e :: s.table.filter (fun x => x.key != req))) :=
    P.flatMap_right _
  have hc : s.freed.contains e.ptr = false := by
    cases hcb : s.freed.contains e.ptr with
    | false => rfl
    | true => exact absurd (mem_reach_ptr he) ((hfr _ (List.contains_iff_mem.mp hcb)).2)
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · exact P.length_eq ▸ hlen
  · exact (P.map Entry.key).nodup_iff.mp hkeys
  · exact hheap.trans R
  · exact R.nodup_iff.mp hnd
  · intro b hb; exact hlt b (R.mem_iff.mpr hb)
  · intro b hb
    obtain ⟨h1, h2⟩ := hfr b hb
    exact ⟨h1, fun hm => h2 (R.mem_iff.mpr hm)⟩
  · exact hd
  · have hc2 : e.ptr ∉ s.freed := fun hm => (hfr _ hm).2 (mem_reach_ptr he)
    simp [hu, hc2]

-- ミス(件数が上限未満): 新しいエントリを先頭に追加するだけ
theorem inv_miss_small (s : State) (h : Inv s) (req : Nat)
    (hnone : ∀ x ∈ s.table, x.key ≠ req) (hl : s.table.length + 1 ≤ CACHE_MAX) :
    Inv { s with heap := s.heap ++ [s.nid, s.nid + 1],
                 table := { key := req, ent := s.nid + 1, ptr := s.nid } :: s.table,
                 nid := s.nid + 2 } := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu⟩ := h
  have hR : reach ({ key := req, ent := s.nid + 1, ptr := s.nid } :: s.table)
      = [s.nid + 1, s.nid] ++ reach s.table := by simp [reach]
  have hv : s.nid ∉ reach s.table := fun hm => by have := hlt _ hm; omega
  have hc : s.nid + 1 ∉ reach s.table := fun hm => by have := hlt _ hm; omega
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, hd, hu⟩
  · simp; omega
  · simp only [List.map_cons, List.nodup_cons, List.mem_map]
    refine ⟨?_, hkeys⟩
    rintro ⟨x, hx, hxk⟩
    exact hnone x hx hxk
  · rw [hR]
    exact ((hheap.append_right [s.nid, s.nid + 1]).trans (List.perm_append_comm)).trans
      (List.Perm.append_right _ (List.Perm.swap _ _ []))
  · rw [hR]
    simp [hnd, hv, hc]
  · intro b hb
    rw [hR] at hb
    simp at hb
    rcases hb with hb | hb | hb
    · simp; omega
    · simp; omega
    · have := hlt b hb; simp; omega
  · intro b hb
    obtain ⟨h1, h2⟩ := hfr b hb
    rw [hR]
    refine ⟨by simp; omega, ?_⟩
    simp
    refine ⟨by omega, by omega, h2⟩

-- 解放(removeAll)の一般補題: heapが A++F の並べ替えで、Fをfreeして新ブロックVを足すと V++A の並べ替え
theorem removeAll_perm (H A F V : List Nat) (hH : H.Perm (A ++ F)) (hnd : (A ++ F).Nodup)
    (hV : ∀ x ∈ V, x ∉ F) :
    (removeAll (H ++ V) F).Perm (V ++ A) := by
  have h1 : (H ++ V).Perm ((A ++ F) ++ V) := hH.append_right V
  have h2 := h1.filter (fun x => !F.contains x)
  have hA : A.filter (fun x => !F.contains x) = A := by
    apply List.filter_eq_self.mpr
    intro x hx
    have := List.nodup_append.mp hnd
    have hxF : x ∉ F := fun hm => this.2.2 x hx x hm rfl
    simpa using hxF
  have hF : F.filter (fun x => !F.contains x) = [] := by
    apply List.filter_eq_nil_iff.mpr
    intro x hx
    simp [hx]
  have hVf : V.filter (fun x => !F.contains x) = V := by
    apply List.filter_eq_self.mpr
    intro x hx
    simpa using hV x hx
  have h3 : (A ++ F ++ V).filter (fun x => !F.contains x) = A ++ V := by
    rw [List.filter_append, List.filter_append, hA, hF, hVf]
    simp
  rw [h3] at h2
  exact h2.trans List.perm_append_comm

-- ミス(満杯=3件): 先頭に追加し、末尾 c の構造体と値を両方freeする(修正版)
theorem inv_evict (s : State) (h : Inv s) (a b c : Entry) (req : Nat)
    (htab : s.table = [a, b, c]) (hnone : ∀ x ∈ s.table, x.key ≠ req) :
    Inv { s with heap := removeAll (s.heap ++ [s.nid, s.nid + 1]) [c.ent, c.ptr],
                 table := [{ key := req, ent := s.nid + 1, ptr := s.nid }, a, b],
                 nid := s.nid + 2,
                 freed := s.freed ++ [c.ent, c.ptr],
                 dfree := s.dfree || !([c.ent, c.ptr].all (fun x => s.heap.contains x)) } := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu⟩ := h
  have hna := hnone a (by simp [htab])
  have hnb := hnone b (by simp [htab])
  rw [htab] at hkeys hheap hnd hlt hfr
  have hr : reach [a, b, c] = [a.ent, a.ptr, b.ent, b.ptr] ++ [c.ent, c.ptr] := by simp [reach]
  rw [hr] at hheap hnd hlt hfr
  have hR : reach [{ key := req, ent := s.nid + 1, ptr := s.nid }, a, b]
      = [s.nid + 1, s.nid] ++ [a.ent, a.ptr, b.ent, b.ptr] := by simp [reach]
  have hce : c.ent < s.nid := hlt _ (by simp)
  have hcp : c.ptr < s.nid := hlt _ (by simp)
  have hAlt : ∀ x ∈ [a.ent, a.ptr, b.ent, b.ptr], x < s.nid := fun x hx => hlt x (by simp at hx ⊢; omega)
  have hVF : ∀ x ∈ [s.nid, s.nid + 1], x ∉ [c.ent, c.ptr] := by
    intro x hx hm; simp at hx hm; omega
  have hP := removeAll_perm s.heap [a.ent, a.ptr, b.ent, b.ptr] [c.ent, c.ptr] [s.nid, s.nid + 1]
    hheap hnd hVF
  have hAnd := (List.nodup_append.mp hnd).1
  have hCF := (List.nodup_append.mp hnd).2.2
  have hcheap : ∀ x, x ∈ [c.ent, c.ptr] → s.heap.contains x = true := by
    intro x hx
    apply List.contains_iff_mem.mpr
    exact hheap.mem_iff.mpr (by simp at hx ⊢; omega)
  have hall : [c.ent, c.ptr].all (fun x => s.heap.contains x) = true :=
    List.all_eq_true.mpr (fun x hx => hcheap x hx)
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, hu⟩
  · simp [CACHE_MAX]
  · simp [List.nodup_cons] at hkeys ⊢
    grind
  · rw [hR]
    exact hP.trans (List.Perm.append_right _ (List.Perm.swap _ _ []))
  · rw [hR]
    simp only [List.nodup_append]
    refine ⟨by simp, hAnd, ?_⟩
    intro x hx y hy
    simp at hx
    have := hAlt y hy
    omega
  · intro b' hb
    rw [hR] at hb
    simp only [List.mem_append, List.mem_cons, List.not_mem_nil, or_false] at hb
    rcases hb with (hb | hb) | hb
    · simp; omega
    · simp; omega
    · have := hAlt b' (by simpa using hb); simp; omega
  · intro x hx
    rw [hR]
    simp only [List.mem_append] at hx
    rcases hx with hx | hx
    · obtain ⟨h1, h2⟩ := hfr x hx
      refine ⟨by simp; omega, ?_⟩
      simp at h2 ⊢
      grind
    · have hxlt : x < s.nid := hlt x (List.mem_append.mpr (Or.inr hx))
      have hxA : ∀ y ∈ [a.ent, a.ptr, b.ent, b.ptr], y ≠ x := fun y hy => hCF y hy x hx
      refine ⟨by simp; omega, ?_⟩
      have h1 := hxA a.ent (by simp)
      have h2 := hxA a.ptr (by simp)
      have h3 := hxA b.ent (by simp)
      have h4 := hxA b.ptr (by simp)
      simp
      grind
  · simp [hd]
    exact ⟨hheap.mem_iff.mpr (by simp), hheap.mem_iff.mpr (by simp)⟩

-- 1ステップで不変条件が保たれる(修正版)
theorem inv_step (s : State) (h : Inv s) (k : Nat) : Inv (request true s k) := by
  unfold request
  simp only [↓reduceIte, eq_self]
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
      simp only [htab]
      simpa using inv_evict s h a b c k htab hn
    · rename_i hle
      exact inv_miss_small s h k hn (by simp [CACHE_MAX] at hle ⊢; omega)

theorem reach_length (t : List Entry) : (reach t).length = 2 * t.length := by
  induction t with
  | nil => simp [reach]
  | cons a t ih => simp [reach] at ih ⊢; omega

-- keyが一意なら、各エントリのkeyに一致する要素はちょうど1つ
theorem count_key (t : List Entry) (hnd : (t.map Entry.key).Nodup) (e : Entry) (he : e ∈ t) :
    (t.filter (fun x => x.key == e.key)).length = 1 := by
  induction t with
  | nil => simp at he
  | cons a t ih =>
    simp only [List.map_cons, List.nodup_cons, List.mem_map] at hnd
    obtain ⟨ha, hnd'⟩ := hnd
    rcases List.mem_cons.mp he with rfl | het
    · have : t.filter (fun x => x.key == e.key) = [] := by
        apply List.filter_eq_nil_iff.mpr
        intro x hx
        have : x.key ≠ e.key := fun h => ha ⟨x, hx, h⟩
        simpa using this
      simp [this]
    · have hne : a.key ≠ e.key := fun h => ha ⟨e, het, h.symm⟩
      simp [hne, ih hnd' het]

-- 到達可能な状態の定義(修正版)
inductive Reach : State → Prop
  | init : Reach init
  | step (s : State) (k : Nat) : Reach s → Reach (request true s k)

theorem reach_inv {s : State} (h : Reach s) : Inv s := by
  induction h with
  | init => exact inv_init
  | step s k _ ih => exact inv_step s ih k

-- 修正版は、到達可能な全ての状態でM1〜M5を満たす(要求列の長さに上限なし)
theorem fixed_M1 {s : State} (h : Reach s) : M1 s = true := by
  obtain ⟨_, _, hheap, _⟩ := reach_inv h
  simp only [M1, reachable_eq, Bool.and_eq_true, List.all_eq_true, List.contains_iff_mem]
  exact ⟨fun b hb => hheap.mem_iff.mp hb, fun b hb => hheap.mem_iff.mpr hb⟩

theorem fixed_M2 {s : State} (h : Reach s) : M2 s = true := by
  obtain ⟨hlen, hkeys, _⟩ := reach_inv h
  simp only [M2, Bool.and_eq_true, List.all_eq_true, decide_eq_true_eq, beq_iff_eq]
  exact ⟨hlen, fun e he => count_key s.table hkeys e he⟩

theorem fixed_M3 {s : State} (h : Reach s) : M3 s = true := by
  obtain ⟨_, _, _, _, _, _, hd, _⟩ := reach_inv h
  simp [M3, hd]

theorem fixed_M4 {s : State} (h : Reach s) : M4 s = true := by
  obtain ⟨_, _, _, _, _, _, _, hu⟩ := reach_inv h
  simp [M4, hu]

theorem fixed_M5 {s : State} (h : Reach s) : M5 s = true := by
  obtain ⟨hlen, _, hheap, _⟩ := reach_inv h
  have := hheap.length_eq
  rw [reach_length] at this
  simp only [M5, decide_eq_true_eq]
  simp [CACHE_MAX] at hlen ⊢
  omega

end Memleak
