---- MODULE BSCard_26RSD03_014 ----
\* AI: [26RSD03-014] テンタクルアタック のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   《ソウルマジック：緑》自分の緑シンボルがあればソウルコアだけで使用できる。
\*   [フラッシュ]相手のスピリット1体を指定する。それを重疲労させる。
EXTENDS BSCardCommon

TentacleNo == "26RSD03-014"

TentacleTrigger ==
  IF { f \in O.field : f.kind = "spirit" } # {}
  THEN { <<"MAGIC", TentacleNo, "PENDING:MAGIC_HEAVY_EXHAUST">> }
  ELSE {}

TentacleSoulMagic ==
  IF StepName \in {"MAIN", "MAIN_2", "FLASH_TIMING"} /\ FieldSym(P, "GREEN") >= 1
  THEN UNION {
    { <<"CARD_SOUL_MAGIC", h.hidx, s>> : s \in { x \in Srcs(P) : AvS(P)[x] > 0 } }
    : h \in HandOf(TentacleNo)
  }
  ELSE {}

TentaclePending ==
  IF PendingCardNo = TentacleNo /\ PendingType = "MAGIC_HEAVY_EXHAUST"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "HEAVY_EXHAUST">> : t \in { f \in O.field : f.kind = "spirit" } }
  ELSE {}
====
