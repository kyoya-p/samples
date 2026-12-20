---- MODULE BSCard_BS51_X03 ----
\* AI: [BS51-X03] 神聖天獣ガーヤトリー・フォックス のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   【界放：1】［Lv1-Lv2-Lv3］『このスピリットの召喚時』
\*     ボイドからコア2個ずつを系統：「インディーダ」を持つ自分の創界神ネクサス3つに置く。
\*     その後、自分の緑の創界神ネクサスのコア1個をこのスピリットに置くことで、このターンの間、相手は、バースト効果を発揮できない。
\*   ［Lv2-Lv3］『このスピリットのアタック時』
\*     ボイドからコア1個ずつを、系統：「遊精」を持つ自分のスピリット1体と系統：「インディーダ」を持つ自分の創界神ネクサス1つに置く。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS51-X03",
  name             |-> "神聖天獣ガーヤトリー・フォックス",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 6,
  reductionSymbols |-> <<"GREEN", "GREEN", "GOD">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"化神", "遊精"},
  lvCosts          |-> <<1, 3, 5>>,
  lvBps            |-> <<5000, 10000, 13000>>,
  timings          |-> {},
  keywords         |-> {"界放"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

GayatriNo == CardInfo.cardNo
IndidaGws == { f \in ActiveField(P) : Grandwalker \in f.systems /\ Indida \in f.systems }
GreenGws1 == { f \in ActiveField(P) : Grandwalker \in f.systems /\ "GREEN" \in f.colors /\ f.cores.n >= 1 }
YuseiSpirits == { f \in ActiveField(P) : (f.kind = "spirit" \/ f.tenshin) /\ Yusei \in f.systems }

GayatriSummonTrigger ==
  IF Cardinality(IndidaGws) <= 3
  THEN { <<"SUMMON", GayatriNo, "VOID_CORE_FILTER:KIND=NEXUS&SYS=創界神&SYS=インディーダ:2;PENDING:GAYATRI_KAIHO1">> }
  ELSE { <<"SUMMON", GayatriNo, "PENDING:GAYATRI_CHARGE3">> }

GayatriAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, "PENDING:GAYATRI_ATK_SPIRIT">>
         : f \in { x \in Ready(P) : x.cardNo = GayatriNo /\ Level(x) >= 2 } }
  ELSE {}

Triggers == GayatriSummonTrigger \cup GayatriAttackTriggers

Pending ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE",
        "VOID_CORE_IDS:" \o JoinStrSet({ g.id : g \in S }, ",") \o ":2;PENDING:GAYATRI_KAIHO1">>
      : S \in { X \in SUBSET IndidaGws : Cardinality(X) = 3 } }
    : pe \in FieldPendingsOf(GayatriNo, "GAYATRI_CHARGE3")
  })
  \cup
  (UNION {
    IF GreenGws1 # {}
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, g.id, "GW_CORE_TO_SELF:1;OPP_NO_BURST_TURN">> : g \in GreenGws1 }
         \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE {}
    : pe \in FieldPendingsOf(GayatriNo, "GAYATRI_KAIHO1")
  })
  \cup
  (UNION {
    IF YuseiSpirits # {}
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, sp.id,
             IF IndidaGws # {} THEN "VOID_CORE:TARGET:1;PENDING:GAYATRI_ATK_GW" ELSE "VOID_CORE:TARGET:1">>
           : sp \in YuseiSpirits }
    ELSE IF IndidaGws # {}
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, g.id, "VOID_CORE:TARGET:1">> : g \in IndidaGws }
    ELSE {}
    : pe \in FieldPendingsOf(GayatriNo, "GAYATRI_ATK_SPIRIT")
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, g.id, "VOID_CORE:TARGET:1">> : g \in IndidaGws }
    : pe \in FieldPendingsOf(GayatriNo, "GAYATRI_ATK_GW")
  })
====
