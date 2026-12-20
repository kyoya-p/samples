---- MODULE BSCard_BS49_081 ----
\* AI: [BS49-081] 巨蟹神刀カニキリ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   合体条件：コスト5以上 / 緑1色＆創界神ネクサス
\*   【スピリット合体中】『このスピリットのアタック時』
\*     相手のスピリット/アルティメット1体を重疲労させる。さらに、自分の緑1色の創界神ネクサスがあるとき、ターンに1回、このスピリットは回復する。
\*   【ネクサス合体中】【神域】
\*     自分の緑のスピリットすべては、相手の紫のスピリット/アルティメットの効果を受けない。
\*   (※合体操作UIは未実装のため、盤面存在時にアタック時の重疲労＋ターン1回回復を誘発可能な簡易定義として収録)
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS49-081",
  name             |-> "巨蟹神刀カニキリ",
  category         |-> "BRAVE",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GREEN", "GOD">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"神話", "霊装", "天渡"},
  lvCosts          |-> <<1>>,
  lvBps            |-> <<4000>>,
  timings          |-> {},
  keywords         |-> {"神域"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

KanikiriNo == CardInfo.cardNo
HasKanikiri == FieldOf(KanikiriNo) # {}
HasGreenOnlyGw == \E f \in ActiveField(P) : Grandwalker \in f.systems /\ f.colors = {"GREEN"}
OppSpirits == { f \in ActiveField(O) : f.kind = "spirit" }

KanikiriRefreshKey(a) == PIdStr \o ":" \o a.id \o ":KANIKIRI_REFRESH"

Triggers ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP /\ HasKanikiri
     /\ (OppSpirits # {} \/ HasGreenOnlyGw)
  THEN { <<"ATTACK", a.id, "PENDING:KANIKIRI_ATTACK">> : a \in Ready(P) }
  ELSE {}

Pending ==
  UNION {
    LET rKey == KanikiriRefreshKey(CardOf(P, pe.card))
        canRef == HasGreenOnlyGw /\ NotUsed(rKey)
        heOps == IF canRef
                 THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "HEAVY_EXHAUST;ONCE:" \o rKey \o ";REFRESH_SELF">> : t \in OppSpirits }
                      \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "HEAVY_EXHAUST">> : t \in OppSpirits }
                 ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "HEAVY_EXHAUST">> : t \in OppSpirits }
        refOnly == IF canRef
                   THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "ONCE:" \o rKey \o ";REFRESH_SELF">> }
                   ELSE {}
    IN heOps \cup refOnly \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in { x \in Pendings : x.type = "KANIKIRI_ATTACK" }
  }
====
