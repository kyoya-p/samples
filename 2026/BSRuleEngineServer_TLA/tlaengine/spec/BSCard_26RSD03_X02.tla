---- MODULE BSCard_26RSD03_X02 ----
\* AI: [26RSD03-X02] 深巣ダンテクレオ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv2]《真界放》『自分のアタックステップ』【起動：フラッシュ】〔ターン1回〕このスピリット以外の
\*   系統：「甲魚」を持つ自分のスピリット1体を指定する。それを回復させる。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-X02.kt)
CardInfo == [
  cardNo           |-> "26RSD03-X02",
  name             |-> "深巣ダンテクレオ",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 6,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<1, 4>>,
  lvBps            |-> <<6000, 9000>>,
  timings          |-> {},
  keywords         |-> {"継召", "真界放"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

DanteNo == CardInfo.cardNo
DanteCards == FieldOf(DanteNo)
DanteSelf == CHOOSE f \in DanteCards : \A g \in DanteCards : f.pos <= g.pos

Choices ==
  IF StepName = "FLASH_TIMING" /\ ActiveIsP /\ DanteCards # {}
     /\ Level(DanteSelf) >= 2
     /\ NotUsed(DanteSelf.id \o ":SHINKAI_FLASH_RECOVER")
  THEN { <<"CARD_FLASH_EFFECT_OP", DanteSelf.id, t.id, "ONCE:" \o DanteSelf.id \o ":SHINKAI_FLASH_RECOVER;REFRESH">>
         : t \in { f \in P.field : f.id # DanteSelf.id /\ Kogyo \in f.systems /\ f.exh } }
  ELSE {}

====
