---- MODULE BSCard_BS27_070 ----
\* AI: [BS27-070] 天空を貫くバリスタ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［Lv1-Lv2］『自分のアタックステップ』自分の赤/緑のスピリットすべてをBP+2000する。
\*   ［Lv2］『自分のアタックステップ』自分の合体スピリットがBPを比べ相手のアルティメットだけを破壊したとき、
\*     相手のライフのコア1個を相手のリザーブに置く。この効果は重複しない。
\*   (※アルティメットとのバトル破壊は現状エンジン未実装のため対象外)
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS27-070",
  name             |-> "天空を貫くバリスタ",
  category         |-> "NEXUS",
  colors           |-> {"RED", "GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"RED", "RED", "GREEN">>,
  symbols          |-> <<"RED", "GREEN">>,
  systems          |-> {},
  lvCosts          |-> <<0, 2>>,
  lvBps            |-> <<>>,
  timings          |-> {},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

BallistaNo == CardInfo.cardNo
BallistaCount == Cardinality({ f \in FieldOf(BallistaNo) : LvOK(f) })

Triggers ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP /\ BallistaCount > 0
  THEN { <<"ATTACK", f.id, "BP_BATTLE:" \o ToString(BallistaCount * 2000)>>
         : f \in { x \in Ready(P) : (x.colors \cap {"RED", "GREEN"}) # {} } }
  ELSE {}
====
