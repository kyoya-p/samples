-- 定理証明: バグ版(ModelBuggy)での反例存在確認と、修正版(ModelFixed)の全ステップ帰納法証明
import Memleak.ModelBuggy
import Memleak.ModelFixed
import Memleak.Props

open Memleak

-- ===== 1. バグ版モデル: 4種類目のキー要求(追い出し発生)で M1・M5 が破綻する =====
theorem buggy_violates_M1 : ∃ ks, M1 (Buggy.run ks) = false := ⟨[1, 2, 3, 4], by decide⟩
theorem buggy_violates_M5 : ∃ ks, M5 (Buggy.run ks) = false := ⟨[1, 2, 3, 4], by decide⟩

-- 同じ要求列でも修正版モデルは M1・M5 を満たす
example : M1 (Fixed.run [1, 2, 3, 4]) = true := by decide
example : M5 (Fixed.run [1, 2, 3, 4]) = true := by decide

-- ===== 2. 修正版モデル: 帰納法により到達可能な全状態(無限ステップ)で M1〜M5 を証明 =====
namespace Memleak.Fixed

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
    t.Perm (e :: t.filter (·.key != req)) := by
  induction t with
  | nil => simp at he
  | cons a t ih =>
    simp only [List.map_cons, List.nodup_cons, List.mem_map] at hnd
    obtain ⟨ha, hnd'⟩ := hnd
    rcases List.mem_cons.mp he with rfl | het
    · have : t.filter (·.key != req) = t := by
        apply List.filter_eq_self.mpr
        intro x hx
        have : x.key ≠ e.key := fun h => ha ⟨x, hx, h⟩
        simp [hk] at this ⊢
        omega
      simp [hk, this]
    · have hne : a.key ≠ req := fun h => ha ⟨e, het, by omega⟩
      have hf : (a :: t).filter (·.key != req) = a :: t.filter (·.key != req) := by
        simp [hne]
      rw [hf]
      exact (List.Perm.cons a (ih hnd' het)).trans (List.Perm.swap e a _)

theorem mem_reach_ptr {t : List Entry} {e : Entry} (he : e ∈ t) : e.ptr ∈ reach t := by
  simp only [reach, List.mem_flatMap]
  exact ⟨e, he, by simp⟩

theorem inv_hit (s : State) (h : Inv s) (e : Entry) (req : Nat)
    (hfind : s.table.find? (·.key == req) = some e) :
    Inv { s with table := e :: s.table.filter (·.key != req),
                 uaf := s.uaf || s.freed.contains e.ptr } := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu⟩ := h
  have he : e ∈ s.table := List.mem_of_find?_eq_some hfind
  have hk : e.key = req := by
    have := List.find?_some hfind
    simpa using this
  have P := move_front s.table e req hkeys he hk
  have R : (reach s.table).Perm (reach (e :: s.table.filter (·.key != req))) :=
    P.flatMap_right _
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
    Inv { s with heap := s.heap ++ [s.nid] ++ [s.nid + 1],
                 table := { key := req, ent := s.nid + 1, ptr := s.nid } :: s.table,
                 nid := s.nid + 1 + 1 } := by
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
  · rw [hR, List.append_assoc]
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

-- 1ブロック解放の補題: H が p :: rest の並べ替え(重複なし)なら、p を除いた結果は rest の並べ替え
theorem filter_ne_perm (H rest : List Nat) (p : Nat)
    (hH : H.Perm (p :: rest)) (hp : p ∉ rest) :
    (H.filter (· != p)).Perm rest := by
  have h1 := hH.filter (· != p)
  have h2 : (p :: rest).filter (· != p) = rest := by
    rw [List.filter_cons_of_neg (by simp)]
    apply List.filter_eq_self.mpr
    intro x hx
    have : x ≠ p := fun h => hp (h ▸ hx)
    simpa using this
  rwa [h2] at h1

-- ミス(満杯=3件): 先頭に追加し、末尾 c の構造体と値を両方freeする(修正版)
theorem inv_evict (s : State) (h : Inv s) (a b c : Entry) (req : Nat)
    (htab : s.table = [a, b, c]) (hnone : ∀ x ∈ s.table, x.key ≠ req) :
    let s1 := { s with heap := s.heap ++ [s.nid] ++ [s.nid + 1],
                       table := [{ key := req, ent := s.nid + 1, ptr := s.nid }, a, b],
                       nid := s.nid + 1 + 1 }
    Inv (free (free s1 c.ent) c.ptr) := by
  obtain ⟨hlen, hkeys, hheap, hnd, hlt, hfr, hd, hu⟩ := h
  have hna := hnone a (by simp [htab])
  have hnb := hnone b (by simp [htab])
  rw [htab] at hkeys hheap hnd hlt hfr
  have hr : reach [a, b, c] = [a.ent, a.ptr, b.ent, b.ptr] ++ [c.ent, c.ptr] := by simp [reach]
  rw [hr] at hheap hnd hlt hfr
  have hR : reach [{ key := req, ent := s.nid + 1, ptr := s.nid }, a, b]
      = [s.nid + 1, s.nid, a.ent, a.ptr, b.ent, b.ptr] := by simp [reach]
  have hAlt : ∀ x ∈ [a.ent, a.ptr, b.ent, b.ptr], x < s.nid := fun x hx => hlt x (by simp at hx ⊢; omega)
  have hce : c.ent < s.nid := hlt _ (by simp)
  have hcp : c.ptr < s.nid := hlt _ (by simp)
  obtain ⟨hAnd, hCnd, hCF⟩ := List.nodup_append.mp hnd
  have hcne : c.ent ≠ c.ptr := by simpa using hCnd
  let target := [s.nid + 1, s.nid, a.ent, a.ptr, b.ent, b.ptr]
  have hP0 : (s.heap ++ [s.nid] ++ [s.nid + 1]).Perm (c.ent :: c.ptr :: target) := by
    rw [List.append_assoc]
    have hp1 := (hheap.append_right [s.nid, s.nid + 1]).trans List.perm_append_comm
    have hp2 : ([s.nid, s.nid + 1] ++ ([a.ent, a.ptr, b.ent, b.ptr] ++ [c.ent, c.ptr])).Perm
        ([c.ent, c.ptr] ++ target) := by
      have hswap : [s.nid, s.nid + 1].Perm [s.nid + 1, s.nid] := List.Perm.swap _ _ []
      have hbase : ([s.nid, s.nid + 1] ++ [a.ent, a.ptr, b.ent, b.ptr]).Perm target :=
        hswap.append_right _
      rw [← List.append_assoc]
      exact (hbase.append_right [c.ent, c.ptr]).trans List.perm_append_comm
    exact hp1.trans hp2
  have hce_not : c.ent ∉ c.ptr :: target := by
    have h1 := hCF a.ent (by simp) c.ent (by simp)
    have h2 := hCF a.ptr (by simp) c.ent (by simp)
    have h3 := hCF b.ent (by simp) c.ent (by simp)
    have h4 := hCF b.ptr (by simp) c.ent (by simp)
    simp only [target, List.mem_cons, List.not_mem_nil, or_false]
    omega
  have hcp_not : c.ptr ∉ target := by
    have h1 := hCF a.ent (by simp) c.ptr (by simp)
    have h2 := hCF a.ptr (by simp) c.ptr (by simp)
    have h3 := hCF b.ent (by simp) c.ptr (by simp)
    have h4 := hCF b.ptr (by simp) c.ptr (by simp)
    simp only [target, List.mem_cons, List.not_mem_nil, or_false]
    omega
  have hP1 := filter_ne_perm _ _ c.ent hP0 hce_not
  have hP2 := filter_ne_perm _ _ c.ptr hP1 hcp_not
  dsimp only [free]
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, hu⟩
  · simp [CACHE_MAX]
  · simp [List.nodup_cons] at hkeys ⊢
    grind
  · rwa [hR]
  · rw [hR]
    rw [show [s.nid + 1, s.nid, a.ent, a.ptr, b.ent, b.ptr] = [s.nid + 1, s.nid] ++ [a.ent, a.ptr, b.ent, b.ptr] from rfl]
    simp only [List.nodup_append]
    refine ⟨by simp, hAnd, ?_⟩
    intro x hx y hy
    simp at hx
    have := hAlt y hy
    omega
  · intro b' hb
    dsimp
    rw [hR] at hb
    simp only [List.mem_cons, List.not_mem_nil, or_false] at hb
    rcases hb with rfl | rfl | rfl | rfl | rfl | rfl
    · omega
    · omega
    · have := hAlt a.ent (by simp); omega
    · have := hAlt a.ptr (by simp); omega
    · have := hAlt b.ent (by simp); omega
    · have := hAlt b.ptr (by simp); omega
  · intro x hx
    rw [hR]
    simp only [List.mem_cons] at hx
    rcases hx with rfl | rfl | hx
    · exact ⟨by simp; omega, hcp_not⟩
    · refine ⟨by simp; omega, fun hm => hce_not (List.mem_cons_of_mem _ hm)⟩
    · obtain ⟨h1, h2⟩ := hfr x hx
      refine ⟨by simp; omega, ?_⟩
      simp at h2 ⊢
      grind
  · have hm1 : c.ent ∈ s.heap := hheap.mem_iff.mpr (by simp)
    have hm2 : c.ptr ∈ s.heap := hheap.mem_iff.mpr (by simp)
    simp [hd, hm1, hm2, hcne.symm]

-- 1ステップで不変条件が保たれる(修正版)
theorem inv_step (s : State) (h : Inv s) (k : Nat) : Inv (request s k) := by
  unfold request alloc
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
      simp only [htab, List.dropLast, List.getLast]
      exact inv_evict s h a b c k htab hn
    · rename_i hle
      exact inv_miss_small s h k hn (by simp [CACHE_MAX] at hle ⊢; omega)

theorem reach_length (t : List Entry) : (reach t).length = 2 * t.length := by
  induction t with
  | nil => simp [reach]
  | cons a t ih => simp [reach] at ih ⊢; omega

-- keyが一意なら、各エントリのkeyに一致する要素はちょうど1つ
theorem count_key (t : List Entry) (hnd : (t.map Entry.key).Nodup) (e : Entry) (he : e ∈ t) :
    (t.filter (·.key == e.key)).length = 1 := by
  induction t with
  | nil => simp at he
  | cons a t ih =>
    simp only [List.map_cons, List.nodup_cons, List.mem_map] at hnd
    obtain ⟨ha, hnd'⟩ := hnd
    rcases List.mem_cons.mp he with rfl | het
    · have : t.filter (·.key == e.key) = [] := by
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
  | step (s : State) (k : Nat) : Reach s → Reach (request s k)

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

end Memleak.Fixed
