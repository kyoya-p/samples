-- 🤖 AI生成: Spec_IoTApp_v9.md (IoTDvM v9 仕様) の Lean 4 モデル。実行: mise exec -- lean IoTApp.lean
-- 結論:
--   V1/V2/V3/V5/V6/V7/V8 は成立。
--   V4 (キャンセルされた要求は送られない) は反例あり: claimQuery → markRunning → 送信 が別々の DB 操作のため、
--   claimQuery の直後のキャンセルが送信を止めない。

-- ===== 1. DBルール (R1, R4, R5: firestore.rules) =====
-- 全コレクションで同一ルールのため、パスは抽象化

inductive Kind where
  | get | list | create | update | delete
  deriving DecidableEq

def DEV_DEADLINE : Nat := 1796083200                        -- R4: timestamp.date(2026, 12, 1) (UNIX 秒)

structure RReq where
  time   : Nat                                              -- request.time
  auth   : Option String                                    -- request.auth.uid (未認証は none)
  kind   : Kind
  upTime : Option Nat                                       -- request.resource.data.upTime (create/update)

def Kind.isWrite : Kind -> Bool
  | .create | .update => true
  | _ => false

-- R1: create/update は upTimeIsNow()。R4: withinDevWindow()。R5: auth は参照しない
def allowedR (r : RReq) : Bool :=
  decide (r.time < DEV_DEADLINE) && (!r.kind.isWrite || r.upTime == some r.time)

-- V1: 許可された create/update では upTime == request.time
theorem V1_upTime (r : RReq) (ha : allowedR r = true) (hw : r.kind.isWrite = true) :
    r.upTime = some r.time := by
  simp [allowedR, hw] at ha
  exact ha.2

-- V2: 2026-12-01 以降は全アクセス拒否
theorem V2_deadline (r : RReq) (h : DEV_DEADLINE <= r.time) : allowedR r = false := by
  simp [allowedR]
  intro hlt
  omega

-- R5: 未認証でも期限内なら読取り可
example : allowedR { time := 1796000000, auth := none, kind := .get, upTime := none } = true := by decide
-- R4: 2026-12-13 (1797120000) は認証済みでも拒否
example : allowedR { time := 1797120000, auth := some "u1", kind := .get, upTime := none } = false := by decide

-- ===== 2. アクション要求の実行 (Q4〜Q7): Device と Front-end のインターリーブ =====
-- 手順は runManagePowerQuery (ConfigCollector.kt) の順。collectDeviceClone は期限確認・送信前チェックなし (ok = true 相当)

inductive QState where
  | requested | running | done
  | other                                                   -- requested 以外への変更 (Q4: state 変更済み = キャンセル)
  deriving DecidableEq

structure QDoc where
  state     : QState
  expiresAt : Nat

inductive Phase where
  | chkExp                                                  -- Q5: finishIfExpired (購読時点の内容で判定)
  | preflight                                               -- Q6: checkPowerTarget
  | claim                                                   -- Q4/Q5: claimQuery (再読取り)
  | markRun                                                 -- Q7: markRunning
  | send                                                    -- 機器へ送信
  | finish                                                  -- Q7: finishQuery
  | stop
  deriving DecidableEq

structure Sys where
  doc       : Option QDoc                                   -- none: 削除済み
  snapExp   : Nat                                           -- 購読時点の expiresAt
  now       : Nat
  phase     : Phase := .chkExp
  sent      : Bool := false                                 -- 検証用: 機器へ送信済み
  cancelled : Bool := false                                 -- 検証用: キャンセル発生

inductive Ev where
  | agent (ok : Bool)                                       -- Device の 1 手順 (ok: 送信前チェック結果)
  | cancelDel                                               -- Front-end: requested の要求を削除 (Q4)
  | cancelState                                             -- requested 以外への state 変更 (Q4)
  | purge                                                   -- Front-end: cleanupOldQueries による削除 (R3, 状態を問わない)
  | tick                                                    -- 時間経過

-- updateDoc: 既存ドキュメントのみ更新 (削除済みなら not-found で更新なし, updateQueryDoc)
def setState (o : Option QDoc) (st : QState) : Option QDoc := o.map (fun d => { d with state := st })

def envStep (s : Sys) : Ev -> Sys
  | .cancelDel =>
    match s.doc with
    | some d => if d.state = .requested then { s with doc := none, cancelled := true } else s
    | none => s
  | .cancelState =>
    match s.doc with
    | some d => if d.state = .requested then { s with doc := setState s.doc .other, cancelled := true } else s
    | none => s
  | .purge => { s with doc := none }
  | .tick => { s with now := s.now + 1 }
  | .agent _ => s

