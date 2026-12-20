---- MODULE BSCard_PX26_01 ----
\* AI: [PX26-01] 神世界の導き手ヴィーナ のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［フラッシュ］《顕現：契約創界神ネクサス》『相手のアタックステップ』
\*     自分のソウルコアをトラッシュに置くことで、対象から1コスト支払って手札から召喚する。
\*   自分の効果でデッキからオープンされたか、自分の《神託》でトラッシュに置かれたこのカードは手札に加えられる。
\*     そうしたとき、自分のトラッシュにある《顕現》を持つカード1枚を手札に戻せる。
\*   ［Lv1-2-3］『このスピリットの顕現時』自分の手札にあるカード1枚を《超顕現》できる。
\*   ［Lv3：フラッシュ］『お互いのアタックステップ』ターンに1回、系統：「眷属」/「締皇」を持つ自分のスピリット1体を回復できる。
\*   (※シンボルは単一代表値 <<"GREEN">>、オープン/《神託》からの自動回収・顕現時《超顕現》誘発は現状エンジン拡張対象外)
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "PX26-01",
  name             |-> "神世界の導き手ヴィーナ",
  category         |-> "SPIRIT",
  colors           |-> {"RED", "PURPLE", "GREEN", "WHITE", "YELLOW", "BLUE"},
  cost             |-> 4,
  reductionSymbols |-> <<"YELLOW", "GREEN", "ALL">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"眷属", "案内人"},
  lvCosts          |-> <<1, 2, 4>>,
  lvBps            |-> <<3000, 5000, 7000>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"顕現"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

VinaNo == CardInfo.cardNo

\* 《顕現：契約創界神ネクサス》相手のアタックステップのフラッシュ
VinaKengenChoices ==
  IF StepName = "FLASH_TIMING" /\ ~ActiveIsP /\ HandOf(VinaNo) # {}
  THEN UNION { KengenPlays(h, P, "") : h \in HandOf(VinaNo) }
  ELSE {}

\* Lv3 フラッシュ: ターン1回、系統：「眷属」/「締皇」を持つ自分のスピリット1体を回復
VinaRefreshKey(f) == PIdStr \o ":" \o f.id \o ":VINA_REFRESH"
VinaLv3Ready == { f \in FieldOf(VinaNo) : Level(f) >= 3 /\ NotUsed(VinaRefreshKey(f)) }
VinaRefreshTargets ==
  { t \in ActiveField(P) : t.kind = "spirit" /\ t.exh /\ (t.systems \cap {Kenzoku, Teio}) # {} }

VinaRefreshChoices ==
  IF StepName = "FLASH_TIMING" /\ VinaLv3Ready # {} /\ VinaRefreshTargets # {}
  THEN UNION {
    { <<"CARD_FLASH_EFFECT_OP", f.id, t.id, "ONCE:" \o VinaRefreshKey(f) \o ";REFRESH">>
      : t \in VinaRefreshTargets }
    : f \in VinaLv3Ready
  }
  ELSE {}

Choices == VinaKengenChoices \cup VinaRefreshChoices
====
