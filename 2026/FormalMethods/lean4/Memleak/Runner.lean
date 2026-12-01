-- 🤖 AI生成: 有界網羅検査・反例探索と CLI エントリポイント(main)
import Memleak.Props

namespace Memleak

-- 到達可能な全ての状態(長さn以下の全要求列)で性質を検査する(Quintのモデル検査に相当する有界・網羅検査)
def seqs (keys : List Nat) : Nat → List (List Nat)
  | 0 => [[]]
  | n + 1 => (seqs keys n).flatMap (fun l => keys.map (fun k => k :: l))

def allSeqs (keys : List Nat) (n : Nat) : List (List Nat) :=
  (List.range (n + 1)).flatMap (fun i => seqs keys i)

-- 性質pが、長さn以下の全要求列で成り立つか
def holds (fix : Bool) (p : State → Bool) (keys : List Nat) (n : Nat) : Bool :=
  (allSeqs keys n).all (fun ks => p (run fix ks))

-- 最初に性質を破る要求列(反例)
def counterexample (fix : Bool) (p : State → Bool) (keys : List Nat) (n : Nat) : Option (List Nat) :=
  (allSeqs keys n).find? (fun ks => !p (run fix ks))

end Memleak

open Memleak

-- ===== 有界の網羅検査(長さ7以下、キー5種。約97,000通り) =====
def main : IO Unit := do
  let keys := [1, 2, 3, 4, 5]
  let depth := 7
  IO.println s!"バグ版 M1: {holds false M1 keys depth}  反例: {counterexample false M1 keys depth}"
  IO.println s!"バグ版 M2: {holds false M2 keys depth}"
  IO.println s!"バグ版 M3: {holds false M3 keys depth}"
  IO.println s!"バグ版 M4: {holds false M4 keys depth}"
  IO.println s!"バグ版 M5: {holds false M5 keys depth}  反例: {counterexample false M5 keys depth}"
  IO.println s!"修正版 M1: {holds true M1 keys depth}"
  IO.println s!"修正版 M2: {holds true M2 keys depth}"
  IO.println s!"修正版 M3: {holds true M3 keys depth}"
  IO.println s!"修正版 M4: {holds true M4 keys depth}"
  IO.println s!"修正版 M5: {holds true M5 keys depth}"
