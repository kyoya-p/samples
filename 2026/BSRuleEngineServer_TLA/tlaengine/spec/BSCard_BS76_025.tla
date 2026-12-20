---- MODULE BSCard_BS76_025 ----
\* AI: [BS76-025] 森の賑やかしワオーザル のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-2］『このスピリットの召喚/アタック時』ターンに1回、自分のデッキを上から3枚オープンできる。
\*     その中の系統：「旗種」を持つ緑のカード1枚を手札に加えることで、自分のカウント+1する。残ったカードは破棄する。
\*   ［Lv1-2］自分のカウント5以上の間、このスピリットをコスト4にする。
\*   （※《封印中》合体スピリット離脱耐性はブレイヴ/封印未実装のため本仕様の対象外）
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS76-025",
  name             |-> "森の賑やかしワオーザル",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"旗種", "遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<2000, 5000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

FieldCostCountThreshold == 5
FieldCostOverride == 4

WaozaruNo == CardInfo.cardNo

WaozaruSummonTrigger ==
  IF PDeckSize > 0
  THEN { <<"SUMMON", WaozaruNo, "PENDING:WAOZARU_OPEN_OPT">> }
  ELSE {}

WaozaruAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION" /\ PDeckSize > 0
  THEN { <<"ATTACK", f.id, "PENDING:WAOZARU_OPEN_OPT">> : f \in { x \in Ready(P) : x.cardNo = WaozaruNo /\ NotUsed(x.id \o ":OPEN3") } }
  ELSE {}

Triggers == WaozaruSummonTrigger \cup WaozaruAttackTriggers

Pending ==
  (UNION {
    IF PDeckSize > 0 /\ NotUsed(pe.card \o ":OPEN3")
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "ONCE:" \o pe.card \o ":OPEN3;OPEN_TOP:3;PENDING:WAOZARU_OPEN_PICK">>,
           <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE {}
    : pe \in FieldPendingsOf(WaozaruNo, "WAOZARU_OPEN_OPT")
  })
  \cup
  (UNION {
    LET hits == { o \in Opened : "GREEN" \in o.colors /\ Hatashu \in o.systems }
    IN IF hits # {}
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;COUNT_ADD:1;TRASH_OPENED">> : o \in hits }
       ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "TRASH_OPENED">> }
    : pe \in FieldPendingsOf(WaozaruNo, "WAOZARU_OPEN_PICK")
  })
====
