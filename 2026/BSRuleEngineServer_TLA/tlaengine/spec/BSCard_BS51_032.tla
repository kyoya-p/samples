---- MODULE BSCard_BS51_032 ----
\* AI: [BS51-032] 休音獣ピッグレスト のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-Lv2］『このスピリットの召喚時』ボイドからコア1個をこのスピリットに置く。
\*   ［Lv1-Lv2］『自分のメインステップ』このスピリットを疲労させることで、自分のデッキを上から3枚オープンする。
\*     その中の系統：「インディーダ」を持つ赤/緑の創界神ネクサスカード1枚を手札に加える。
\*     残ったカードは好きな順番でデッキの下に戻す。この効果はターンに1回しか使えない。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS51-032",
  name             |-> "休音獣ピッグレスト",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"天渡", "遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<2000, 3000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

PigrestNo == CardInfo.cardNo

Triggers == { <<"SUMMON", PigrestNo, "VOID_CORE:SELF:1">> }

Choices ==
  IF StepName \in {"MAIN", "MAIN_2"} /\ ActiveIsP /\ PDeckSize > 0
  THEN { <<"CARD_MAIN_EFFECT_OP", f.id, "NONE", "ONCE:" \o f.id \o ":MAIN_OPEN3;EXHAUST_SELF;OPEN_TOP:3;PENDING:PIGREST_OPEN_PICK">>
         : f \in { x \in FieldOf(PigrestNo) : LvOK(x) /\ ~x.exh /\ NotUsed(x.id \o ":MAIN_OPEN3") } }
  ELSE {}

Pending ==
  UNION {
    LET hits == { o \in Opened : o.kind = "nexus" /\ Grandwalker \in o.systems /\ Indida \in o.systems /\ (o.colors \cap {"RED", "GREEN"}) # {} }
    IN IF hits # {}
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;RETURN_OPENED">> : o \in hits }
       ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "RETURN_OPENED">> }
    : pe \in FieldPendingsOf(PigrestNo, "PIGREST_OPEN_PICK")
  }
====
