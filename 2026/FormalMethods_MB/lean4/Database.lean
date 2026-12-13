-- 🤖 AI生成: Spec_Database.md (Firestore 仕様) の Lean 4 モデル。実行: mise exec -- lean Database.lean
-- 対象: D2〜D8 / 制限値 (ID・階層) / W1〜W7 / O3〜O4 / S2〜S5
-- 対象外: P1〜P4 (セットアップ手順), サイズ・時間制限, O1/O2/O5 (設定・メタデータ), S1 (構文), S6/S7, update()

-- ===== 0. 汎用ライブラリ: 連想リスト (非検証対象) =====

-- キー q の値を検索する
def alookup {K V : Type} [DecidableEq K] (q : K) : List (Prod K V) -> Option V
  | [] => none
  | (k, v) :: t => if k = q then some v else alookup q t

-- キー q の要素をすべて取り除く
def aerase {K V : Type} [DecidableEq K] (q : K) : List (Prod K V) -> List (Prod K V)
  | [] => []
  | (k, v) :: t => if k = q then aerase q t else (k, v) :: aerase q t

-- キー q に値 v を設定する (既存は置換)
def aput {K V : Type} [DecidableEq K] (q : K) (v : V) (l : List (Prod K V)) : List (Prod K V) :=
  (q, v) :: aerase q l

theorem alookup_aerase_ne {K V : Type} [DecidableEq K] (p q : K) (l : List (Prod K V)) (hne : Ne p q) :
    alookup q (aerase p l) = alookup q l := by
  induction l with
  | nil => rfl
  | cons a t ih =>
    obtain ⟨k, v⟩ := a
    by_cases h : k = p
    { subst h; simp [aerase, alookup, hne, ih] }
    { by_cases h2 : k = q
      { subst h2; have hqp : Ne k p := h
        simp [aerase, alookup, hqp] }
      { simp [aerase, alookup, h, h2, ih] } }

theorem alookup_aput_self {K V : Type} [DecidableEq K] (q : K) (v : V) (l : List (Prod K V)) :
    alookup q (aput q v l) = some v := by
  simp [aput, alookup]

theorem aerase_keys_sublist {K V : Type} [DecidableEq K] (q : K) (l : List (Prod K V)) :
    ((aerase q l).map Prod.fst).Sublist (l.map Prod.fst) := by
  induction l with
  | nil => exact List.Sublist.slnil
  | cons a t ih =>
    obtain ⟨k, v⟩ := a
    by_cases h : k = q
    { simp only [aerase, h, ite_true, List.map_cons]; exact ih.cons q }
    { simp only [aerase, h, ite_false, List.map_cons]; exact ih.cons_cons k }

theorem aerase_not_mem {K V : Type} [DecidableEq K] (q : K) (l : List (Prod K V)) :
    Not (Membership.mem ((aerase q l).map Prod.fst) q) := by
  induction l with
  | nil => simp [aerase]
  | cons a t ih =>
    obtain ⟨k, v⟩ := a
    by_cases h : k = q
    { simpa [aerase, h] using ih }
    { simp only [aerase, h, ite_false, List.map_cons, List.mem_cons]
      intro hm
      rcases hm with hm | hm
      { exact h hm.symm }
      { exact ih hm } }

theorem aput_nodup {K V : Type} [DecidableEq K] (q : K) (v : V) (l : List (Prod K V))
    (h : (l.map Prod.fst).Nodup) : ((aput q v l).map Prod.fst).Nodup := by
  simp only [aput, List.map_cons, List.nodup_cons]
  exact And.intro (aerase_not_mem q l) ((aerase_keys_sublist q l).nodup h)

theorem aerase_nodup {K V : Type} [DecidableEq K] (q : K) (l : List (Prod K V))
    (h : (l.map Prod.fst).Nodup) : ((aerase q l).map Prod.fst).Nodup :=
  (aerase_keys_sublist q l).nodup h

-- ===== 1. データモデル (D2〜D8, 制限値) =====

abbrev FsId := String

def ID_MAX_BYTES : Nat := 1500                              -- 制限値: ID / フィールド名は 1,500 bytes 以下
def DEPTH_MAX    : Nat := 100                               -- D3: サブコレクションは 100 階層まで

-- 制限値: `__.*__` に一致する名前は不可
def reservedName (s : String) : Bool :=
  let cs := s.toList
  decide (cs.length >= 4) && [ '_', '_' ].isPrefixOf cs && [ '_', '_' ].isSuffixOf cs

