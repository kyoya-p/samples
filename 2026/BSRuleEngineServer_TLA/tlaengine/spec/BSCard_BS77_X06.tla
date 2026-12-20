---- MODULE BSCard_BS77_X06 ----
\* AI: [BS77-X06] 卯の十二神皇ミストラル・ビットX のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   〔重複不可〕自分の緑1色のスピリットの効果でデッキからオープンされたこのカードは、手札に加えられる。
\*   ［フラッシュ］《音速封印》
\*     手札にあるこのカードは、召喚コストを、自分のリザーブから支払うか、自分の赤/緑の創界神ネクサスからボイドに支払って召喚できる。
\*     そうしたとき、自分のフィールド/リザーブのソウルコアをライフに置ける。
\*   《封印中》［Lv2-3］【真・跳躍】『このスピリットのアタック/ブロック時』
\*     疲労状態の相手のスピリット1体をデッキの下に戻すことで、相手のライフのコア1個をリザーブに置き、
\*     ボイドからコア1個ずつを系統：「神皇」/「遊精」を持つ自分のスピリットすべてに置く。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS77-X06",
  name             |-> "卯の十二神皇ミストラル・ビットX",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 5,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"締皇", "神皇", "遊精"},
  lvCosts          |-> <<1, 2, 4>>,
  lvBps            |-> <<7000, 12000, 17000>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"音速封印", "真・跳躍"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

\* 緑スピリット効果でオープンされたときに手札へ加える
OpenToHand == "GREEN_SPIRIT_HAND_LE_5"

MistralNo == CardInfo.cardNo

ExhaustedOppSpirits == { f \in ActiveField(O) : f.kind = "spirit" /\ f.exh }

\* 《音速封印》フラッシュ召喚 (公式 Q31922: メインステップ中・フラッシュタイミング中の双方で使用可能)
MistralOnsokuChoices ==
  IF StepName \in {"MAIN", "MAIN_2", "FLASH_TIMING"} /\ HandOf(MistralNo) # {}
  THEN UNION { OnsokuPlays(h, P) : h \in HandOf(MistralNo) }
  ELSE {}

\* 【真・跳躍】アタック時 (Lv2以上 & 疲労状態の相手スピリットあり)
MistralAttackTriggers ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP /\ ExhaustedOppSpirits # {}
  THEN { <<"ATTACK", f.id, "PENDING:MISTRAL_SHINCHOYAKU">>
         : f \in { x \in FieldOf(MistralNo) : Level(x) >= 2 } }
  ELSE {}

Choices == MistralOnsokuChoices

Triggers == MistralAttackTriggers

Pending ==
  GreenSpiritOpenedToHandPending(MistralNo)
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id,
        "RETURN_TO_DECK_BOTTOM;OPP_LIFE_TO_RESERVE:1;VOID_CORE_FILTER:KIND=SPIRIT&SYS=神皇/遊精:1">>
      : t \in ExhaustedOppSpirits }
    \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in FieldPendingsOf(MistralNo, "MISTRAL_SHINCHOYAKU")
  })
====
