-- 定理検証 (StdLib.lean + Model.lean + Props.lean と連結して lean --stdin で実行)
-- 結論: 任意の要求列で M1 / M3 / M4 は成立し、M2 (メモリリークなし) は反例により不成立

-- ===== 1. 不変条件の定義 =====

def TableInv (tick : Nat) (t : List Entry) : Prop :=                    -- テーブルについての不変条件 (件数以外)
  (t.map Entry.key).Nodup /\                                            -- (a) key がユニーク
  t.Pairwise (fun a b => a.ts > b.ts) /\                                -- (b) 参照時刻 ts の降順 (規則C3)
  (forall e, Membership.mem t e -> e.ts <= tick)                        -- (c) 全キャッシュの ts は現在時刻以下

def StateInv (s : State) : Prop :=                                      -- 到達可能な全状態で成り立つ不変条件
  s.table.length <= CACHE_MAX /\                                        -- (1) 件数は 3 以下
  TableInv s.tick s.table /\                                            -- (2) テーブル不変条件 (a)(b)(c)
  s.heap.freed = [] /\                                                  -- (3) 一度も free していない (バグにより free が呼ばれない)
  s.heap.dfree = false /\                                               -- (4) 2重解放フラグは立たない
  s.heap.uaf = false                                                    -- (5) 解放後参照フラグは立たない

theorem inv_init : StateInv init := by                                  -- 初期状態で不変条件が成立
  refine And.intro (by decide) (And.intro ?_ (And.intro rfl (And.intro rfl rfl))) -- 件数 0 と ヒープ初期値は計算で確認
  exact And.intro List.nodup_nil (And.intro List.Pairwise.nil (fun e he => absurd he List.not_mem_nil)) -- 空テーブルは (a)(b)(c) を自明に満たす

-- ===== 2. 補助定理 =====

