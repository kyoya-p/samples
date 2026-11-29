---- MODULE BSCard_26RSD03_008 ----
\* AI: [26RSD03-008] 重顎ドロゴリアス のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『アタック中』系統：「甲魚」を持つ自分のスピリット1体につき、このスピリットをBP+1000する。
\*   [Lv2]『アタック時』コスト3以下の相手のスピリット1体を指定できる。それを疲労させる。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-008.kt)
CardInfo == [
  cardNo           |-> "26RSD03-008",
  name             |-> "重顎ドロゴリアス",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 5,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<1, 2>>,
  lvBps            |-> <<5000, 6000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

DrogoNo == CardInfo.cardNo
DrogoAllReady == { f \in Ready(P) : f.cardNo = DrogoNo }
DrogoAttackers == { f \in DrogoAllReady : Level(f) >= 2 }
DrogoTargets == { o \in O.field : o.kind = "spirit" /\ o.cost <= 3 }
DrogoActive == StepName = "ATTACK_DECLARATION" /\ DrogoAttackers # {} /\ DrogoTargets # {}
DrogoKogyoCount == Cardinality({ f \in P.field : f.kind = "spirit" /\ Kogyo \in f.systems })

Triggers ==
  IF StepName = "ATTACK_DECLARATION" /\ DrogoKogyoCount > 0
  THEN { <<"ATTACK", f.id, "BP_BATTLE:" \o ToString(DrogoKogyoCount * 1000)>> : f \in DrogoAllReady }
  ELSE {}

Choices ==
  IF DrogoActive
  THEN UNION { { <<"CARD_ATTACK_EFFECT", a.id, t.id, "EXHAUST">> : t \in DrogoTargets }
               \cup { <<"CARD_ATTACK_EFFECT", a.id, "NONE", "NONE">> } : a \in DrogoAttackers }
  ELSE {}

\* 置き換えられる通常のアタック
Replaced == IF DrogoActive THEN { <<"ATTACK", a.id>> : a \in DrogoAttackers } ELSE {}

====
