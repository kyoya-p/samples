---- MODULE BSCard_26RSD03_004 ----
\* AI: [26RSD03-004] ストラレイ (バニラカード。券面情報のみ TLA+ で定義)。AI 生成。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "26RSD03-004",
  name             |-> "ストラレイ",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"海緑", "甲魚"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<4000, 7000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

====