def agentStep (s : Sys) (ok : Bool) : Sys :=
  match s.phase with
  | .chkExp =>                                              -- Q5: 期限切れなら done/expired で終了
    if s.snapExp < s.now then { s with doc := setState s.doc .done, phase := .stop }
    else { s with phase := .preflight }
  | .preflight =>                                           -- Q6: NG なら done/error で終了 (requested のまま判定)
    if ok then { s with phase := .claim } else { s with doc := setState s.doc .done, phase := .stop }
  | .claim =>                                               -- Q4/Q5: 削除済み・state 変更済み・期限切れなら終了
    match s.doc with
    | some d =>
      if d.state = .requested then
        if s.now <= d.expiresAt then { s with phase := .markRun }
        else { s with doc := setState s.doc .done, phase := .stop }
      else { s with phase := .stop }
    | none => { s with phase := .stop }
  | .markRun => { s with doc := setState s.doc .running, phase := .send }  -- Q7: 更新結果は使わない
  | .send => { s with sent := true, phase := .finish }
  | .finish => { s with doc := setState s.doc .done, phase := .stop }
  | .stop => s

def step (s : Sys) : Ev -> Sys
  | .agent ok => agentStep s ok
  | e => envStep s e

def sys0 : Sys := { doc := some { state := .requested, expiresAt := 10 }, snapExp := 10, now := 0 }

-- V4 反例: claimQuery の直後に削除 (Front-end のキャンセル) → 送信される
example : (let s := [.agent true, .agent true, .agent true, .cancelDel, .agent true, .agent true].foldl step sys0
           s.sent && s.cancelled) = true := by decide

-- V4 反例: claimQuery の直後に state 変更 → markRunning で running に上書きされ送信される
example : (let s := [.agent true, .agent true, .agent true, .cancelState, .agent true, .agent true].foldl step sys0
           s.sent && s.cancelled && s.doc.map QDoc.state == some .running) = true := by decide

-- 参考: claimQuery より前のキャンセルは送信されない
example : (let s := [.agent true, .agent true, .cancelDel, .agent true, .agent true, .agent true].foldl step sys0
           s.sent) = false := by decide

-- V5: claimQuery から送信手順へ進むのは、その時点で requested かつ期限内の場合のみ
theorem V5_claim (s : Sys) (ok : Bool) (hp : s.phase = .claim) (hs : (agentStep s ok).phase = .markRun) :
    exists d, s.doc = some d /\ d.state = .requested /\ s.now <= d.expiresAt := by
  obtain ⟨doc, snapExp, now, phase, sent, cancelled⟩ := s
  simp only at hp
  subst hp
  cases doc with
  | none => simp [agentStep] at hs
  | some d =>
    simp only [agentStep] at hs
    split at hs
    { rename_i hreq
      split at hs
      { exact ⟨d, rfl, hreq, by assumption⟩ }
      { simp at hs } }
    { simp at hs }

-- 送信は markRunning の直後のみ
theorem send_after_markRun (s : Sys) (ok : Bool) (hs : (agentStep s ok).phase = .send) : s.phase = .markRun := by
  obtain ⟨doc, snapExp, now, phase, sent, cancelled⟩ := s
  cases phase <;> simp [agentStep] at hs <;> (try split at hs) <;> (try split at hs) <;> (try split at hs) <;> simp_all

-- ===== 3. 要求の購読と逐次実行 (Q2: watchDeviceQueries の handled / busy) =====

structure W where
  latest  : List Nat := []                                  -- 購読結果 (state == requested の要求 ID)
  handled : List Nat := []                                  -- 実行開始済み ID (新しい順)
  busy    : Bool := false                                   -- 実行中

def processNext (w : W) : W :=
  if w.busy then w
  else match w.latest.find? (fun i => !w.handled.contains i) with
    | some i => { w with handled := i :: w.handled, busy := true }
    | none => w

inductive WEv where
  | snap (ids : List Nat)                                   -- スナップショット受信
  | done                                                    -- 実行中の要求が完了

def wstep (w : W) : WEv -> W
  | .snap ids => processNext { w with latest := ids }
  | .done => processNext { w with busy := false }

-- Q2/V3: 新たな実行開始は busy でないときのみ
theorem V3_exclusive (w : W) (h : w.busy = true) : processNext w = w := by
  simp [processNext, h]

theorem processNext_nodup (w : W) (h : w.handled.Nodup) : (processNext w).handled.Nodup := by
  unfold processNext
  split
  { exact h }
  { split
    { rename_i i hi
      have hp := List.find?_some hi
      simp at hp
      simp only [List.nodup_cons]
      exact ⟨by simpa using hp, h⟩ }
    { exact h } }

-- Q2/V3: 各 ID の実行開始は 1 回以下
theorem V3_once (evs : List WEv) : forall w, w.handled.Nodup -> (evs.foldl wstep w).handled.Nodup := by
  induction evs with
  | nil => intro w h; exact h
  | cons e es ih =>
    intro w h
    apply ih
    cases e with
    | snap ids => exact processNext_nodup _ h
    | done => exact processNext_nodup _ h

