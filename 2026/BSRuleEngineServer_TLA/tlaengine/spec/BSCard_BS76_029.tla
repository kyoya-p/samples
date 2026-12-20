---- MODULE BSCard_BS76_029 ----
\* AI: [BS76-029] 動じないヤクルス のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   〔ターンに1回：同名〕相手のブレイヴがない間、このカードを召喚するとき、
\*     魂状態/煌臨元を含む自分の緑のフラッグネクサスがあれば、このカードをコスト3にできる。
\*   ［Lv1-2］『このスピリットの召喚時』自分のデッキを上から5枚オープンできる。
\*     その中の系統：「旗種」を持つ異魔神ブレイヴカード1枚を手札に加える。残ったカードはデッキの下に戻す。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS76-029",
  name             |-> "動じないヤクルス",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 5,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"旗種", "遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<4000, 7000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

YakurusNo == CardInfo.cardNo
YakurusCost3Key == PIdStr \o ":" \o YakurusNo \o ":COST3"
HasOppBrave ==
  \/ (\E f \in ActiveField(O) : f.kind = "brave")
  \/ (\E f \in ActiveField(O) : \E u \in f.underCards : u.kind = "brave")
HasOwnGreenFlagNexus ==
  \/ (\E f \in P.field : f.kind = "nexus" /\ "GREEN" \in f.colors /\ Flag \in f.systems)
  \/ (\E f \in ActiveField(P) : \E u \in f.underCards : u.kind = "nexus" /\ "GREEN" \in u.colors /\ Flag \in u.systems)

Choices ==
  IF StepName \in {"MAIN", "MAIN_2"} /\ ActiveIsP /\ NotUsed(YakurusCost3Key) /\ ~HasOppBrave /\ HasOwnGreenFlagNexus
  THEN UNION { PlaysWithOpFrom("CARD_COST_OVERRIDE_PLAY", [h EXCEPT !.cost = 3], P, Srcs(P), "ONCE:" \o YakurusCost3Key) : h \in HandOf(YakurusNo) }
  ELSE {}

Triggers ==
  IF PDeckSize > 0
  THEN { <<"SUMMON", YakurusNo, "PENDING:YAKURUS_OPEN_OPT">> }
  ELSE {}

Pending ==
  (UNION {
    IF PDeckSize > 0
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "OPEN_TOP:5;PENDING:YAKURUS_OPEN_PICK">>,
           <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE {}
    : pe \in FieldPendingsOf(YakurusNo, "YAKURUS_OPEN_OPT")
  })
  \cup
  (UNION {
    LET hits == { o \in Opened : o.kind = "brave" /\ Hatashu \in o.systems /\ Imajin \in o.systems }
    IN IF hits # {}
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;RETURN_OPENED">> : o \in hits }
       ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "RETURN_OPENED">> }
    : pe \in FieldPendingsOf(YakurusNo, "YAKURUS_OPEN_PICK")
  })
====
