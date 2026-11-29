---- MODULE BSCard_26RSD03_009 ----
\* AI: [26RSD03-009] 透笠オリンディアス のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』自分のデッキの上から3枚をオープンする。その中のコスト3以下で系統：「甲魚」を持つカード1枚を召喚/配置できる。残りはデッキの下に戻す。
\*   [Lv2]『ブロック時』相手のスピリット1体を指定できる。それを疲労させる。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-009.kt)
CardInfo == [
  cardNo           |-> "26RSD03-009",
  name             |-> "透笠オリンディアス",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 6,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<1, 2>>,
  lvBps            |-> <<6000, 7000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

OlyndNo == CardInfo.cardNo

OlyndSummonTrigger ==
  IF PDeckSize > 0
  THEN { <<"SUMMON", OlyndNo, "OPEN_TOP:3;PENDING:ON_SUMMON_OPEN">> }
  ELSE {}

OlyndBlockTriggers ==
  IF StepName = "BLOCK_DECLARATION" /\ { o \in O.field : o.kind = "spirit" } # {}
  THEN { <<"BLOCK", f.id, "PENDING:ON_BLOCK_EXHAUST">> : f \in { x \in FieldOf(OlyndNo) : Level(x) >= 2 } }
  ELSE {}

Triggers == OlyndSummonTrigger \cup OlyndBlockTriggers

OlyndDeployableOpened ==
  { o \in Opened : o.cost <= 3 /\ Kogyo \in o.systems /\ o.kind \in {"spirit", "nexus"} }

Pending ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "DEPLOY_OPENED">> : o \in OlyndDeployableOpened }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "RETURN_OPENED">> }
    : pe \in FieldPendingsOf(OlyndNo, "ON_SUMMON_OPEN")
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "EXHAUST">> : t \in { o \in O.field : o.kind = "spirit" } }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(OlyndNo, "ON_BLOCK_EXHAUST")
  })

====
