---- MODULE BSCard_BS63_033 ----
\* AI: [BS63-033] 風角獣ウィンディア のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-Lv2］『このスピリットの召喚時』〔ターンに1回：同名〕
\*     ボイドからコア1個を自分のスピリットに置ける。
\*     または、自分の手札が3枚以下のとき、自分のデッキを上から4枚オープンできる。
\*     その中の「ランポ」1枚を手札に加える。残ったカードはデッキの下に戻す。
\*   ［Lv2］『このスピリットのアタック時』自分のカウント5以上のとき、相手のスピリット1体を重疲労させる。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS63-033",
  name             |-> "風角獣ウィンディア",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"碧雷", "遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<2000, 5000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

WindiaNo == CardInfo.cardNo
WindiaSummonKey == PIdStr \o ":" \o WindiaNo \o ":SUMMON"
WindiaOwnSpirits == { f \in ActiveField(P) : f.kind = "spirit" \/ f.tenshin }
WindiaOppSpirits == { f \in ActiveField(O) : f.kind = "spirit" \/ f.tenshin }

WindiaSummonTrigger ==
  IF NotUsed(WindiaSummonKey)
  THEN { <<"SUMMON", WindiaNo, "PENDING:WINDIA_SUMMON">> }
  ELSE {}

WindiaAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION" /\ PCount >= 5 /\ WindiaOppSpirits # {}
  THEN { <<"ATTACK", f.id, "PENDING:WINDIA_ATK_HEAVY">> : f \in { x \in Ready(P) : x.cardNo = WindiaNo /\ Level(x) >= 2 } }
  ELSE {}

Triggers == WindiaSummonTrigger \cup WindiaAttackTriggers

Pending ==
  (UNION {
    IF NotUsed(WindiaSummonKey)
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "ONCE:" \o WindiaSummonKey \o ";VOID_CORE:TARGET:1">> : t \in WindiaOwnSpirits }
         \cup (IF PHandSize <= 3 /\ PDeckSize > 0
               THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "ONCE:" \o WindiaSummonKey \o ";OPEN_TOP:4;PENDING:WINDIA_OPEN_PICK">> }
               ELSE {})
         \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE {}
    : pe \in FieldPendingsOf(WindiaNo, "WINDIA_SUMMON")
  })
  \cup
  (UNION {
    LET hits == { o \in Opened : NameContains(o, "ランポ") }
    IN IF hits # {}
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;RETURN_OPENED">> : o \in hits }
       ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "RETURN_OPENED">> }
    : pe \in FieldPendingsOf(WindiaNo, "WINDIA_OPEN_PICK")
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "HEAVY_EXHAUST">> : t \in WindiaOppSpirits }
    : pe \in FieldPendingsOf(WindiaNo, "WINDIA_ATK_HEAVY")
  })
====