-- 制限値: ドキュメント ID / コレクション ID (1,500 bytes 以下, `/` 不可, `.` `..` 不可, `__.*__` 不可)
def validId (s : FsId) : Bool :=
  let cs := s.toList
  decide ((cs.map Char.utf8Size).sum <= ID_MAX_BYTES) && !cs.contains '/' &&
  !(decide (cs = ['.'])) && !(decide (cs = ['.', '.'])) && !reservedName s

-- 制限値: フィールド名 (1,500 bytes 以下, `__.*__` 不可)
def validField (s : String) : Bool :=
  decide ((s.toList.map Char.utf8Size).sum <= ID_MAX_BYTES) && !reservedName s

-- D2/D3: ドキュメントパス = (コレクションID, ドキュメントID) の組の列。
--        コレクションとドキュメントの交互構造、ドキュメントが必ずコレクションに属することを型で保証
abbrev DocPath := List (Prod FsId FsId)

-- D3: 空でなく、階層は上限以内 (モデルでは組の数で抽象化)、各 ID は妥当
def validPath (p : DocPath) : Bool :=
  !p.isEmpty && decide (p.length <= DEPTH_MAX) && p.all (fun x => validId x.1 && validId x.2)

-- D8: 値の型 (代表型のみ)
inductive Value where
  | null
  | bool (b : Bool)
  | int  (i : Int)
  | str  (s : String)
  | arr  (vs : List Value)
  | map  (fs : List (Prod String Value))
  | ref  (p : DocPath)

def Value.isArr : Value -> Bool
  | .arr _ => true
  | _ => false

def Value.toInt? : Value -> Option Int
  | .int i => some i
  | _ => none

-- D8: 配列の要素に配列は不可 (入れ子のマップ内も含めて検査)
mutual
def Value.ok : Value -> Bool
  | .arr vs => arrOk vs
  | .map fs => mapOk fs
  | _ => true
def arrOk : List Value -> Bool
  | [] => true
  | v :: vs => !v.isArr && v.ok && arrOk vs
def mapOk : List (Prod String Value) -> Bool
  | [] => true
  | (_, v) :: fs => v.ok && mapOk fs
end

-- D7: スキーマレス (フィールド名 → 値 の任意の組)
abbrev Fields := List (Prod String Value)

def validFields (f : Fields) : Bool := f.all (fun x => validField x.1 && x.2.ok)

structure Doc where
  fields : Fields
  ver    : Nat                                              -- 検証用: 最終書込み時刻 (W4 の競合検出用)

-- D4: ドキュメントパス → ドキュメント の連想リスト (パスはキーとして一意)
structure Store where
  docs  : List (Prod DocPath Doc) := []
  clock : Nat := 0                                          -- 検証用: 論理時刻

def Store.get (s : Store) (p : DocPath) : Option Doc := alookup p s.docs

-- D5: コレクション = 親ドキュメントパス parent 直下の ID cid のコレクション
def inColl (parent : DocPath) (cid : FsId) (p : DocPath) : Bool :=
  match p.reverse with
  | x :: rest => decide (x.1 = cid) && decide (rest.reverse = parent)
  | [] => false

def Store.query (s : Store) (parent : DocPath) (cid : FsId) : List (Prod DocPath Doc) :=
  s.docs.filter (fun e => inColl parent cid e.1)

-- D5: コレクションはドキュメントを 1 件以上含むときのみ存在 (明示的な作成・削除はない)
def Store.collExists (s : Store) (parent : DocPath) (cid : FsId) : Bool :=
  !(s.query parent cid).isEmpty

-- ===== 2. 書込み操作 (W1, W2, W5, W7) =====

-- W1: 書込み操作 (update は未モデル化)
inductive Op where
  | set    (p : DocPath) (f : Fields)                       -- W7: 未存在なら作成、存在すれば上書き
  | delete (p : DocPath)                                    -- D6: 指定ドキュメントのみ削除 (未存在は変化なしと仮定)

def Store.apply (s : Store) : Op -> Option Store
  | .set p f =>
    if validPath p && validFields f then
      some { docs := aput p { fields := f, ver := s.clock + 1 } s.docs, clock := s.clock + 1 }
    else none
  | .delete p =>
    if validPath p then some { docs := aerase p s.docs, clock := s.clock + 1 } else none

