---- MODULE BSCard_26RSD03_003 ----
\* AI: [26RSD03-003] ラスヘッド のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』コスト4以下の相手のスピリット1体を指定できる。それを疲労させる。
\*   [Lv2]《真界放》『アタック中』このスピリットをBP+2000する。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-003.kt)
CardInfo == [
  cardNo           |-> "26RSD03-003",
  name             |-> "ラスヘッド",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"海緑", "甲魚"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<3000, 5000>>,
  timings          |-> {},
  keywords         |-> {"真界放"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

RasheadNo == CardInfo.cardNo

RasheadSummonTrigger ==
  IF { o \in O.field : o.kind = "spirit" /\ o.cost <= 4 } # {}
  THEN { <<"SUMMON", RasheadNo, "PENDING:ON_SUMMON_EXHAUST_C4">> }
  ELSE {}

RasheadAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, "BP_BATTLE:2000">> : f \in { x \in Ready(P) : x.cardNo = RasheadNo /\ Level(x) >= 2 } }
  ELSE {}

Triggers == RasheadSummonTrigger \cup RasheadAttackTriggers

Pending ==
  UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "EXHAUST">> : t \in { o \in O.field : o.kind = "spirit" /\ o.cost <= 4 } }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(RasheadNo, "ON_SUMMON_EXHAUST_C4")
  }

====
