---- MODULE BSCard_26RSD03_011 ----
\* AI: [26RSD03-011] 水泡群域 のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『配置時』相手のスピリット1体を指定できる。それを疲労させる。
\*   [Lv2]『自分のメインステップ開始時』疲労状態の系統：「甲魚」を持つ自分のスピリットが2体以上いるなら、
\*   ボイドからコア1個を自分のリザーブに置く。
EXTENDS BSCardCommon

BubbleNo == "26RSD03-011"
ExhaustedKogyo == { s \in P.field : s.kind = "spirit" /\ s.exh /\ Kogyo \in s.systems }

BubbleTrigger ==
  IF { o \in O.field : o.kind = "spirit" } # {}
  THEN { <<"SUMMON", BubbleNo, "PENDING:ON_SUMMON_EXHAUST">> }
  ELSE {}

BubblePendingCard ==
  PendingCard # "NONE" /\ PendingCard \in { f.id : f \in P.field } /\ CardOf(P, PendingCard).cardNo = BubbleNo

BubblePending ==
  IF BubblePendingCard /\ PendingType = "ON_SUMMON_EXHAUST"
  THEN { <<"CARD_PENDING_EFFECT", PendingCard, t.id, "EXHAUST">> : t \in { o \in O.field : o.kind = "spirit" } }
       \cup { <<"CARD_PENDING_EFFECT", PendingCard, "NONE", "NONE">> }
  ELSE {}

BubbleStepStart ==
  IF StepName = "MAIN" /\ ActiveIsP /\ Cardinality(ExhaustedKogyo) >= 2
  THEN { <<"CARD_STEP_START_EFFECT", f.id, "ONCE:" \o f.id \o ":MAIN_START_CORE_BOOST;VOID_CORE:Reserve:1">>
         : f \in { f \in FieldOf(BubbleNo) : Level(f) >= 2 /\ NotUsed(f.id \o ":MAIN_START_CORE_BOOST") } }
  ELSE {}
====
