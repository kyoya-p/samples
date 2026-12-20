---- MODULE BSCard_BS76_CX02 ----
\* AI: [BS76-CX02] 冒険の旗手リベル のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   このカード/ネクサスの効果すべては相手の効果を受けず、魂状態を含むこのネクサスには自分のフィールド/リザーブのコアを好きなだけ置いて《F契約煌臨》できる。
\*   【魂状態】【契約煌臨元】/【ネクサス】［Lv1］『自分のアタックステップ』〔重複不可〕
\*     系統：「旗種」を持つ自分の合体スピリットがアタックしたとき、ボイドからコア1個をその対象に置ける。その後、自分のカウント+1できる。
\*   【契約煌臨元】/【ネクサス】［Lv1］『このスピリット/ネクサスの煌臨/配置時』
\*     自分のカウント+1できる。その後、〔ターンに1回：同名〕自分の手札を好きなだけ破棄できる。
\*     この効果で系統：「旗種」を持つ緑のカードを破棄したとき、この効果で破棄したカード1枚につき、1枚ドローする。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS76-CX02",
  name             |-> "冒険の旗手リベル",
  category         |-> "NEXUS",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"フラッグ", "風契約", "旗種"},
  lvCosts          |-> <<0>>,
  lvBps            |-> <<>>,
  timings          |-> {},
  keywords         |-> {"契約カード"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

LibelNo == CardInfo.cardNo
LibelDrawKey == PIdStr \o ":" \o LibelNo \o ":DEPLOY_DRAW"

HasLibelActive ==
  \/ (\E f \in P.field : f.cardNo = LibelNo)
  \/ (\E f \in ActiveField(P) : \E u \in f.underCards : u.cardNo = LibelNo)

LibelDeployTrigger ==
  { <<"SUMMON", LibelNo, "PENDING:LIBEL_DEPLOY_COUNT">> }

\* 合体スピリット(underCards に brave を含む)で系統「旗種」がアタックしたとき、ボイドからコア+1 & カウント+1 (任意・重複不可)
LibelAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP /\ HasLibelActive
  THEN { <<"ATTACK", a.id, "PENDING_ON:" \o a.id \o ":LIBEL_ATK_BUFF">>
         : a \in { x \in Ready(P) : Hatashu \in x.systems /\ (\E u \in x.underCards : u.kind = "brave") } }
  ELSE {}

Triggers == LibelDeployTrigger \cup LibelAttackTriggers

Pending ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE",
        IF NotUsed(LibelDrawKey) /\ PHandSize > 0 THEN "COUNT_ADD:1;PENDING:LIBEL_DEPLOY_DRAW" ELSE "COUNT_ADD:1">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE",
        IF NotUsed(LibelDrawKey) /\ PHandSize > 0 THEN "PENDING:LIBEL_DEPLOY_DRAW" ELSE "NONE">> }
    : pe \in FieldPendingsOf(LibelNo, "LIBEL_DEPLOY_COUNT")
  })
  \cup
  (UNION {
    IF NotUsed(LibelDrawKey) /\ PHandSize > 0
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE",
             "ONCE:" \o LibelDrawKey \o ";DISCARD_HAND:" \o ToString(h.hidx) \o
             (IF "GREEN" \in h.colors /\ Hatashu \in h.systems THEN ";DRAW:1" ELSE "")>>
           : h \in P.hand }
         \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE {}
    : pe \in FieldPendingsOf(LibelNo, "LIBEL_DEPLOY_DRAW")
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "VOID_CORE:TARGET:1;COUNT_ADD:1">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "VOID_CORE:TARGET:1">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "COUNT_ADD:1">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in { x \in Pendings : x.type = "LIBEL_ATK_BUFF" }
  })
====
