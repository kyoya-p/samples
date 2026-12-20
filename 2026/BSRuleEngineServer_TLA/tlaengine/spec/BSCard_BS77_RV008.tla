---- MODULE BSCard_BS77_RV008 ----
\* AI: [BS77-RV008] 神楽器サヴィトリー・ヴィーナ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   自分の赤/緑の《神託》でトラッシュに置かれたこのカードは手札に加えられる。
\*   合体条件：遊精＆コスト4以上 / 「サラスヴァティー」＆創界神ネクサス
\*   【スピリット合体中】『このスピリットのアタック時』
\*     バトルしている相手のスピリット/アルティメットを消滅/破壊したとき、相手のライフのコア1個をリザーブに置く。
\*   【ネクサス合体中】【契約域】
\*     【転神】している自分の創界神ネクサスすべてをBP+10000する。
\*   (※《神託》自動回収・合体操作UIは現状エンジン未実装のため、盤面存在時の【転神】創界神BP+10000トリガを優先反映)
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS77-RV008",
  name             |-> "神楽器サヴィトリー・ヴィーナ",
  category         |-> "BRAVE",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GREEN", "GOD">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"神話", "神装"},
  lvCosts          |-> <<1>>,
  lvBps            |-> <<5000>>,
  timings          |-> {},
  keywords         |-> {"契約域"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

SavitriNo == CardInfo.cardNo
SavitriCount == Cardinality({ f \in FieldOf(SavitriNo) : LvOK(f) })

\* 転神している創界神ネクサスへの BP+10000 補正
Triggers ==
  IF StepName = "ATTACK_DECLARATION" /\ ActiveIsP /\ SavitriCount > 0
  THEN { <<"ATTACK", f.id, "BP_BATTLE:" \o ToString(SavitriCount * 10000)>>
         : f \in { x \in Ready(P) : Grandwalker \in x.systems /\ x.tenshin } }
  ELSE {}
====
