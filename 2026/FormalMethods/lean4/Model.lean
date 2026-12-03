-- 検証対象ロジック (Spec_MemoryLeak.md: メモリリークバグ埋込版)

def CACHE_MAX : Nat := 3                                    -- キャッシュの最大件数

structure Entry where                                       -- 規則C1: キャッシュは key と value へのポインタからなる構造体
  key : Nat                                                 -- 要求キー(整数)
  ptr : Nat                                                 -- value を格納したヒープブロックのポインタID
  ts  : Nat := 0                                            -- 検証用: 最終参照時刻

structure State where                                       -- モデル全体の状態
  heap  : Heap       := {}                                  -- OSヒープ (StdLib.lean の Heap)
  table : List Entry := []                                  -- 規則C3: 新しく作成/参照された順に並ぶキャッシュテーブル
  tick  : Nat        := 0                                   -- 検証用: 論理時刻

def init : State := {}                                      -- 初期状態 (空ヒープ・空テーブル)

def cacheTake (t : List Entry) (k : Nat) : Option (Prod Entry (List Entry)) := -- 規則C2: key 指定でキャッシュを取り出す
  match t.find? (fun e => e.key == k) with                  -- テーブルから key == k のキャッシュを検索
  | some e => some (e, t.filter (fun x => x.key != k))      -- C2.1: 見つかったキャッシュと、それを削除したテーブルを返す
  | none   => none                                          -- C2.2: なければ null を返す

def cacheAdd (t : List Entry) (e : Entry) : List Entry :=   -- 規則C4: キャッシュを追加する
  e :: t                                                    -- 規則C3: 最新のキャッシュは先頭に置く

def cacheEvict (t : List Entry) : List Entry :=             -- 規則C5: 3個より多くなったら末尾のキャッシュを削除
  if t.length > CACHE_MAX then t.dropLast                   -- 末尾をテーブルから外すだけ (※バグ: 末尾の ptr を free していない)
  else t                                                    -- 上限以内ならそのまま

def request (s : State) (req : Nat) : State :=              -- 要求 req を処理して次の状態を返す
  let now := s.tick + 1                                     -- 検証用: 論理時刻を進める
  match cacheTake s.table req with                          -- 規則C2: キャッシュを取り出す
  | some (e, rest) =>                                       -- ヒット: キャッシュ e と、e を除いたテーブル rest
    { heap  := s.heap.use e.ptr,                            -- e の value (ptr) を参照
      table := cacheAdd rest { e with ts := now },          -- 規則C3/C4: 参照したキャッシュを先頭に戻す
      tick  := now }
  | none =>                                                 -- ミス: 新しいキャッシュを作成
    let (h, p) := s.heap.alloc                              -- 規則C1.1: value 用メモリ(16Bytes)を確保 (Heap モデルではサイズを抽象化)
    { heap  := h,                                           -- ※バグ: cacheEvict で外れたキャッシュの ptr が解放されない
      table := cacheEvict (cacheAdd s.table { key := req, ptr := p, ts := now }), -- 規則C4 で先頭に追加し、規則C5 で超過分を削除
      tick  := now }

def run (ks : List Nat) : State := ks.foldl request init    -- 初期状態から要求列 ks を順に処理した最終状態
