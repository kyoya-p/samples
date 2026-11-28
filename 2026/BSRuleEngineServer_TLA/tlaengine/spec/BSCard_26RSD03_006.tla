---- MODULE BSCard_26RSD03_006 ----
\* AI: [26RSD03-006] 海幻コエラ＝カンサス のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』このスピリット以外の系統：「甲魚」を持つ自分のスピリット1体を指定できる。ボイドからコア1個をそれに置く。
\*   その後、疲労状態の系統：「甲魚」を持つ自分のスピリットがいるなら、自分のスピリット1体を指定できる。それを回復させる。
EXTENDS BSCardCommon

CoelaNo == "26RSD03-006"

CoelaPendingCard ==
  PendingCard # "NONE" /\ PendingCard \in { f.id : f \in P.field } /\ CardOf(P, PendingCard).cardNo = CoelaNo

CoelaCoreTargets == { f \in P.field : f.id # PendingCard /\ f.kind = "spirit" /\ Kogyo \in f.systems }
CoelaRefreshTargets == { f \in P.field : f.kind = "spirit" /\ f.exh }
CoelaHasExhKogyo == { f \in P.field : f.kind = "spirit" /\ f.exh /\ Kogyo \in f.systems } # {}
CoelaStage2Suffix == IF CoelaHasExhKogyo THEN ";PENDING:ON_SUMMON_REFRESH" ELSE ""

CoelaTrigger ==
  IF { f \in P.field : f.kind = "spirit" /\ Kogyo \in f.systems } # {}
  THEN { <<"SUMMON", CoelaNo, "PENDING:ON_SUMMON_CORE">> }
  ELSE IF CoelaHasExhKogyo
  THEN { <<"SUMMON", CoelaNo, "PENDING:ON_SUMMON_REFRESH">> }
  ELSE {}

CoelaPending ==
  IF CoelaPendingCard /\ PendingType = "ON_SUMMON_CORE"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "VOID_CORE:TARGET:1" \o CoelaStage2Suffix>> : t \in CoelaCoreTargets }
       \cup { <<"CARD_PENDING_EFFECT", PendingCard, "NONE", IF CoelaHasExhKogyo THEN "PENDING:ON_SUMMON_REFRESH" ELSE "NONE">> }
  ELSE IF CoelaPendingCard /\ PendingType = "ON_SUMMON_REFRESH"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "REFRESH">> : t \in CoelaRefreshTargets }
       \cup { <<"CARD_PENDING_EFFECT", PendingCard, "NONE", "NONE">> }
  ELSE {}
====
