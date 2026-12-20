---- MODULE BSCard_BS77_075 ----
\* AI: [BS77-075] ブレイブソング のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   自分の創界神ネクサスの「サラスヴァティー」/「ブラフマー」の効果でデッキからトラッシュに置かれたこのカードは手札に加えられる。
\*   そうしたとき、自分の創界神ネクサス1つにコア+1する。
\*   ［フラッシュ］トラッシュ/魂状態の自分の赤/緑の創界神ネクサスカード1枚をコストを支払わずに配置する。
\*   この効果発揮後、自分の創界神ネクサスの「サラスヴァティー」/「ブラフマー」のコア2個をボイドに置くことで、
\*   自分の赤/緑の創界神ネクサス1つを回復させる。
\*   (※《神託》トラッシュからの自動回収トリガは現状エンジン未実装のため対象外)
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS77-075",
  name             |-> "ブレイブソング",
  category         |-> "MAGIC",
  colors           |-> {"GREEN"},
  cost             |-> 3,
  reductionSymbols |-> <<"GREEN">>,
  symbols          |-> <<>>,
  systems          |-> {"遊精"},
  lvCosts          |-> <<>>,
  lvBps            |-> <<>>,
  timings          |-> {"FLASH"},
  keywords         |-> {}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

BraveSongNo == CardInfo.cardNo

IsRedGreenGw(c) ==
  c.kind = "nexus" /\ Grandwalker \in c.systems /\ (c.colors \cap {"RED", "GREEN"}) # {}

TrashGwCards ==
  { c \in PTrashCards : IsRedGreenGw(c) }

SoulGwFields ==
  { f \in P.field : f.soulState /\ IsRedGreenGw(f) }

SarasvatiOrBrahmaCharged ==
  { f \in ActiveField(P) :
      Grandwalker \in f.systems
      /\ (NameContains(f, "サラスヴァティー") \/ NameContains(f, "ブラフマー"))
      /\ f.cores.n >= 2 }

RedGreenGwExh ==
  { f \in ActiveField(P) : IsRedGreenGw(f) /\ f.exh }

Triggers ==
  IF TrashGwCards # {} \/ SoulGwFields # {} \/ (SarasvatiOrBrahmaCharged # {} /\ RedGreenGwExh # {})
  THEN { <<"MAGIC", BraveSongNo, "PENDING:BRAVESONG_DEPLOY">> }
  ELSE {}

Pending ==
  (UNION {
    LET deployTrash == { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE",
                           "DEPLOY_FREE_TRASH:" \o ToString(c.tidx) \o ";PENDING:BRAVESONG_REFRESH">>
                         : c \in TrashGwCards }
        deploySoul  == { <<"CARD_PENDING_EFFECT", pe.card, pe.type, f.id,
                           "DEPLOY_FREE_SOUL:" \o f.id \o ";PENDING:BRAVESONG_REFRESH">>
                         : f \in SoulGwFields }
        skipOpt     == { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "PENDING:BRAVESONG_REFRESH">> }
    IN deployTrash \cup deploySoul \cup skipOpt
    : pe \in PendingsOf(BraveSongNo, "BRAVESONG_DEPLOY")
  })
  \cup
  (UNION {
    IF SarasvatiOrBrahmaCharged # {} /\ RedGreenGwExh # {}
    THEN (UNION {
            { <<"CARD_PENDING_EFFECT", pe.card, pe.type, t.id, "CORE_TO_VOID:ID:" \o src.id \o ":2;REFRESH">>
              : t \in RedGreenGwExh }
            : src \in SarasvatiOrBrahmaCharged
          })
         \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in PendingsOf(BraveSongNo, "BRAVESONG_REFRESH")
  })
====
