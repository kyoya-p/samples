-- 有界網羅検査・反例探索ランナー (Common.lean + Model*.lean + Props.lean と連結して lean --stdin で実行)

def seqs (keys : List Nat) : Nat → List (List Nat)
  | 0 => [[]]
  | n + 1 => (seqs keys n).flatMap (fun l => keys.map (fun k => k :: l))

def allSeqs (keys : List Nat) (n : Nat) : List (List Nat) :=
  (List.range (n + 1)).flatMap (seqs keys)

-- 性質pが、長さn以下の全要求列で成り立つか
def holds (p : State → Bool) (keys : List Nat) (n : Nat) : Bool :=
  (allSeqs keys n).all (fun ks => p (run ks))

-- 最初に性質を破る要求列(反例)
def counterexample (p : State → Bool) (keys : List Nat) (n : Nat) : Option (List Nat) :=
  (allSeqs keys n).find? (fun ks => !p (run ks))

def props : List (String × (State → Bool)) :=
  [("M1", M1), ("M2", M2), ("M3", M3), ("M4", M4), ("M5", M5), ("M6", M6)]

def report (keys : List Nat) (depth : Nat) : IO Unit := do
  for (name, p) in props do
    let ok := holds p keys depth
    let ce := if ok then "" else s!"  反例: {counterexample p keys depth}"
    IO.println s!"{name}: {ok}{ce}"

-- 長さ7以下、キー5種(約97,000通り)を網羅検査
#eval report [1, 2, 3, 4, 5] 7
