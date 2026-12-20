---- MODULE BSCard_BS27_024 ----
\* AI: [BS27-024] 金殻皇ローゼンベルグ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-Lv2-Lv3］『このスピリットの召喚時』ボイドからコア3個をこのスピリットに置く。
\*   ［Lv2-Lv3］『このスピリットのアタック時』このスピリットをBP+10000する。
\*     【連鎖：条件《赤シンボル》】赤赤：自分はデッキから2枚ドローする。(Q4946: 赤シンボル2つ以上で発揮)
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS27-024",
  name             |-> "金殻皇ローゼンベルグ",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 8,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN", "RED", "RED">>,
  symbols          |-> <<"GREEN", "GREEN">>,
  systems          |-> {"星将", "殻人"},
  lvCosts          |-> <<1, 3, 5>>,
  lvBps            |-> <<7000, 9000, 11000>>,
  timings          |-> {},
  keywords         |-> {"連鎖"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

RosenNo == CardInfo.cardNo

RosenSummonTrigger == { <<"SUMMON", RosenNo, "VOID_CORE:SELF:3">> }

RosenAttackOp ==
  IF FieldSym(P, "RED") >= 2
  THEN "BP_BATTLE:10000;DRAW:2"
  ELSE "BP_BATTLE:10000"

RosenAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, RosenAttackOp>>
         : f \in { x \in Ready(P) : x.cardNo = RosenNo /\ Level(x) >= 2 } }
  ELSE {}

Triggers == RosenSummonTrigger \cup RosenAttackTriggers
====
