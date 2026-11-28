---- MODULE BSCard_26RSD03_X01 ----
\* AI: [26RSD03-X01] 甲手スクィード のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』疲労状態の相手のスピリット1体を指定できる。それを重疲労させる。
\*   [Lv2]『アタック中』〔ターン1回〕バトル終了時、このスピリットを回復できる。
EXTENDS BSCardCommon

SqueedNo == "26RSD03-X01"

SqueedPendingCard ==
  PendingCard # "NONE" /\ PendingCard \in { f.id : f \in P.field } /\ CardOf(P, PendingCard).cardNo = SqueedNo

SqueedSummonTrigger ==
  IF { o \in O.field : o.exh /\ o.kind = "spirit" } # {}
  THEN { <<"SUMMON", SqueedNo, "PENDING:ON_SUMMON">> }
  ELSE {}

SqueedAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, "BATTLE_END:PENDING:BATTLE_END_REFRESH">>
         : f \in { x \in Ready(P) : x.cardNo = SqueedNo /\ Level(x) >= 2 /\ NotUsed(x.id \o ":BATTLE_END_REFRESH") } }
  ELSE {}

SqueedTriggers == SqueedSummonTrigger \cup SqueedAttackTriggers

SqueedPending ==
  IF SqueedPendingCard /\ PendingType = "ON_SUMMON"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "HEAVY_EXHAUST">> : t \in { o \in O.field : o.exh /\ o.kind = "spirit" } }
       \cup { <<"CARD_PENDING_EFFECT", PendingCard, "NONE", "NONE">> }
  ELSE IF SqueedPendingCard /\ PendingType = "BATTLE_END_REFRESH" /\ CardOf(P, PendingCard).exh
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, PendingCard, "ONCE:" \o PendingCard \o ":BATTLE_END_REFRESH;REFRESH">>,
         <<"CARD_PENDING_EFFECT", PendingCard, "NONE", "NONE">> }
  ELSE {}
====
