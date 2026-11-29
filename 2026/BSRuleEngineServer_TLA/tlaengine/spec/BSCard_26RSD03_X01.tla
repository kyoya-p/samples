---- MODULE BSCard_26RSD03_X01 ----
\* AI: [26RSD03-X01] 甲手スクィード のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』疲労状態の相手のスピリット1体を指定できる。それを重疲労させる。
\*   [Lv2]『アタック中』〔ターン1回〕バトル終了時、このスピリットを回復できる。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-X01.kt)
CardInfo == [
  cardNo           |-> "26RSD03-X01",
  name             |-> "甲手スクィード",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 5,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"海緑", "甲魚"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<5000, 7000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

SqueedNo == CardInfo.cardNo

SqueedSummonTrigger ==
  IF { o \in O.field : o.exh /\ o.kind = "spirit" } # {}
  THEN { <<"SUMMON", SqueedNo, "PENDING:ON_SUMMON">> }
  ELSE {}

SqueedAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, "BATTLE_END:PENDING:BATTLE_END_REFRESH">>
         : f \in { x \in Ready(P) : x.cardNo = SqueedNo /\ Level(x) >= 2 /\ NotUsed(x.id \o ":BATTLE_END_REFRESH") } }
  ELSE {}

Triggers == SqueedSummonTrigger \cup SqueedAttackTriggers

Pending ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "HEAVY_EXHAUST">> : t \in { o \in O.field : o.exh /\ o.kind = "spirit" } }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(SqueedNo, "ON_SUMMON")
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "ONCE:" \o pe.card \o ":BATTLE_END_REFRESH;REFRESH">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in { x \in FieldPendingsOf(SqueedNo, "BATTLE_END_REFRESH") : CardOf(P, x.card).exh }
  })

====
