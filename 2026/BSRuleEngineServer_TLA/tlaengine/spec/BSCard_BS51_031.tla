---- MODULE BSCard_BS51_031 ----
\* AI: [BS51-031] 音獣エイトーンラビット のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   自分の緑のスピリットの効果でデッキからオープンされたこのカードは、自分の手札が5枚以下のとき、手札に加えられる。
\*   ［フラッシュ］【音速】『お互いのアタックステップ』
\*     手札にあるこのカードは、召喚コストを、自分のリザーブから支払うか、自分の赤/緑の創界神ネクサスからボイドに支払って召喚できる。
\*   ［Lv1-Lv2-Lv3］『このスピリットの召喚時』
\*     相手のスピリット1体を疲労させる。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS51-031",
  name             |-> "音獣エイトーンラビット",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"天渡", "遊精", "爪鳥"},
  lvCosts          |-> <<1, 3, 4>>,
  lvBps            |-> <<2000, 3000, 4000>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"音速"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

OpenToHand == "GREEN_SPIRIT_HAND_LE_5"

EightOneNo == CardInfo.cardNo
EightOneTargets == { f \in ActiveField(O) : f.kind = "spirit" \/ f.tenshin }

Choices ==
  IF StepName = "FLASH_TIMING"
  THEN UNION { OnsokuPlays(h, P) : h \in HandOf(EightOneNo) }
  ELSE {}

Triggers ==
  IF EightOneTargets # {}
  THEN { <<"SUMMON", EightOneNo, "PENDING:ON_SUMMON_EXHAUST">> }
  ELSE {}

Pending ==
  GreenSpiritOpenedToHandPending(EightOneNo)
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "EXHAUST">> : t \in EightOneTargets }
    : pe \in FieldPendingsOf(EightOneNo, "ON_SUMMON_EXHAUST")
  })
====
