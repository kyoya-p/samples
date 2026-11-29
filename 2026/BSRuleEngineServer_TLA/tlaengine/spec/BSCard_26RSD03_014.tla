---- MODULE BSCard_26RSD03_014 ----
\* AI: [26RSD03-014] テンタクルアタック のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   《ソウルマジック：緑》自分の緑シンボルがあればソウルコアだけで使用できる。
\*   [フラッシュ]相手のスピリット1体を指定する。それを重疲労させる。
EXTENDS BSCardCommon, BSCardSchema

\* 券面情報 (出典: engine/src/cards/26RSD03-014.kt)
CardInfo == [
  cardNo           |-> "26RSD03-014",
  name             |-> "テンタクルアタック",
  category         |-> "MAGIC",
  colors           |-> {"GREEN"},
  cost             |-> 6,
  reductionSymbols |-> <<"GREEN", "GREEN", "GREEN">>,
  symbols          |-> <<>>,
  systems          |-> {"甲魚"},
  lvCosts          |-> <<>>,
  lvBps            |-> <<>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"ソウルマジック：緑"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

TentacleNo == CardInfo.cardNo

Triggers ==
  IF { f \in O.field : f.kind = "spirit" } # {}
  THEN { <<"MAGIC", TentacleNo, "PENDING:MAGIC_HEAVY_EXHAUST">> }
  ELSE {}

Choices ==
  IF StepName \in {"MAIN", "MAIN_2", "FLASH_TIMING"} /\ FieldSym(P, "GREEN") >= 1
  THEN UNION {
    { <<"CARD_SOUL_MAGIC", h.hidx, s>> : s \in { x \in Srcs(P) : AvS(P)[x] > 0 } }
    : h \in HandOf(TentacleNo)
  }
  ELSE {}

Pending ==
  UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "HEAVY_EXHAUST">> : t \in { f \in O.field : f.kind = "spirit" } }
    : pe \in PendingsOf(TentacleNo, "MAGIC_HEAVY_EXHAUST")
  }

====
