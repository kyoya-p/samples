---- MODULE BSCard_26RSD03_005 ----
\* AI: [26RSD03-005] モラモーラ (バニラカード。券面情報のみ TLA+ で定義)。AI 生成。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "26RSD03-005",
  name             |-> "モラモーラ",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"海緑", "甲魚"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<5000, 8000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

====
