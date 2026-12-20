---- MODULE BSCard_BS51_X10 ----
\* AI: [BS51-X10] 創界神サラスヴァティー のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   《神託》〔遊精/天渡/化神＆コスト3以上〕〔緑＆剣刃/神装＆ブレイヴ〕
\*     ◆対象の自分のスピリット/ブレイヴを召喚/煌臨したとき、ボイドからコア1個をこのネクサスに置ける。
\*     ◆このネクサスを配置したとき、同じカード名の自分の創界神ネクサスがなければ、自分のデッキの上から3枚をトラッシュに置ける。
\*       その中の対象カード1枚につき、ボイドからコア1個をこのネクサスに置く。
\*   ［Lv1-Lv2］このネクサスの色は赤としても扱い、シンボルは緑としても扱う。
\*   【転神：2】［Lv1-Lv2］『自分のアタックステップ開始時』
\*     〔このネクサスのコア2個をボイドに置く〕このターンの間、このネクサスは、Lv1/Lv2BPが3000のスピリットとしても扱い、創界神ネクサス以外では破壊されない。
\*   【神域】［Lv2］『自分のアタックステップ』
\*     バトル終了時、このネクサスのコア3個をボイドに置くことで、このネクサスか、系統：「遊精」を持つ自分のスピリット1体を回復させる。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS51-X10",
  name             |-> "創界神サラスヴァティー",
  category         |-> "NEXUS",
  colors           |-> {"GREEN"},
  cost             |-> 2,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"創界神", "インディーダ"},
  lvCosts          |-> <<0, 3>>,
  lvBps            |-> <<>>,
  timings          |-> {},
  keywords         |-> {"転神", "神域"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

\* Q23053: フィールドでは赤/緑扱い、シンボルは緑/神。手札・トラッシュでは緑1色 (Q23054)
TreatAsColors == {"RED"}

OldSaraNo == CardInfo.cardNo
OldSaraFilterExpr == "KIND=SPIRIT&SYS=遊精/天渡/化神&COST_GE=3|KIND=BRAVE&COLOR=GREEN&SYS=剣刃/神装"

IsOldSaraShintakuTarget(c) ==
  \/ (c.kind = "spirit" /\ c.cost >= 3 /\ (c.systems \cap {Yusei, "天渡", Keshin}) # {})
  \/ (c.kind = "brave" /\ "GREEN" \in c.colors /\ (c.systems \cap {"剣刃", "神装"}) # {})

OldSaraSelfDeployTrigger ==
  IF PDeckSize > 0 /\ FieldOf(OldSaraNo) = {}
  THEN { <<"SUMMON", OldSaraNo, "PENDING:OLD_SARA_SHINTAKU_DEPLOY">> }
  ELSE {}

OldSaraChargeCandidateNos ==
  { c.cardNo : c \in { x \in (HandFirst(P) \cup Opened) : IsOldSaraShintakuTarget(x) } }

OldSaraOtherChargeTriggers ==
  IF FieldOf(OldSaraNo) # {}
  THEN UNION { { <<"SUMMON", no, "PENDING_ON:" \o f.id \o ":OLD_SARA_SHINTAKU_CHARGE">> : f \in FieldOf(OldSaraNo) }
               : no \in OldSaraChargeCandidateNos }
  ELSE {}

\* 【神域】Lv2: バトル終了時、このネクサスのコア3個をボイドに置くことで、このネクサスか系統：「遊精」スピリット1体を回復
OldSaraLv2Charged == { f \in FieldOf(OldSaraNo) : Level(f) >= 2 /\ f.cores.n >= 3 }
OldSaraShinikiTriggers ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP /\ OldSaraLv2Charged # {}
  THEN UNION {
    { <<"ATTACK", a.id, "BATTLE_END:PENDING_ON:" \o g.id \o ":OLD_SARA_SHINIKI">> : g \in OldSaraLv2Charged }
    : a \in Ready(P)
  }
  ELSE {}

\* 【転神：2】自分のアタックステップ中 (開始時相当)、コア2個をボイドに置いてこのターン BP3000 スピリット扱い
OldSaraTenshinChoices ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP
  THEN { <<"CARD_FLASH_EFFECT_OP", f.id, "NONE", "CORE_TO_VOID:SELF:2;TENSHIN:3000">>
         : f \in { x \in FieldOf(OldSaraNo) : LvOK(x) /\ ~x.tenshin /\ x.cores.n >= 2 } }
  ELSE {}

Choices == OldSaraTenshinChoices

Triggers == OldSaraSelfDeployTrigger \cup OldSaraOtherChargeTriggers \cup OldSaraShinikiTriggers

Pending ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "MILL_CHARGE:3:" \o OldSaraFilterExpr>>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in IF PDeckSize > 0 THEN FieldPendingsOf(OldSaraNo, "OLD_SARA_SHINTAKU_DEPLOY") ELSE {}
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "VOID_CORE:TARGET:1">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(OldSaraNo, "OLD_SARA_SHINTAKU_CHARGE")
  })
  \cup
  (UNION {
    LET targets == { f \in ActiveField(P) : f.exh /\ (f.id = pe.card \/ ((f.kind = "spirit" \/ f.tenshin) /\ Yusei \in f.systems)) }
    IN IF targets # {} /\ CardOf(P, pe.card).cores.n >= 3
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "CORE_TO_VOID:SELF:3;REFRESH">> : t \in targets }
            \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
       ELSE {}
    : pe \in FieldPendingsOf(OldSaraNo, "OLD_SARA_SHINIKI")
  })
====
