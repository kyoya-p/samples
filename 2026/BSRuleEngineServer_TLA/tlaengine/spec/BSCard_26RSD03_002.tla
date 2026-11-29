---- MODULE BSCard_26RSD03_002 ----
\* AI: [26RSD03-002] パッファー のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』ボイドからコア1個を自分のトラッシュに置く。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-002.kt)
CardInfo == [
  cardNo           |-> "26RSD03-002",
  name             |-> "パッファー",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<1, 2>>,
  lvBps            |-> <<2000, 3000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

PufferNo == CardInfo.cardNo

Triggers == { <<"SUMMON", PufferNo, "VOID_CORE:Trash:1">> }
====

