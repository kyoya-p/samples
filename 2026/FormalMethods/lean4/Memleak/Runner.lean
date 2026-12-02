-- 有界網羅検査・反例探索ランナー (ModelBuggy / ModelFixed を個別または比較実行)
import Memleak.ModelBuggy
import Memleak.ModelFixed
import Memleak.Props

namespace Memleak

def seqs (keys : List Nat) : Nat → List (List Nat)
  | 0 => [[]]
  | n + 1 => (seqs keys n).flatMap (fun l => keys.map (· :: l))

def allSeqs (keys : List Nat) (n : Nat) : List (List Nat) :=
  (List.range (n + 1)).flatMap (seqs keys)

-- 性質pが、長さn以下の全要求列で成り立つか
def holds (runFn : List Nat → State) (p : State → Bool) (keys : List Nat) (n : Nat) : Bool :=
  (allSeqs keys n).all (fun ks => p (runFn ks))

-- 最初に性質を破る要求列(反例)
def counterexample (runFn : List Nat → State) (p : State → Bool) (keys : List Nat) (n : Nat) : Option (List Nat) :=
  (allSeqs keys n).find? (fun ks => !p (runFn ks))

def props : List (String × (State → Bool)) :=
  [("M1", M1), ("M2", M2), ("M3", M3), ("M4", M4), ("M5", M5)]

def reportModel (label : String) (runFn : List Nat → State) (keys : List Nat) (depth : Nat) : IO Unit := do
  for (name, p) in props do
    let ok := holds runFn p keys depth
    let ce := if ok then "" else s!"  反例: {counterexample runFn p keys depth}"
    IO.println s!"{label} {name}: {ok}{ce}"

end Memleak

open Memleak

-- 引数: "Buggy" | "Fixed" | 省略時は両方実行 (大文字小文字不問。長さ7以下、キー5種)
def main (args : List String) : IO Unit := do
  let keys := [1, 2, 3, 4, 5]
  let depth := 7
  match args.head?.map String.toLower with
  | some "buggy" => reportModel "バグ版" Buggy.run keys depth
  | some "fixed" => reportModel "修正版" Fixed.run keys depth
  | _ =>
    reportModel "バグ版" Buggy.run keys depth
    reportModel "修正版" Fixed.run keys depth
