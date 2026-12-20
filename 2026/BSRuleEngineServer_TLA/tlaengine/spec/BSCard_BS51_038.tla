---- MODULE BSCard_BS51_038 ----
\* AI: [BS51-038] 五線獣バッファロースコア のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   自分の緑のスピリットの効果でデッキからオープンされたこのカードは、自分の手札が5枚以下のとき、手札に加えられる。
\*   ［フラッシュ］【音速】『お互いのアタックステップ』
\*     手札にあるこのカードは、召喚コストを、自分のリザーブから支払うか、自分の赤/緑の創界神ネクサスからボイドに支払って召喚できる。
\*   ［Lv1-Lv2］『このスピリットの召喚時』
\*     疲労状態の相手のスピリット1体をデッキの下に戻す。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS51-038",
  name             |-> "五線獣バッファロースコア",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GOD">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<3000, 5000>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"音速"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

OpenToHand == "GREEN_SPIRIT_HAND_LE_5"

BuffaloNo == CardInfo.cardNo
BuffaloTargets == { f \in ActiveField(O) : (f.kind = "spirit" \/ f.tenshin) /\ f.exh }

Choices ==
  IF StepName = "FLASH_TIMING"
  THEN UNION { OnsokuPlays(h, P) : h \in HandOf(BuffaloNo) }
  ELSE {}

Triggers ==
  IF BuffaloTargets # {}
  THEN { <<"SUMMON", BuffaloNo, "PENDING:ON_SUMMON_BOUNCE_BOTTOM">> }
  ELSE {}

Pending ==
  GreenSpiritOpenedToHandPending(BuffaloNo)
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "RETURN_TO_DECK_BOTTOM">> : t \in BuffaloTargets }
    : pe \in FieldPendingsOf(BuffaloNo, "ON_SUMMON_BOUNCE_BOTTOM")
  })
====