example : (([.snap [1, 2], .snap [1, 2], .done, .snap [2, 3], .done] : List WEv).foldl wstep {}).handled = [3, 2, 1] := by
  decide

-- ===== 4. 機器監視 (E2, E3, E4: snmp.kt の個別ポーリング) =====

structure HB where
  lastSent  : Option Nat := none                            -- lastMfp (前回書込み値)
  lastWrite : Option Nat := none                            -- lastWriteAtMs (初期値 -∞ は none)
  writes    : List (Prod Nat Nat) := []                     -- 検証用: (時刻, 値) の書込み履歴 (新しい順)

-- E2/E3: lastMfp から変化し、かつ lastWriteAtMs から interval (DEVICE_DB_WRITE_MIN_INTERVAL_MS) 以上経過したときのみ書込み
def poll (iv : Nat) (h : HB) (now v : Nat) : HB :=
  if h.lastSent = some v then h
  else
    let w : HB := { lastSent := some v, lastWrite := some now, writes := (now, v) :: h.writes }
    match h.lastWrite with
    | some t => if t + iv <= now then w else h
    | none => w

def spaced (iv : Nat) : List (Prod Nat Nat) -> Prop
  | a :: b :: rest => b.1 + iv <= a.1 /\ spaced iv (b :: rest)
  | _ => True

def InvHB (iv : Nat) (h : HB) : Prop :=
  spaced iv h.writes /\ h.lastWrite = h.writes.head?.map Prod.fst

-- V6: 無変化では書き込まない
theorem V6_no_change (iv : Nat) (h : HB) (now v : Nat) (hs : h.lastSent = some v) : poll iv h now v = h := by
  simp [poll, hs]

theorem V6_step (iv : Nat) (h : HB) (now v : Nat) (hi : InvHB iv h) : InvHB iv (poll iv h now v) := by
  obtain ⟨hsp, hlw⟩ := hi
  unfold poll
  split
  { exact ⟨hsp, hlw⟩ }
  { cases hw : h.lastWrite with
    | none =>
      rw [hw] at hlw
      cases hws : h.writes with
      | nil => exact ⟨trivial, rfl⟩
      | cons a t => rw [hws] at hlw; simp at hlw
    | some t =>
      simp only
      split
      { rename_i hle
        rw [hw] at hlw
        cases hws : h.writes with
        | nil => rw [hws] at hlw; simp at hlw
        | cons a r =>
          rw [hws] at hlw hsp
          simp at hlw
          refine ⟨?_, rfl⟩
          exact ⟨by rw [← hlw]; exact hle, hsp⟩ }
      { exact ⟨hsp, hlw⟩ } }

-- V6: 書込み間隔は常に interval 以上
theorem V6_spaced (iv : Nat) (ps : List (Prod Nat Nat)) :
    forall h, InvHB iv h -> InvHB iv (ps.foldl (fun h p => poll iv h p.1 p.2) h) := by
  induction ps with
  | nil => intro h hi; exact hi
  | cons p ps ih => intro h hi; exact ih _ (V6_step iv h p.1 p.2 hi)

structure Boot where
  uptime   : Nat
  bootTime : Nat

-- E4: 書込みのたびに bootTime = 書込み時刻 - sysUpTime で再計算 (computeBootTime)
def writeBoot (now up : Nat) : Boot := { uptime := up, bootTime := now - up }

-- V7: 書込み後の bootTime は書込み時点の sysUpTime と整合
theorem V7_boot (now up : Nat) (h : up <= now) : (writeBoot now up).bootTime + up = now := by
  simp [writeBoot]
  omega

-- 例: 間隔 60 で、0 秒・30 秒・70 秒に変化 → 0 秒と 70 秒のみ書込み (30 秒の変化は 70 秒で通知)
example : (([(0, 1), (30, 2), (40, 2), (70, 2)] : List (Prod Nat Nat)).foldl
            (fun h p => poll 60 h p.1 p.2) {}).writes = [(70, 2), (0, 1)] := by decide

-- ===== 5. queries の保持期間 (R3: cleanupOldQueries) =====

def RETENTION : Nat := 86400                                -- 24 時間 (秒)

-- 要求 = (ID, upTime)。upTime が 24 時間より古いものを削除
def cleanup (now : Nat) (qs : List (Prod Nat Nat)) : List (Prod Nat Nat) :=
  qs.filter (fun q => decide (now <= q.2 + RETENTION))

-- V8: cleanupOldQueries 直後、upTime が 24 時間より古い要求は残らない
theorem V8_cleanup (now : Nat) (qs : List (Prod Nat Nat)) :
    forall q, Membership.mem (cleanup now qs) q -> now <= q.2 + RETENTION := by
  intro q hq
  simp [cleanup] at hq
  exact hq.2
