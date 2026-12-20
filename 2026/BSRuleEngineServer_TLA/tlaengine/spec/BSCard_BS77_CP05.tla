---- MODULE BSCard_BS77_CP05 ----
\* AI: [BS77-CP05] 旋律の契約神サラスヴァティー のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   《真・神託》〔遊精/眷属/締皇＆コスト3以上〕〔「サラスヴァティー」＆ネクサス〕
\*     ◆対象の自分のスピリット/ネクサスを召喚/配置したとき、このネクサスにコア+1できる。
\*     ◆〔ターンに1回：同名〕このネクサスを配置したとき、自分のデッキの上から3枚をトラッシュに置ける。その中の対象カード1枚につき、このネクサスにコア+1する。
\*   【復活】［メイン］〔ターンに1回：同名〕魂状態のこのカードは配置できる。
\*   【契約域】［Lv1］
\*     このネクサスの、シンボルは相手の効果を受けず、コアは相手の効果で3個より少なくならない。
\*     さらに、〔重複不可〕自分の「サラスヴァティー」か系統：「遊精」を持つ自分のスピリットが回復したとき、
\*     自分のアタックステップなら、このネクサスのコア3個をボイドに置くことで、相手のライフのコア1個をリザーブに置く。
\*   【転神：3】［Lv1：フラッシュ］『自分のアタックステップ』
\*     〔このネクサスのコア3個をボイドに置く〕このターンの間、このネクサスは、Lv1BPが3000のスピリットとしても扱い、創界神ネクサス以外では破壊されない。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/BS77-CP05.kt)
CardInfo == [
  cardNo           |-> "BS77-CP05",
  name             |-> "旋律の契約神サラスヴァティー",
  category         |-> "NEXUS",
  colors           |-> {"GREEN"},
  cost             |-> 2,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"創界神", "インディーダ"},
  lvCosts          |-> <<0>>,
  lvBps            |-> <<>>,
  timings          |-> {},
  keywords         |-> {"契約カード", "真・神託", "復活", "契約域", "転神"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

SarasvatiNo == CardInfo.cardNo
SarasvatiDeployKey == PIdStr \o ":" \o SarasvatiNo \o ":SHINTAKU_DEPLOY"
SarasvatiFukkatsuKey == PIdStr \o ":" \o SarasvatiNo \o ":FUKKATSU"
SarasvatiFilterExpr == "KIND=SPIRIT&SYS=遊精/眷属/締皇&COST_GE=3|KIND=NEXUS&NAME=サラスヴァティー"

IsShintakuTarget(c) ==
  \/ (c.kind = "spirit" /\ c.cost >= 3 /\ (c.systems \cap {Yusei, Kenzoku, Teio}) # {})
  \/ (c.kind = "nexus" /\ NameContains(c, "サラスヴァティー"))

\* 配置時《真・神託》〔ターンに1回：同名〕 (通常配置・オープン配置・【復活】のいずれでも未発揮なら発動可)
SarasvatiSelfDeployTrigger ==
  IF PDeckSize > 0 /\ NotUsed(SarasvatiDeployKey)
  THEN { <<"SUMMON", SarasvatiNo, "PENDING:SHINTAKU_DEPLOY">> }
  ELSE {}

\* 他の対象スピリット/ネクサスの召喚・配置時《真・神託》 (場に既にある各サラスヴァティーにコア+1)
SarasvatiChargeCandidateNos ==
  { c.cardNo : c \in { x \in (HandFirst(P) \cup Opened \cup SoulFieldOf(SarasvatiNo)) : IsShintakuTarget(x) } }

SarasvatiOtherChargeTriggers ==
  IF FieldOf(SarasvatiNo) # {}
  THEN UNION { { <<"SUMMON", no, "PENDING_ON:" \o f.id \o ":SHINTAKU_CHARGE">> : f \in FieldOf(SarasvatiNo) }
               : no \in SarasvatiChargeCandidateNos }
  ELSE {}

\* 【復活】［メイン］〔ターンに1回：同名〕魂状態のこのカードは配置できる
SarasvatiFukkatsuChoices ==
  IF StepName \in {"MAIN", "MAIN_2"} /\ ActiveIsP
     /\ SoulFieldOf(SarasvatiNo) # {}
     /\ NotUsed(SarasvatiFukkatsuKey)
  THEN UNION { RevivePlaysFrom("CARD_REVIVE_DEPLOY", f, P, Srcs(P), "ONCE:" \o SarasvatiFukkatsuKey)
               : f \in SoulFieldOf(SarasvatiNo) }
  ELSE {}

\* 【転神：3】［Lv1：フラッシュ］『自分のアタックステップ』
SarasvatiTenshinChoices ==
  IF StepName = "FLASH_TIMING" /\ ActiveIsP
  THEN { <<"CARD_FLASH_EFFECT_OP", f.id, "NONE", "CORE_TO_VOID:SELF:3;TENSHIN:3000">>
         : f \in { x \in FieldOf(SarasvatiNo) : LvOK(x) /\ ~x.tenshin /\ x.cores.n >= 3 } }
  ELSE {}

\* 【契約域】〔重複不可〕自分の「サラスヴァティー」か系統：「遊精」を持つ自分のスピリットが回復したとき (自分のアタックステップ)
IsOwnAttackStep ==
  ActiveIsP /\ StepName \in {"ATTACK_DECLARATION", "FLASH_TIMING", "BLOCK_DECLARATION"}

SarasvatiCharged ==
  { f \in FieldOf(SarasvatiNo) : LvOK(f) /\ f.cores.n >= 3 }

SarasvatiRefreshTarget(f) ==
  /\ f.exh
  /\ (NameContains(f, "サラスヴァティー") \/ ((f.kind = "spirit" \/ f.tenshin) /\ Yusei \in f.systems))

SarasvatiRefreshTriggers ==
  IF IsOwnAttackStep /\ OLife > 0 /\ FieldOf(SarasvatiNo) # {}
  THEN { <<"REFRESH", t.id, "PENDING_CARDNO:" \o SarasvatiNo \o ":KEIYAKUIKI_BURN">>
         : t \in { f \in ActiveField(P) : SarasvatiRefreshTarget(f) } }
  ELSE {}

Pending ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "ONCE:" \o SarasvatiDeployKey \o ";MILL_CHARGE:3:" \o SarasvatiFilterExpr>>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in IF PDeckSize > 0 /\ NotUsed(SarasvatiDeployKey) THEN FieldPendingsOf(SarasvatiNo, "SHINTAKU_DEPLOY") ELSE {}
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "VOID_CORE:TARGET:1">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(SarasvatiNo, "SHINTAKU_CHARGE")
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, f.id, "CORE_TO_VOID:TARGET:3;OPP_LIFE_TO_RESERVE:1">> : f \in SarasvatiCharged }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in IF OLife > 0 /\ SarasvatiCharged # {} THEN FieldPendingsOf(SarasvatiNo, "KEIYAKUIKI_BURN") ELSE {}
  })

Choices == SarasvatiFukkatsuChoices \cup SarasvatiTenshinChoices

Triggers ==
  SarasvatiSelfDeployTrigger \cup SarasvatiOtherChargeTriggers \cup SarasvatiRefreshTriggers

====