-- 操作列を順に適用。1 つでも失敗すれば全体が失敗 (none)
def applyAll (s : Store) : List Op -> Option Store
  | [] => some s
  | o :: os => (s.apply o).bind (fun s' => applyAll s' os)

-- W2/W5: バッチ書込み。失敗時は状態不変 (再試行なし)
def Store.commit (s : Store) (ops : List Op) : Store := (applyAll s ops).getD s

-- ===== 3. トランザクション (W1, W3, W4, W6) =====

inductive Step where
  | read  (p : DocPath)
  | write (o : Op)

abbrev Tx := List Step

def Step.isWrite : Step -> Bool
  | .write _ => true
  | .read _ => false

-- W3: 読取りはすべて書込みより前
def readsFirst : Tx -> Bool
  | [] => true
  | .read _ :: t => readsFirst t
  | .write _ :: t => t.all Step.isWrite

def Tx.reads (tx : Tx) : List DocPath :=
  tx.filterMap (fun st => match st with | .read p => some p | .write _ => none)

def Tx.writes (tx : Tx) : List Op :=
  tx.filterMap (fun st => match st with | .write o => some o | .read _ => none)

-- W4: 読取り時点 snap からコミット時点 cur までに、読んだドキュメントが変更されていない
def unchanged (snap cur : Store) (ps : List DocPath) : Bool :=
  ps.all (fun p => (snap.get p).map Doc.ver == (cur.get p).map Doc.ver)

inductive TxResult where
  | ok (s : Store)
  | fail
  | retry

-- 1 回の試行。snap: 読取り時点の状態, cur: コミット時点の状態
def txAttempt (online : Bool) (snap cur : Store) (tx : Tx) : TxResult :=
  if !online then .fail                                     -- W6: オフラインでは失敗
  else if !readsFirst tx then .fail                         -- W3: 書込み後の読取りは失敗
  else if !unchanged snap cur tx.reads then .retry          -- W4: 競合時は再実行
  else match applyAll cur tx.writes with                    -- W2: アトミックに適用
    | some s => .ok s
    | none => .fail

-- W4: 最大 n 回の試行。fn: トランザクション関数 (読取り時点の状態から Tx を生成, 複数回実行されうる)
--     other k s: 試行中に他クライアントが加える変更
def runTx (online : Bool) (fn : Store -> Tx) (other : Nat -> Store -> Store) : Nat -> Store -> Option Store
  | 0, _ => none
  | n + 1, s =>
    let cur := other n s
    match txAttempt online s cur (fn s) with
    | .ok s' => some s'
    | .fail => none
    | .retry => runTx online fn other n cur

-- ===== 4. オフライン (O3, O4, W6) =====

structure Client where
  cache   : Store := {}                                     -- ローカルキャッシュ
  pending : List Op := []                                   -- O3: 未送信の書込みキュー
  online  : Bool := false

-- W6: バッチ書込みはオフラインでも実行 (キャッシュへ反映し、キューへ追加)
def Client.batch (c : Client) (ops : List Op) : Option Client :=
  (applyAll c.cache ops).map (fun s => { c with cache := s, pending := c.pending ++ ops })

-- O3: 再接続時にキューを順に送信
def Client.sync (c : Client) (server : Store) : Option Store := applyAll server c.pending

inductive GetResult where
  | ok (d : Doc)
  | error

-- O4: オフライン読取り。キャッシュにない単一ドキュメントはエラー、クエリはキャッシュ内のみ
def Client.getOffline (c : Client) (p : DocPath) : GetResult :=
  match c.cache.get p with
  | some d => .ok d
  | none => .error

def Client.queryOffline (c : Client) (parent : DocPath) (cid : FsId) : List (Prod DocPath Doc) :=
  c.cache.query parent cid

-- ===== 5. セキュリティルール (S2〜S5) =====

-- S2: read = get + list, write = create + update + delete
inductive Kind where
  | get | list | create | update | delete
  deriving DecidableEq

def READ  : List Kind := [.get, .list]
def WRITE : List Kind := [.create, .update, .delete]

structure Req where
  uid  : Option FsId                                          -- request.auth.uid (未認証は none)
  path : List FsId                                            -- /databases/{database}/documents 以下のパス
  kind : Kind

-- match のパスパターン: 固定 / {x} / {x=**} (rules_version 2, 末尾のみ)
inductive Seg where
  | lit (s : FsId)
  | var
  | rest

