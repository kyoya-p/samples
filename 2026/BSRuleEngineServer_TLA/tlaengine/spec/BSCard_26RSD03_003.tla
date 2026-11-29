---- MODULE BSCard_26RSD03_003 ----
\* AI: [26RSD03-003] ラスヘッド のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』コスト4以下の相手のスピリット1体を指定できる。それを疲労させる。
\*   [Lv2]《真界放》『アタック中』このスピリットをBP+2000する。
EXTENDS BSCardCommon

RasheadNo == "26RSD03-003"

RasheadPendingCard ==
  PendingCard # "NONE" /\ PendingCard \in { f.id : f \in P.field } /\ CardOf(P, PendingCard).cardNo = RasheadNo

RasheadSummonTrigger ==
  IF { o \in O.field : o.kind = "spirit" /\ o.cost <= 4 } # {}
  THEN { <<"SUMMON", RasheadNo, "PENDING:ON_SUMMON_EXHAUST_C4">> }
  ELSE {}

RasheadAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, "BP_BATTLE:2000">> : f \in { x \in Ready(P) : x.cardNo = RasheadNo /\ Level(x) >= 2 } }
  ELSE {}

RasheadTriggers == RasheadSummonTrigger \cup RasheadAttackTriggers

RasheadPending ==
  IF RasheadPendingCard /\ PendingType = "ON_SUMMON_EXHAUST_C4"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "EXHAUST">> : t \in { o \in O.field : o.kind = "spirit" /\ o.cost <= 4 } }
       \cup { <<"CARD_PENDING_EFFECT", PendingCard, "NONE", "NONE">> }
  ELSE {}
====