theorem tableInv_sublist {n : Nat} {t t' : List Entry}                  -- 部分列 (Sublist) はテーブル不変条件を保つ
    (h : TableInv n t) (hs : t'.Sublist t) : TableInv n t' :=
  And.intro ((hs.map Entry.key).nodup h.1)                              -- (a) Nodup は部分列に遺伝
    (And.intro (h.2.1.sublist hs)                                       -- (b) Pairwise は部分列に遺伝
      (fun e he => h.2.2 e (hs.subset he)))                             -- (c) 部分列の要素は元の要素

theorem evict_sub (t : List Entry) : (cacheEvict t).Sublist t := by      -- 規則C5 の結果は元テーブルの部分列
  unfold cacheEvict                                                     -- cacheEvict を展開
  split                                                                 -- 超過したかで場合分け
  { exact List.dropLast_sublist t }                                     -- dropLast は部分列
  { exact List.Sublist.refl t }                                         -- そのままなら自明

theorem evict_len (t : List Entry) (h : t.length <= CACHE_MAX + 1) :     -- 追加直後 (4件以下) なら規則C5 の後は 3件以下
    (cacheEvict t).length <= CACHE_MAX := by
  unfold cacheEvict                                                     -- cacheEvict を展開
  split                                                                 -- 超過したかで場合分け
  { rw [List.length_dropLast]; omega }                                  -- 末尾削除で 1 件減る
  { omega }                                                             -- 超過していなければ 3 件以下

theorem take_some {t : List Entry} {k : Nat} {e : Entry} {rest : List Entry} -- 規則C2.1 の結果の性質
    (h : cacheTake t k = some (e, rest)) :
    t.find? (fun x => x.key == k) = some e /\ rest = t.filter (fun x => x.key != k) := by
  unfold cacheTake at h                                                 -- cacheTake を展開
  split at h                                                            -- find? の結果で場合分け
  { rename_i e' he'                                                     -- 見つかった場合: e' と検索結果 he'
    simp only [Option.some.injEq, Prod.mk.injEq] at h                   -- some (e', ..) = some (e, rest) を成分ごとの等式に分解
    cases h with
    | intro h1 h2 => subst h1; subst h2; exact And.intro he' rfl }      -- e = e' と rest = filter を代入して完了
  { simp at h }                                                         -- 見つからない場合: none = some は矛盾

theorem take_none {t : List Entry} {k : Nat}                            -- 規則C2.2 の結果の性質
    (h : cacheTake t k = none) : forall x, Membership.mem t x -> Ne x.key k := by
  unfold cacheTake at h                                                 -- cacheTake を展開
  split at h                                                            -- find? の結果で場合分け
  { simp at h }                                                         -- 見つかった場合: some = none は矛盾
  { rename_i hnone                                                      -- 見つからない場合: find? = none
    intro x hx hk                                                       -- key == k の要素 x があると仮定
    have := List.find?_eq_none.mp hnone x hx                            -- find? = none なら全要素で述語は false
    simp [hk] at this }                                                 -- k == k は true なので矛盾

-- ===== 3. 1ステップで不変条件が保たれること =====

/-
  [inv_hit の概略] キャッシュヒット時 (規則C2.1 で取り出し、規則C3/C4 で先頭へ戻す) に StateInv が保たれる。
  StdLib の move_front により、移動後のテーブルは元テーブルの並べ替え (Perm) なので件数と key ユニーク性が保たれる。
  先頭の ts = tick + 1 は残り全要素の ts (<= tick) より大きいので降順も保たれる。ヒープは use のみで free しない。
-/
theorem inv_hit (s : State) (h : StateInv s) (e : Entry) (req : Nat)
    (hfind : s.table.find? (fun x => x.key == req) = some e) :          -- 前提: key == req のキャッシュ e が見つかった
    StateInv { heap  := s.heap.use e.ptr,                               -- 結果ヒープ: e.ptr を参照
               table := { e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req), -- 結果テーブル: e を先頭へ
               tick  := s.tick + 1 } := by
  have hlen  := h.1                                                     -- (1) 件数 <= 3
  have hkeys := h.2.1.1                                                 -- (2a) key ユニーク
  have hpair := h.2.1.2.1                                               -- (2b) ts 降順
  have hts   := h.2.1.2.2                                               -- (2c) ts <= tick
  have hfr   := h.2.2.1                                                 -- (3) freed = []
  have hd    := h.2.2.2.1                                               -- (4) dfree = false
  have hu    := h.2.2.2.2                                               -- (5) uaf = false
  have he : Membership.mem s.table e := List.mem_of_find?_eq_some hfind -- e はテーブルの要素
  have hk : e.key = req := by                                           -- e.key = req
    have hf := List.find?_some hfind                                    -- 見つかった要素は検索条件を満たす
    simpa using hf                                                      -- Bool 等価を等号に変換
  have P := move_front Entry.key s.table e req hkeys he hk              -- 先頭移動は並べ替え (Perm)
  have K : (s.table.map Entry.key).Perm (({ e with ts := s.tick + 1 } :: s.table.filter (fun x => x.key != req)).map Entry.key) := by
    simpa using P.map Entry.key                                         -- key 列も並べ替え (ts 変更は key に影響しない)
  unfold StateInv TableInv                                              -- 不変条件を展開
  dsimp only [Heap.use]                                                 -- Heap.use を展開
  refine And.intro ?_ (And.intro (And.intro ?_ (And.intro ?_ ?_)) (And.intro hfr (And.intro hd ?_))) -- ゴールを分割
  { have hpe := P.length_eq                                             -- (1) 並べ替えは長さを保つ
    simp only [List.length_cons] at hpe                                 -- 長さを展開
    simp only [List.length_cons]                                        -- ゴール側も展開
    omega }                                                             -- 件数 <= 3
  { exact K.nodup_iff.mp hkeys }                                        -- (2a) 並べ替えは Nodup を保つ
  { simp only [List.pairwise_cons, List.mem_filter]                     -- (2b) 降順を展開
    refine And.intro ?_ (hpair.filter _)                                -- 残りは filter の部分列なので降順
    intro x hx                                                          -- 先頭が残り全要素より大きいことを示す
    have := hts x hx.1                                                  -- x.ts <= s.tick
    omega }                                                             -- s.tick + 1 > x.ts
  { intro x hx                                                          -- (2c) 全要素の ts <= s.tick + 1
    simp only [List.mem_cons, List.mem_filter] at hx                    -- 先頭か残りかに分解
    rcases hx with rfl | hx                                             -- 場合分け
    { simp }                                                            -- 先頭は ts = s.tick + 1
    { have := hts x hx.1; omega } }                                     -- 残りは ts <= s.tick
  { simp [hu, hfr] }                                                    -- (5) freed = [] なので uaf = false のまま

/-
  [inv_miss の概略] キャッシュミス時 (規則C1.1 で確保、規則C4 で先頭に追加、規則C5 で超過分を削除) に StateInv が保たれる。
  追加直後のテーブルは 4 件以下でテーブル不変条件を満たし、規則C5 の結果はその部分列なので件数 3 以下と不変条件が保たれる。
  ヒープは alloc のみで free しないので freed / dfree / uaf は変化しない (これがリークの原因でもある)。
-/
theorem inv_miss (s : State) (h : StateInv s) (req : Nat)
    (hnone : forall x, Membership.mem s.table x -> Ne x.key req) :      -- 前提: req はテーブルに無い
    StateInv { heap  := { s.heap with blocks := s.heap.blocks ++ [s.heap.nid], nid := s.heap.nid + 1 }, -- 結果ヒープ: alloc 後
               table := cacheEvict ({ key := req, ptr := s.heap.nid, ts := s.tick + 1 } :: s.table), -- 結果テーブル: 追加して削除
               tick  := s.tick + 1 } := by
  have hlen  := h.1                                                     -- (1) 件数 <= 3
  have hkeys := h.2.1.1                                                 -- (2a) key ユニーク
  have hpair := h.2.1.2.1                                               -- (2b) ts 降順
  have hts   := h.2.1.2.2                                               -- (2c) ts <= tick
  have hfr   := h.2.2.1                                                 -- (3) freed = []
  have hd    := h.2.2.2.1                                               -- (4) dfree = false
  have hu    := h.2.2.2.2                                               -- (5) uaf = false
  have hT : TableInv (s.tick + 1) ({ key := req, ptr := s.heap.nid, ts := s.tick + 1 } :: s.table) := by -- 追加直後のテーブル
    refine And.intro ?_ (And.intro ?_ ?_)                               -- (a)(b)(c) に分割
    { simp only [List.map_cons, List.nodup_cons, List.mem_map]          -- (a) 新 key req が既存 key に無いことを示す
      refine And.intro ?_ hkeys                                         -- 残りは既存の hkeys
      intro hex                                                         -- 同じ key の既存要素があると仮定
      cases hex with
      | intro x hxx => exact hnone x hxx.1 hxx.2 }                      -- 前提 hnone と矛盾
    { simp only [List.pairwise_cons]                                    -- (b) 降順を展開
      refine And.intro ?_ hpair                                         -- 残りは既存の hpair
      intro x hx                                                        -- 先頭が既存全要素より大きいことを示す
      have := hts x hx                                                  -- x.ts <= s.tick
      omega }                                                           -- s.tick + 1 > x.ts
    { intro x hx                                                        -- (c) 全要素の ts <= s.tick + 1
      simp only [List.mem_cons] at hx                                   -- 先頭か既存かに分解
      rcases hx with rfl | hx                                           -- 場合分け
      { simp }                                                          -- 先頭は ts = s.tick + 1
      { have := hts x hx; omega } }                                     -- 既存は ts <= s.tick
  unfold StateInv                                                       -- 不変条件を展開
  refine And.intro ?_ (And.intro (tableInv_sublist hT (evict_sub _)) (And.intro hfr (And.intro hd hu))) -- (2)~(5) は既存の事実から
  apply evict_len                                                       -- (1) 規則C5 の後は 3 件以下
  simp only [List.length_cons]                                          -- 追加直後の件数 = 既存 + 1
  omega                                                                 -- 既存 <= 3 より 4 以下

theorem inv_step (s : State) (h : StateInv s) (k : Nat) : StateInv (request s k) := by -- 1ステップで不変条件が保たれる
  unfold request                                                        -- request を展開
  cases hc : cacheTake s.table k with                                   -- 規則C2 の結果で場合分け
  | some r =>                                                           -- ヒット
    cases r with
    | mk e rest =>                                                      -- 取り出したキャッシュ e と残り rest
      have ht := take_some hc                                           -- e の検索結果と rest = filter を得る
      rw [ht.2]                                                         -- rest を filter に書き換え
      exact inv_hit s h e k ht.1                                        -- ヒット用定理を適用
  | none =>                                                             -- ミス
    exact inv_miss s h k (take_none hc)                                 -- ミス用定理を適用

-- ===== 4. 到達可能な全状態での不変条件 =====

inductive Reach : State -> Prop                                         -- 到達可能な状態の帰納的定義
  | init : Reach init                                                   -- 初期状態は到達可能
  | step (s : State) (k : Nat) : Reach s -> Reach (request s k)         -- 到達可能な状態から request した状態も到達可能

theorem reach_inv {s : State} (h : Reach s) : StateInv s := by          -- 到達可能な全状態で StateInv が成立
  induction h with                                                      -- Reach の帰納法
  | init => exact inv_init                                              -- 基底: 初期状態
  | step s k _ ih => exact inv_step s ih k                              -- 帰納: 1ステップ保存

theorem reach_run (ks : List Nat) : Reach (run ks) := by                -- 任意の要求列の実行結果は到達可能
  unfold run                                                            -- run を展開
  suffices H : forall s, Reach s -> Reach (ks.foldl request s) from H init Reach.init -- 一般化した命題に帰着
  induction ks with                                                     -- 要求列の帰納法
  | nil => intro s hs; exact hs                                         -- 空列: そのまま
  | cons k ks ih => intro s hs; exact ih (request s k) (Reach.step s k hs) -- 先頭を処理して残りへ

-- ===== 5. 性質 M1 / M3 / M4 の証明 =====

theorem pairwise_isDesc {t : List Entry} (hp : t.Pairwise (fun a b => a.ts > b.ts)) : -- 命題の降順から isDesc = true
    isDesc t = true := by
  induction t with                                                      -- リストの帰納法
  | nil => rfl                                                          -- 空リスト
  | cons a t ih =>
    cases t with
    | nil => rfl                                                        -- 1要素
    | cons b rest =>                                                    -- a :: b :: rest
      have hp2 := hp.tail                                               -- 残りの降順
      simp only [List.pairwise_cons, List.mem_cons, forall_eq_or_imp] at hp -- a.ts > b.ts を取り出す
      simp [isDesc, hp.1.1, ih hp2]                                     -- 先頭比較と帰納法の仮定

theorem run_M1 (ks : List Nat) : M1 (run ks) = true := by               -- 結論1: M1 (キャッシュテーブル) は常に成立
  have hi := reach_inv (reach_run ks)                                   -- 不変条件を取得
  simp only [M1, Bool.and_eq_true, List.all_eq_true, decide_eq_true_eq, beq_iff_eq] -- M1 を展開
  exact And.intro (And.intro hi.1 (fun e he => count_key Entry.key (run ks).table hi.2.1.1 e he)) (pairwise_isDesc hi.2.1.2.1) -- 件数・key ユニーク・降順

theorem run_M3 (ks : List Nat) : M3 (run ks) = true := by               -- 結論3: M3 (2重解放禁止) は常に成立
  simp [M3, (reach_inv (reach_run ks)).2.2.2.1]                         -- dfree = false

theorem run_M4 (ks : List Nat) : M4 (run ks) = true := by               -- 結論4: M4 (解放後参照禁止) は常に成立
  simp [M4, (reach_inv (reach_run ks)).2.2.2.2]                         -- uaf = false

-- ===== 6. 性質 M2 の反例 (メモリリークバグの検出) =====

theorem M2_counterexample : M2 (run [1, 2, 3, 4]) = false := by decide  -- 4種類の要求で 1件目の ptr が追い出されたまま解放されない

theorem run_not_M2 : Not (forall ks, M2 (run ks) = true) :=             -- 結論2: M2 (メモリリークなし) は成立しない
  fun hall => Bool.false_ne_true (M2_counterexample.symm.trans (hall [1, 2, 3, 4])) -- 反例で false = true を導き矛盾

-- 公理チェック (sorryAx が含まれず標準公理のみであることを確認)
#print axioms run_M1
#print axioms run_not_M2
#print axioms run_M3
#print axioms run_M4