def matchPat : List Seg -> List FsId -> Bool
  | [], [] => true
  | [.rest], _ => true                                      -- S5: {x=**} は 0 階層以上に一致
  | .lit s :: ps, x :: xs => decide (s = x) && matchPat ps xs
  | .var :: ps, _ :: xs => matchPat ps xs
  | _, _ => false

structure Rule where
  pat  : List Seg
  ops  : List Kind
  cond : Req -> Bool

-- S3/S4: 一致する allow のいずれかが真なら許可。なければ拒否
def allowed (rules : List Rule) (r : Req) : Bool :=
  rules.any (fun ru => matchPat ru.pat r.path && ru.ops.contains r.kind && ru.cond r)

-- S3: 要求中のいずれかのパスが拒否されれば要求全体が失敗
def allowedAll (rules : List Rule) (rs : List Req) : Bool := rs.all (allowed rules)

def flatPath (p : DocPath) : List FsId := p.flatMap (fun x => [x.1, x.2])

-- ===== 6. 検証: データモデル =====

-- D4: ドキュメントパスは一意
def keysUniq (s : Store) : Prop := (s.docs.map Prod.fst).Nodup

theorem D4_apply (s s' : Store) (o : Op) (h : keysUniq s) (ha : s.apply o = some s') : keysUniq s' := by
  cases o with
  | set p f =>
    simp only [Store.apply] at ha
    split at ha
    { cases ha; exact aput_nodup _ _ _ h }
    { cases ha }
  | delete p =>
    simp only [Store.apply] at ha
    split at ha
    { cases ha; exact aerase_nodup _ _ h }
    { cases ha }

