---- MODULE BSCard_BS51_033 ----
\* AI: [BS51-033] ゴッドシーカー 休音獣チンチラスト のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-Lv2］『このスピリットの召喚/アタック時』ターンに1回、自分のデッキを上から4枚オープンできる。
\*     その中のカード名：「創界神サラスヴァティー」1枚と、系統：「天渡」/「化神」/「神話」を持つ緑のカード1枚を手札に加える。
\*     残ったカードは好きな順番でデッキの下に戻す。
\*   ［Lv2］『自分のターン』自分の緑の効果でデッキからオープンされたカード名に「ブラフマー」を含むカード1枚を手札に加える。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS51-033",
  name             |-> "ゴッドシーカー 休音獣チンチラスト",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN", "GOD">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"遊精"},
  lvCosts          |-> <<1, 3>>,
  lvBps            |-> <<2000, 3000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

ChinchillaNo == CardInfo.cardNo

ChinchillaSummonTrigger ==
  IF PDeckSize > 0
  THEN { <<"SUMMON", ChinchillaNo, "PENDING:CHINCHILLA_OPEN_OPT">> }
  ELSE {}

ChinchillaAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION" /\ PDeckSize > 0
  THEN { <<"ATTACK", f.id, "PENDING:CHINCHILLA_OPEN_OPT">> : f \in { x \in Ready(P) : x.cardNo = ChinchillaNo /\ NotUsed(x.id \o ":OPEN4") } }
  ELSE {}

ChinchillaOpenTopTriggers ==
  IF ActiveIsP
  THEN { <<"OPEN_TOP", "ANY", "PENDING_ON:" \o f.id \o ":OPENED_TO_HAND">> : f \in { x \in FieldOf(ChinchillaNo) : Level(x) >= 2 } }
  ELSE {}

Triggers == ChinchillaSummonTrigger \cup ChinchillaAttackTriggers \cup ChinchillaOpenTopTriggers

ChinchillaMatchA == { o \in Opened : o.name = "創界神サラスヴァティー" }
ChinchillaMatchB == { o \in Opened : "GREEN" \in o.colors /\ (o.systems \cap {"天渡", "化神", "神話"}) # {} }

Pending ==
  (UNION {
    IF PDeckSize > 0 /\ NotUsed(pe.card \o ":OPEN4")
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "ONCE:" \o pe.card \o ":OPEN4;OPEN_TOP:4;PENDING:CHINCHILLA_OPEN_PICK_A">>,
           <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE {}
    : pe \in FieldPendingsOf(ChinchillaNo, "CHINCHILLA_OPEN_OPT")
  })
  \cup
  (UNION {
    IF ChinchillaMatchA # {}
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx),
             IF ChinchillaMatchB # {} THEN "TAKE_OPENED;PENDING:CHINCHILLA_OPEN_PICK_B" ELSE "TAKE_OPENED;RETURN_OPENED">>
           : o \in ChinchillaMatchA }
    ELSE IF ChinchillaMatchB # {}
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;RETURN_OPENED">>
           : o \in ChinchillaMatchB }
    ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "RETURN_OPENED">> }
    : pe \in FieldPendingsOf(ChinchillaNo, "CHINCHILLA_OPEN_PICK_A")
  })
  \cup
  (UNION {
    IF ChinchillaMatchB # {}
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;RETURN_OPENED">>
           : o \in ChinchillaMatchB }
    ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "RETURN_OPENED">> }
    : pe \in FieldPendingsOf(ChinchillaNo, "CHINCHILLA_OPEN_PICK_B")
  })
  \cup
  (UNION {
    IF ActiveIsP /\ OpenedByGreenEffect /\ Level(CardOf(P, pe.card)) >= 2
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED">>
           : o \in { x \in Opened : NameContains(x, "ブラフマー") } }
    ELSE {}
    : pe \in FieldPendingsOf(ChinchillaNo, "OPENED_TO_HAND")
  })
====
