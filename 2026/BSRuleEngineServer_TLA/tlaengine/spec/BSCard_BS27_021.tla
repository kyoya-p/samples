---- MODULE BSCard_BS27_021 ----
\* AI: [BS27-021] 六分儀剣のルリ・オーサ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-Lv2］『このスピリットの召喚時』ボイドからコア1個ずつを、自分の赤のスピリット2体に置く。
\*   ［Lv2］このスピリットの色とシンボルは赤としても扱う。 (Q4938, Q4939, Q4940)
\*   ［Lv2］自分の手札は相手の効果を受けない。 (※現状相手手札干渉効果を持つ TLA+ 定義なし)
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS27-021",
  name             |-> "六分儀剣のルリ・オーサ",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GREEN", "RED">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"殻人", "星魂"},
  lvCosts          |-> <<1, 2>>,
  lvBps            |-> <<3000, 5000>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

TreatAsColors == {"RED"}
TreatAsColorsMinLv == 2

RuriNo == CardInfo.cardNo
RuriRedSpirits == { f \in ActiveField(P) : (f.kind = "spirit" \/ f.tenshin) /\ "RED" \in f.colors }

\* Lv1召喚時は自身は緑のみだが、Lv2召喚時は自身も赤として扱う(Q4940)ため、常時トリガを積んで Pending 側で判定する
Triggers == { <<"SUMMON", RuriNo, "PENDING:RURI_CORE_BOOST">> }

Pending ==
  UNION {
    IF Cardinality(RuriRedSpirits) >= 2
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE",
             "VOID_CORE_IDS:" \o JoinStrSet({ s.id : s \in S }, ",") \o ":1">>
           : S \in { X \in SUBSET RuriRedSpirits : Cardinality(X) = 2 } }
    ELSE IF Cardinality(RuriRedSpirits) = 1
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, s.id, "VOID_CORE:TARGET:1">> : s \in RuriRedSpirits }
    ELSE {}
    : pe \in FieldPendingsOf(RuriNo, "RURI_CORE_BOOST")
  }
====
