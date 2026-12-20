---- MODULE BSCard_BS77_CP02 ----
\* AI: [BS77-CP02] 天獣神帝ガーヤトリー・フォックス・オーム のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［フラッシュ］《超顕現：「契約神サラスヴァティー」＆スピリット3体以上》『自分のアタックステップ』
\*     〔ターンに1回：同名〕自分のソウルコアを上に置くことで、対象1つにコア+1し、召喚コストすべてを支払ったものとして手札から召喚する。
\*   【界放：2】［Lv1-2-3］『このスピリットの顕現/アタック時』
\*     このターンの間、相手は効果でアタックステップを終了できない。その後、自分の緑の創界神ネクサスのコア2個をこのスピリットに置ける。
\*     そうしたとき、自分の創界神ネクサスの「サラスヴァティー」すべての【転神】をコアをボイドに置いたものとして発揮できる。
\*   ［Lv2-3：フラッシュ］『自分のアタックステップ』
\*     ターンに1回、自分の創界神ネクサスの「サラスヴァティー」1つを回復し、コア+1する。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS77-CP02",
  name             |-> "天獣神帝ガーヤトリー・フォックス・オーム",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 8,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN", "GOD">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"眷属", "締皇", "遊精"},
  lvCosts          |-> <<1, 3, 6>>,
  lvBps            |-> <<8000, 12000, 16000>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"超顕現", "界放"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

OmNo == CardInfo.cardNo
OmChokengenKey == PIdStr \o ":" \o OmNo \o ":CHOKENGEN"
OwnSpiritCount == Cardinality({ f \in ActiveField(P) : f.kind = "spirit" \/ f.tenshin })
OmGreenGws == { f \in ActiveField(P) : Grandwalker \in f.systems /\ "GREEN" \in f.colors /\ f.cores.n >= 1 }
OmSarasvatiGws == { f \in ActiveField(P) : Grandwalker \in f.systems /\ NameContains(f, "サラスヴァティー") }

OmChokengenChoices ==
  IF StepName = "FLASH_TIMING" /\ ActiveIsP /\ OwnSpiritCount >= 3 /\ NotUsed(OmChokengenKey)
  THEN UNION { ChokengenPlays(h, P, "契約神サラスヴァティー", "ONCE:" \o OmChokengenKey) : h \in HandOf(OmNo) }
  ELSE {}

OmFlashRefreshChoices ==
  IF StepName = "FLASH_TIMING" /\ ActiveIsP /\ OmSarasvatiGws # {}
  THEN { <<"CARD_FLASH_EFFECT_OP", f.id, g.id, "ONCE:" \o f.id \o ":FLASH_REFRESH;REFRESH;VOID_CORE:TARGET:1">>
         : f \in { x \in FieldOf(OmNo) : Level(x) >= 2 /\ NotUsed(x.id \o ":FLASH_REFRESH") },
           g \in OmSarasvatiGws }
  ELSE {}

Choices == OmChokengenChoices \cup OmFlashRefreshChoices

OmKengenTrigger ==
  { <<"KENGEN", OmNo, "OPP_NO_END_ATTACK_STEP_TURN;PENDING:OM_KAIHO2">> }

OmAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION"
  THEN { <<"ATTACK", f.id, "OPP_NO_END_ATTACK_STEP_TURN;PENDING:OM_KAIHO2">>
         : f \in { x \in Ready(P) : x.cardNo = OmNo } }
  ELSE {}

Triggers == OmKengenTrigger \cup OmAttackTriggers

OmKaihoSingle(pe) ==
  { <<"CARD_PENDING_EFFECT", pe.card, pe.type, g.id, "GW_CORE_TO_SELF:2;PENDING:OM_TENSHIN_OPT">>
    : g \in { x \in OmGreenGws : x.cores.n >= 2 } }

OmKaihoPair(pe) ==
  UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, p1.id,
        "GW_CORE_FROM:" \o p1.id \o ":1;GW_CORE_FROM:" \o p2.id \o ":1;PENDING:OM_TENSHIN_OPT">>
      : p2 \in { y \in OmGreenGws : p1.pos < y.pos } }
    : p1 \in OmGreenGws
  }

Pending ==
  (UNION {
    LET opts == OmKaihoSingle(pe) \cup OmKaihoPair(pe)
    IN IF opts # {}
       THEN opts \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
       ELSE {}
    : pe \in FieldPendingsOf(OmNo, "OM_KAIHO2")
  })
  \cup
  (UNION {
    LET unTenshin == { g \in OmSarasvatiGws : ~g.tenshin /\ LvOK(g) }
    IN IF unTenshin # {}
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "TENSHIN_FILTER:KIND=NEXUS&SYS=創界神&NAME=サラスヴァティー:3000">>,
              <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
       ELSE {}
    : pe \in FieldPendingsOf(OmNo, "OM_TENSHIN_OPT")
  })
====
