---- MODULE BSCard_26RSD03_009 ----
\* AI: [26RSD03-009] 透笠オリンディアス のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』自分のデッキの上から3枚をオープンする。その中のコスト3以下で系統：「甲魚」を持つカード1枚を召喚/配置できる。残りはデッキの下に戻す。
\*   [Lv2]『ブロック時』相手のスピリット1体を指定できる。それを疲労させる。
EXTENDS BSCardCommon

OlyndNo == "26RSD03-009"

OlyndPendingCard ==
  PendingCard # "NONE" /\ PendingCard \in { f.id : f \in P.field } /\ CardOf(P, PendingCard).cardNo = OlyndNo

OlyndSummonTrigger ==
  IF PDeckSize > 0
  THEN { <<"SUMMON", OlyndNo, "OPEN_TOP:3;PENDING:ON_SUMMON_OPEN">> }
  ELSE {}

OlyndBlockTriggers ==
  IF StepName = "BLOCK_DECLARATION" /\ { o \in O.field : o.kind = "spirit" } # {}
  THEN { <<"BLOCK", f.id, "PENDING:ON_BLOCK_EXHAUST">> : f \in { x \in FieldOf(OlyndNo) : Level(x) >= 2 } }
  ELSE {}

OlyndTriggers == OlyndSummonTrigger \cup OlyndBlockTriggers

OlyndDeployableOpened ==
  { o \in Opened : o.cost <= 3 /\ Kogyo \in o.systems /\ o.kind \in {"spirit", "nexus"} }

OlyndPending ==
  IF OlyndPendingCard /\ PendingType = "ON_SUMMON_OPEN"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, ToString(o.oidx), "DEPLOY_OPENED">> : o \in OlyndDeployableOpened }
       \cup { <<"CARD_PENDING_EFFECT", PendingCard, "NONE", "RETURN_OPENED">> }
  ELSE IF OlyndPendingCard /\ PendingType = "ON_BLOCK_EXHAUST"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "EXHAUST">> : t \in { o \in O.field : o.kind = "spirit" } }
       \cup { <<"CARD_PENDING_EFFECT", PendingCard, "NONE", "NONE">> }
  ELSE {}
====
