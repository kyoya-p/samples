-- Spec_MemoryLeak.md キャッシュ共通定義 (OSのHeap機構は StdLib.lean を利用)

def CACHE_MAX := 3

structure Entry where
  key : Nat
  ptr : Nat
  ts  : Nat := 0 -- 検証用: 最終参照時刻

structure State where
  heap  : Heap       := {}
  table : List Entry := []
  tick  : Nat        := 0 -- 検証用: 論理参照時刻

def init : State := {}
