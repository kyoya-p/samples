---- MODULE BSCard_BS52_020 ----
\* AI: [BS52-020] ヘ音獣リスクレフ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   自分の緑のスピリットの効果でデッキからオープンされたこのカードは、自分の手札が5枚以下のとき、手札に加えられる。
\*   ［フラッシュ］【音速】『お互いのアタックステップ』
\*     手札にあるこのカードは、召喚コストを、自分のリザーブから支払うか、自分の赤/緑の創界神ネクサスからボイドに支払って召喚できる。
\*   ［Lv1-Lv2］このスピリットの色とシンボルは赤としても扱う。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS52-020",
  name             |-> "ヘ音獣リスクレフ",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 1,
  reductionSymbols |-> <<>>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"天渡", "遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<1000, 2000>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"音速"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

TreatAsColors == {"RED"}
OpenToHand == "GREEN_SPIRIT_HAND_LE_5"

RisklefNo == CardInfo.cardNo

Choices ==
  IF StepName = "FLASH_TIMING"
  THEN UNION { OnsokuPlays(h, P) : h \in HandOf(RisklefNo) }
  ELSE {}

Pending ==
  GreenSpiritOpenedToHandPending(RisklefNo)
====
