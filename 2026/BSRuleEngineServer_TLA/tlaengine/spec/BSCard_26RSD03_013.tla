---- MODULE BSCard_26RSD03_013 ----
\* AI: [26RSD03-013] ボルテクスシェイブ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [フラッシュ]相手のスピリット1体を指定する。それを疲労させる。
EXTENDS BSCardCommon

VortexNo == "26RSD03-013"

VortexTrigger ==
  IF { f \in O.field : f.kind = "spirit" } # {}
  THEN { <<"MAGIC", VortexNo, "PENDING:MAGIC_EXHAUST">> }
  ELSE {}

VortexPending ==
  IF PendingCardNo = VortexNo /\ PendingType = "MAGIC_EXHAUST"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "EXHAUST">> : t \in { f \in O.field : f.kind = "spirit" } }
  ELSE {}
====
