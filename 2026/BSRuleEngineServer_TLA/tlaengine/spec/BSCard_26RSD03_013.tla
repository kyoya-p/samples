---- MODULE BSCard_26RSD03_013 ----
\* AI: [26RSD03-013] ボルテクスシェイブ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [フラッシュ]相手のスピリット1体を指定する。それを疲労させる。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-013.kt)
CardInfo == [
  cardNo           |-> "26RSD03-013",
  name             |-> "ボルテクスシェイブ",
  category         |-> "MAGIC",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<>>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<>>,
  lvBps            |-> <<>>,
  timings          |-> {"FLASH"},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

VortexNo == CardInfo.cardNo

Triggers ==
  IF { f \in O.field : f.kind = "spirit" } # {}
  THEN { <<"MAGIC", VortexNo, "PENDING:MAGIC_EXHAUST">> }
  ELSE {}

Pending ==
  UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "EXHAUST">> : t \in { f \in O.field : f.kind = "spirit" } }
    : pe \in PendingsOf(VortexNo, "MAGIC_EXHAUST")
  }

====