theorem D4_applyAll (ops : List Op) : forall (s s' : Store),
    keysUniq s -> applyAll s ops = some s' -> keysUniq s' := by
  induction ops with
  | nil => intro s s' h ha; simp [applyAll] at ha; subst ha; exact h
  | cons o os ih =>
    intro s s' h ha
    simp only [applyAll] at ha
    cases hs : s.apply o with
    | none => simp [hs] at ha
    | some t => simp [hs] at ha; exact ih t s' (D4_apply s t o h hs) ha

-- D5: ドキュメント書込みでコレクションが暗黙作成される
theorem D5_implicit_create (s s' : Store) (parent : DocPath) (cid did : FsId) (f : Fields)
    (h : s.apply (.set (parent ++ [(cid, did)]) f) = some s') : s'.collExists parent cid = true := by
  simp only [Store.apply] at h
  split at h
  { cases h
    simp [Store.collExists, Store.query, aput, inColl] }
  { cases h }

-- D6: ドキュメント削除はサブコレクションのドキュメントに影響しない
theorem D6_delete_keeps_sub (s s' : Store) (p : DocPath) (c d : FsId)
    (h : s.apply (.delete p) = some s') : s'.get (p ++ [(c, d)]) = s.get (p ++ [(c, d)]) := by
  simp only [Store.apply] at h
  split at h
  { cases h
    have hne : Ne p (p ++ [(c, d)]) := by
      intro e
      have := congrArg List.length e
      simp at this
    exact alookup_aerase_ne _ _ _ hne }
  { cases h }

-- ===== 7. 検証: 書込み操作 =====

theorem applyAll_append (a b : List Op) : forall (s : Store),
    applyAll s (a ++ b) = (applyAll s a).bind (fun t => applyAll t b) := by
  induction a with
  | nil => intro s; simp [applyAll]
  | cons o os ih =>
    intro s
    simp only [List.cons_append, applyAll]
    cases s.apply o <;> simp [ih]

-- W2: バッチは全適用か状態不変のいずれか
theorem W2_atomic (s : Store) (ops : List Op) :
    s.commit ops = s \/ applyAll s ops = some (s.commit ops) := by
  cases h : applyAll s ops <;> simp [Store.commit, h]

-- W2: 途中の 1 操作が失敗すれば、それ以前の成功分も含め全体が失敗 (部分適用なし)
theorem W2_no_partial (s t : Store) (pre post : List Op) (o : Op)
    (hpre : applyAll s pre = some t) (hfail : t.apply o = none) :
    applyAll s (pre ++ o :: post) = none := by
  rw [applyAll_append, hpre]
  simp [applyAll, hfail]

-- W7: set 後は指定内容のドキュメントが存在 (作成・上書き)
theorem W7_set (s s' : Store) (p : DocPath) (f : Fields)
    (h : s.apply (.set p f) = some s') : (s'.get p).map Doc.fields = some f := by
  simp only [Store.apply] at h
  split at h
  { cases h; simp [Store.get, alookup_aput_self] }
  { cases h }

-- W3: 書込み後に読取りがあるトランザクションは失敗
theorem W3_write_then_read (on : Bool) (snap cur : Store) (tx : Tx)
    (h : readsFirst tx = false) : txAttempt on snap cur tx = .fail := by
  unfold txAttempt
  cases on <;> simp [h]

-- W4: コミットされたトランザクションの読取り内容は、コミット時点でも変更されていない
theorem W4_consistent (on : Bool) (snap cur s' : Store) (tx : Tx)
    (h : txAttempt on snap cur tx = .ok s') :
    unchanged snap cur tx.reads = true /\ applyAll cur tx.writes = some s' := by
  unfold txAttempt at h
  cases on <;> simp at h
  cases hr : readsFirst tx <;> simp [hr] at h
  cases hu : unchanged snap cur tx.reads <;> simp [hu] at h
  cases ha : applyAll cur tx.writes <;> simp [ha] at h
  subst h
  exact And.intro rfl rfl

-- W4: 再実行は有限回 (試行回数 0 では成功しない)
theorem W4_finite (on : Bool) (fn : Store -> Tx) (other : Nat -> Store -> Store) (s : Store) :
    runTx on fn other 0 s = none := rfl

-- W6: オフラインのトランザクションは必ず失敗
theorem W6_tx_offline (fn : Store -> Tx) (other : Nat -> Store -> Store) (n : Nat) :
    forall s, runTx false fn other n s = none := by
  induction n with
  | zero => intro s; rfl
  | succ n ih => intro s; simp [runTx, txAttempt]

-- W6: オフラインでもバッチ書込みは実行される
theorem W6_batch_offline (c : Client) (ops : List Op) (s : Store)
    (h : applyAll c.cache ops = some s) :
    c.batch ops = some { c with cache := s, pending := c.pending ++ ops } := by
  simp [Client.batch, h]

-- O3: 同一ドキュメントへの複数変更は後勝ち (最後の set が残る)
theorem O3_last_write_wins (s s' : Store) (ops : List Op) (p : DocPath) (f : Fields)
    (h : applyAll s (ops ++ [.set p f]) = some s') : (s'.get p).map Doc.fields = some f := by
  rw [applyAll_append] at h
  cases ht : applyAll s ops with
  | none => simp [ht] at h
  | some t =>
    simp only [ht, Option.bind_some, applyAll] at h
    cases hs : t.apply (.set p f) with
    | none => simp [hs] at h
    | some u => simp [hs] at h; subst h; exact W7_set t u p f hs

-- O4: キャッシュが空なら単一取得はエラー、クエリは空結果
theorem O4_empty_cache (c : Client) (p : DocPath) (parent : DocPath) (cid : FsId)
    (h : c.cache.docs = []) :
    c.getOffline p = .error /\ c.queryOffline parent cid = [] := by
  simp [Client.getOffline, Client.queryOffline, Store.get, Store.query, h, alookup]

-- ===== 8. 検証: セキュリティルール =====

-- S3: ルールがなければすべて拒否
theorem S3_default_deny (r : Req) : allowed [] r = false := rfl

-- S3: 要求中の 1 つでも拒否されれば全体が拒否
theorem S3_one_denied (rules : List Rule) (rs : List Req) (r : Req)
    (hm : Membership.mem rs r) (hd : allowed rules r = false) : allowedAll rules rs = false := by
  simp only [allowedAll, List.all_eq_false]
  exact Exists.intro r (And.intro hm (by simp [hd]))

-- S4: ルールを追加しても既存の許可は取り消されない (いずれかが真なら許可)
theorem S4_any (rs1 rs2 : List Rule) (r : Req) :
    allowed (rs1 ++ rs2) r = (allowed rs1 r || allowed rs2 r) := by
  simp [allowed, List.any_append]

-- S5: {x=**} を含まないパターンは、同じ階層数のパスにのみ一致 (サブコレクションに及ばない)
def noRest (ps : List Seg) : Bool := ps.all (fun s => match s with | .rest => false | _ => true)

theorem S5_exact_depth (ps : List Seg) : forall (xs : List FsId),
    noRest ps = true -> matchPat ps xs = true -> xs.length = ps.length := by
  induction ps with
  | nil => intro xs _ hm; cases xs <;> simp_all [matchPat]
  | cons s ps ih =>
    intro xs hn hm
    simp only [noRest, List.all_cons, Bool.and_eq_true] at hn
    cases s with
    | rest => simp at hn
    | lit a =>
      cases xs with
      | nil => simp [matchPat] at hm
      | cons x xs =>
        simp only [matchPat, Bool.and_eq_true] at hm
        simp [ih xs hn.2 hm.2]
    | var =>
      cases xs with
      | nil => simp [matchPat] at hm
      | cons x xs =>
        simp only [matchPat] at hm
        simp [ih xs hn.2 hm]

-- ===== 9. 検証: 具体例 =====

def pUser : DocPath := [("users", "u1")]
def pPost : DocPath := [("users", "u1"), ("posts", "p1")]
def fN (n : Int) : Fields := [("n", .int n)]

def nOf (s : Store) (p : DocPath) : Option Int :=
  (s.get p).bind (fun d => (alookup "n" d.fields).bind Value.toInt?)

-- 制限値: ID の妥当性
example : validId "u1" = true := by decide
example : validId "a/b" = false := by decide
example : validId ".." = false := by decide
example : validId "__x__" = false := by decide
example : validId "__" = true := by decide

-- D8: 配列の中に配列は不可
example : (Value.arr [.int 1, .int 2]).ok = true := by decide
example : (Value.arr [.arr []]).ok = false := by decide
example : (Value.map [("a", .arr [.arr []])]).ok = false := by decide

-- D5/D6: 親ドキュメントを削除してもサブコレクションのドキュメントは残る
def sD6 : Store := ({} : Store).commit [.set pUser (fN 1), .set pPost (fN 2), .delete pUser]
example : nOf sD6 pUser = none := by decide
example : nOf sD6 pPost = some 2 := by decide
example : sD6.collExists [] "users" = false := by decide           -- D5: users 直下のドキュメントが 0 件
example : sD6.collExists pUser "posts" = true := by decide

-- W2: 不正な操作を含むバッチは全体が未適用
def sW2 : Store := ({} : Store).commit [.set pUser (fN 1), .set [("a/b", "x")] (fN 9)]
example : nOf sW2 pUser = none := by decide

-- W3: 書込み → 読取りの順は失敗
example : (match txAttempt true {} {} [.write (.set pUser (fN 1)), .read pUser] with
           | .fail => true | _ => false) = true := by decide

-- W4: 1 回目の試行中に他クライアントが書き込むと再実行され、2 回目で成功 (関数は 2 回実行)
def incr : Store -> Tx := fun s => [.read pUser, .write (.set pUser (fN ((nOf s pUser).getD 0 + 1)))]
def other1 : Nat -> Store -> Store := fun k s => if k = 1 then s.commit [.set pUser (fN 10)] else s
example : ((runTx true incr other1 2 {}).map (fun s => nOf s pUser)) = some (some 11) := by decide
example : (runTx true incr (fun _ s => s.commit [.set pUser (fN 10)]) 3 {}).isNone = true := by decide  -- 毎回競合すると上限回数で失敗

-- O3: オフラインで 2 回書込み → 再接続後は後勝ち
def cO3 : Option Client := (({} : Client).batch [.set pUser (fN 1)]).bind (fun c => c.batch [.set pUser (fN 2)])
example : ((cO3.bind (fun c => c.sync {})).map (fun s => nOf s pUser)) = some (some 2) := by decide

-- S2/S3/S5: 本人のみ users/{uid} を read 可。サブコレクション posts には及ばない
def rules1 : List Rule :=
  [{ pat := [.lit "users", .var], ops := READ, cond := fun r => r.uid == r.path[1]? }]
example : allowed rules1 { uid := some "u1", path := flatPath pUser, kind := .get } = true := by decide
example : allowed rules1 { uid := some "u1", path := flatPath pUser, kind := .list } = true := by decide
example : allowed rules1 { uid := some "u2", path := flatPath pUser, kind := .get } = false := by decide
example : allowed rules1 { uid := some "u1", path := flatPath pUser, kind := .create } = false := by decide
example : allowed rules1 { uid := some "u1", path := flatPath pPost, kind := .get } = false := by decide

-- S5: {x=**} を使えばサブコレクションにも一致
def rules2 : List Rule :=
  [{ pat := [.lit "users", .rest], ops := READ, cond := fun r => r.uid.isSome }]
example : allowed rules2 { uid := some "u1", path := flatPath pPost, kind := .get } = true := by decide
example : allowed rules2 { uid := none, path := flatPath pPost, kind := .get } = false := by decide
