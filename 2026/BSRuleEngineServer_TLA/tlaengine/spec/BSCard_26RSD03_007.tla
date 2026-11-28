---- MODULE BSCard_26RSD03_007 ----
\* AI: [26RSD03-007] ガリザロト のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『アタック時』疲労状態の相手のスピリット1体を指定できる。それは疲労状態でもブロックしなければならない。
\*   [Lv2]《真界放》『アタック中』このスピリットをBP+2000する。
EXTENDS BSCardCommon

GariNo == "26RSD03-007"
GariAttackers == { f \in Ready(P) : f.cardNo = GariNo }
GariTargets == { o \in O.field : o.exh /\ LvOK(o) /\ o.kind = "spirit" }
GariActive == StepName = "ATTACK_DECLARATION" /\ GariAttackers # {} /\ GariTargets # {}

GariAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, "BP_BATTLE:2000">> : f \in { x \in GariAttackers : Level(x) >= 2 } }
  ELSE {}

GariChoices ==
  IF GariActive
  THEN UNION { { <<"CARD_ATTACK_EFFECT", a.id, t.id, "FORCE_BLOCK">> : t \in GariTargets }
               \cup { <<"CARD_ATTACK_EFFECT", a.id, "NONE", "NONE">> } : a \in GariAttackers }
  ELSE {}

\* 置き換えられる通常のアタック
GariReplaced == IF GariActive THEN { <<"ATTACK", a.id>> : a \in GariAttackers } ELSE {}
====
