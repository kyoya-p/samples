-- Spec_MemoryLeak.md 修正版モデル (規則C5で値ptrをfree)

def request (s : State) (req : Nat) : State := -- 現在の状態sと要求キーreqから次の状態を返す遷移関数
  let nextTick := s.tick + 1 -- 検証用: 参照時刻を進める
  match s.table.find? (fun e => e.key == req) with -- テーブル先頭からkey==reqのエントリを検索(戻り値はOption Entry)
  | some e => -- C2.1: キャッシュヒット(該当エントリeが見つかった場合)
    { heap  := s.heap.use e.ptr, -- ptr参照を記録(UAF検査用)
      table := { e with ts := nextTick } :: s.table.filter (fun x => x.key != req), -- 参照時刻を更新してeを先頭へ移動(C3/C4)
      tick  := nextTick } -- 検証用論理時刻を更新
  | none => -- C2.2: キャッシュミス(テーブルにreqが見つからなかった場合)
    let (h, v) := s.heap.alloc -- H1: OSヒープから新ブロックを確保し、更新後のヒープhとブロックID vを受け取る
    let t := { key := req, ptr := v, ts := nextTick } :: s.table -- 新エントリ(key=req, ptr=v)をテーブル先頭(最新位置)に追加(C3/C4)
    if t.length > CACHE_MAX then -- C5: キャッシュ件数が上限(3件)を超えたか判定
      let last := t.getLast (by simp) -- 追加直後でtは非空のため、末尾(最も古いエントリ)を安全に取得
      { heap := h.free last.ptr, table := t.dropLast, tick := nextTick } -- 末尾エントリをテーブルから除き(dropLast)、その値ptrを解放(H2: Heap.free)
    else { heap := h, table := t, tick := nextTick } -- 上限以内のため追い出しは行わず、確保後のヒープhとテーブルtを返す

def run (ks : List Nat) : State := ks.foldl request init -- 初期状態initから要求キー列ksを順にrequestへ適用した最終状態を返す
