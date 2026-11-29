---- MODULE BSCard_26RSD03_006 ----
\* AI: [26RSD03-006] 海幻コエラ＝カンサス のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』このスピリット以外の系統：「甲魚」を持つ自分のスピリット1体を指定できる。ボイドからコア1個をそれに置く。
\*   その後、疲労状態の系統：「甲魚」を持つ自分のスピリットがいるなら、自分のスピリット1体を指定できる。それを回復させる。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-006.kt)
CardInfo == [
  cardNo           |-> "26RSD03-006",
  name             |-> "海幻コエラ＝カンサス",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 5,
  reductionSymbols |-> <<"GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<4000, 6000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

CoelaNo == CardInfo.cardNo

CoelaCoreTargets(cid) == { f \in P.field : f.id # cid /\ f.kind = "spirit" /\ Kogyo \in f.systems }
CoelaRefreshTargets == { f \in P.field : f.kind = "spirit" /\ f.exh }
CoelaHasExhKogyo == { f \in P.field : f.kind = "spirit" /\ f.exh /\ Kogyo \in f.systems } # {}
CoelaStage2Suffix == IF CoelaHasExhKogyo THEN ";PENDING:ON_SUMMON_REFRESH" ELSE ""

Triggers ==
  IF { f \in P.field : f.kind = "spirit" /\ Kogyo \in f.systems } # {}
  THEN { <<"SUMMON", CoelaNo, "PENDING:ON_SUMMON_CORE">> }
  ELSE IF CoelaHasExhKogyo
  THEN { <<"SUMMON", CoelaNo, "PENDING:ON_SUMMON_REFRESH">> }
  ELSE {}

Pending ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "VOID_CORE:TARGET:1" \o CoelaStage2Suffix>> : t \in CoelaCoreTargets(pe.card) }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", IF CoelaHasExhKogyo THEN "PENDING:ON_SUMMON_REFRESH" ELSE "NONE">> }
    : pe \in FieldPendingsOf(CoelaNo, "ON_SUMMON_CORE")
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "REFRESH">> : t \in CoelaRefreshTargets }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(CoelaNo, "ON_SUMMON_REFRESH")
  })

====
