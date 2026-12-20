---- MODULE BSCard_BS51_042 ----
\* AI: [BS51-042] ト音獣ジークレフキャット のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-Lv2］『自分のメインステップ』このスピリットを疲労させることで、ボイドからコア2個をこのスピリットに置き、
\*     自分のデッキを上から8枚オープンする。その中の緑の創界神ネクサスカードすべてと、
\*     カード名：「神聖天獣ガーヤトリー・フォックス」1枚を手札に加える。
\*     残ったカードはゲームから除外する。この効果はゲーム中に1回しか使えない。
\*   ［Lv2］系統：「遊精」を持つ自分のスピリットすべては、相手の効果で破壊されたとき、手札に戻る。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS51-042",
  name             |-> "ト音獣ジークレフキャット",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 5,
  reductionSymbols |-> <<"GREEN", "GREEN", "GOD">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"天渡", "遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<4000, 10000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

DestroyReturnHandSystem == "遊精"
DestroyReturnHandMinLv == 2

GclefNo == CardInfo.cardNo
GclefGameKey == "GAME:" \o PIdStr \o ":" \o GclefNo \o ":MAIN_OPEN8"

Choices ==
  IF StepName \in {"MAIN", "MAIN_2"} /\ ActiveIsP /\ NotUsed(GclefGameKey)
  THEN { <<"CARD_MAIN_EFFECT_OP", f.id, "NONE", "ONCE_GAME:" \o GclefGameKey \o ";EXHAUST_SELF;VOID_CORE:SELF:2;OPEN_TOP:8;PENDING:GCLEF_OPEN_PICK">>
         : f \in { x \in FieldOf(GclefNo) : LvOK(x) /\ ~x.exh } }
  ELSE {}

Pending ==
  UNION {
    LET foxes == { o \in Opened : o.name = "神聖天獣ガーヤトリー・フォックス" }
        takeAll == "TAKE_ALL_OPENED:KIND=NEXUS&SYS=創界神&COLOR=GREEN"
    IN IF foxes # {}
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;" \o takeAll \o ";EXILE_OPENED">> : o \in foxes }
       ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", takeAll \o ";EXILE_OPENED">> }
    : pe \in FieldPendingsOf(GclefNo, "GCLEF_OPEN_PICK")
  }
====
