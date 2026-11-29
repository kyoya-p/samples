---- MODULE BSCard_26RSD03_011 ----
\* AI: [26RSD03-011] 水泡群域 のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『配置時』相手のスピリット1体を指定できる。それを疲労させる。
\*   [Lv2]『自分のメインステップ開始時』疲労状態の系統：「甲魚」を持つ自分のスピリットが2体以上いるなら、
\*   ボイドからコア1個を自分のリザーブに置く。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-011.kt)
CardInfo == [
  cardNo           |-> "26RSD03-011",
  name             |-> "水泡群域",
  category         |-> "NEXUS",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<0, 2>>,
  lvBps            |-> <<>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

BubbleNo == CardInfo.cardNo
ExhaustedKogyo == { s \in P.field : s.kind = "spirit" /\ s.exh /\ Kogyo \in s.systems }

Triggers ==
  IF { o \in O.field : o.kind = "spirit" } # {}
  THEN { <<"SUMMON", BubbleNo, "PENDING:ON_SUMMON_EXHAUST">> }
  ELSE {}

Pending ==
  UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "EXHAUST">> : t \in { o \in O.field : o.kind = "spirit" } }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(BubbleNo, "ON_SUMMON_EXHAUST")
  }

StepStart ==
  IF StepName = "MAIN" /\ ActiveIsP /\ Cardinality(ExhaustedKogyo) >= 2
  THEN { <<"CARD_STEP_START_EFFECT", f.id, "ONCE:" \o f.id \o ":MAIN_START_CORE_BOOST;VOID_CORE:Reserve:1">>
         : f \in { f \in FieldOf(BubbleNo) : Level(f) >= 2 /\ NotUsed(f.id \o ":MAIN_START_CORE_BOOST") } }
  ELSE {}

====
