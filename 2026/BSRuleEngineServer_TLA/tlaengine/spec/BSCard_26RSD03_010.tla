---- MODULE BSCard_26RSD03_010 ----
\* AI: [26RSD03-010] 最奥：緑淵深 のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『自分のアタックステップ』アタックしている系統：「甲魚」を持つ自分のスピリットすべてをBP+1000する。
\*   [Lv2]《真界放》【起動：メイン】〔ターン1回〕自分の手札のコスト4以下で系統：「甲魚」を持つカード1枚を相手に見せる。
\*   それをデッキの下に戻す▶1枚ドローする。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-010.kt)
CardInfo == [
  cardNo           |-> "26RSD03-010",
  name             |-> "最奥：緑淵深",
  category         |-> "NEXUS",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<0, 3>>,
  lvBps            |-> <<>>,
  timings          |-> {},
  keywords         |-> {"真界放"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

DeepNo == CardInfo.cardNo
DeepActiveCount == Cardinality({ f \in FieldOf(DeepNo) : LvOK(f) })

Triggers ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP /\ DeepActiveCount > 0
  THEN { <<"ATTACK", f.id, "BP_BATTLE:" \o ToString(DeepActiveCount * 1000)>>
         : f \in { x \in Ready(P) : Kogyo \in x.systems } }
  ELSE {}

DeepSources ==
  { f \in FieldOf(DeepNo) : Level(f) >= 2
                            /\ NotUsed(f.id \o ":MAIN_ACTIVATE")
                            /\ NotUsed(PIdStr \o ":" \o DeepNo \o ":MAIN_ACTIVATE")
                            /\ NotUsed(f.id \o ":Lv2_SHINKAI_MAIN") }

DeepOp(f) ==
  "ONCE:" \o f.id \o ":MAIN_ACTIVATE;ONCE:" \o PIdStr \o ":" \o DeepNo \o ":MAIN_ACTIVATE;ONCE:" \o f.id \o ":Lv2_SHINKAI_MAIN;OPEN_BOTTOM_DRAW"

Choices ==
  IF StepName \in {"MAIN", "MAIN_2"} /\ ActiveIsP
  THEN UNION { { <<"CARD_FIELD_EFFECT", f.id, h.hidx, DeepOp(f)>> : h \in { x \in HandFirst(P) : x.cost <= 4 /\ Kogyo \in x.systems } } : f \in DeepSources }
  ELSE {}

====
