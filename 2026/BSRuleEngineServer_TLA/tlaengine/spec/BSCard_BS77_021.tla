---- MODULE BSCard_BS77_021 ----
\* AI: [BS77-021] シャープ音獣カモシカアクシデンタル のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   ［フラッシュ］《顕現：「契約神サラスヴァティー」》『自分のターン』
\*     自分のソウルコアをトラッシュに置くことで、対象から1コスト支払って手札から召喚する。
\*   ［Lv1-2-3］『このスピリットの召喚時』
\*     自分のデッキを上から3枚オープンできる。その中の系統：「遊精」を持つカード1枚を手札に加える。残ったカードはデッキの下に戻す。
\*   ［Lv2-3］〔ターンに1回：同名〕
\*     系統：「遊精」を持つ自分の効果でデッキからオープンされた系統：「眷属」/「締皇」を持つ緑のスピリットカード1枚を手札に加えられる。
EXTENDS BSCardCommon, BSCardSchema

CardInfo == [
  cardNo           |-> "BS77-021",
  name             |-> "シャープ音獣カモシカアクシデンタル",
  category         |-> "SPIRIT",
  colors           |-> {"GREEN"},
  cost             |-> 4,
  reductionSymbols |-> <<"GREEN", "GREEN">>,
  symbols          |-> <<"GREEN">>,
  systems          |-> {"眷属", "遊精"},
  lvCosts          |-> <<1, 3, 4>>,
  lvBps            |-> <<3000, 5000, 8000>>,
  timings          |-> {"FLASH"},
  keywords         |-> {"顕現"}
]
Invariant == CardInfoInvariant(CardInfo)
ASSUME Invariant

KamoshikaNo == CardInfo.cardNo
KamoshikaLv2Key == PIdStr \o ":" \o KamoshikaNo \o ":LV2_OPEN_PICK"

Choices ==
  IF ActiveIsP /\ StepName \in {"MAIN", "MAIN_2", "FLASH_TIMING"}
  THEN UNION { KengenPlays(h, P, "契約神サラスヴァティー") : h \in HandOf(KamoshikaNo) }
  ELSE {}

KamoshikaSummonTrigger ==
  IF PDeckSize > 0
  THEN { <<"SUMMON", KamoshikaNo, "PENDING:KAMOSHIKA_OPEN_OPT">> }
  ELSE {}

KamoshikaOpenTopTrigger ==
  LET lv2s == { f \in FieldOf(KamoshikaNo) : Level(f) >= 2 }
  IN IF lv2s # {} /\ NotUsed(KamoshikaLv2Key)
     THEN LET rep == CHOOSE f \in lv2s : TRUE
          IN { <<"OPEN_TOP", "ANY", "PENDING_ON:" \o rep.id \o ":OPENED_TO_HAND">> }
     ELSE {}

Triggers == KamoshikaSummonTrigger \cup KamoshikaOpenTopTrigger

Pending ==
  (UNION {
    IF PDeckSize > 0
    THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "OPEN_TOP:3;PENDING:KAMOSHIKA_OPEN_PICK">>,
           <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    ELSE {}
    : pe \in FieldPendingsOf(KamoshikaNo, "KAMOSHIKA_OPEN_OPT")
  })
  \cup
  (UNION {
    LET hits == { o \in Opened : Yusei \in o.systems }
    IN IF hits # {}
       THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "TAKE_OPENED;RETURN_OPENED">> : o \in hits }
       ELSE { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "RETURN_OPENED">> }
    : pe \in FieldPendingsOf(KamoshikaNo, "KAMOSHIKA_OPEN_PICK")
  })
  \cup
  (UNION {
    IF Yusei \in OpenedSourceSystems /\ NotUsed(KamoshikaLv2Key) /\ (\E f \in FieldOf(KamoshikaNo) : Level(f) >= 2)
    THEN LET hits == { o \in Opened : o.kind = "spirit" /\ "GREEN" \in o.colors /\ (o.systems \cap {Kenzoku, Teio}) # {} }
         IN IF hits # {}
            THEN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(o.oidx), "ONCE:" \o KamoshikaLv2Key \o ";TAKE_OPENED">> : o \in hits }
                 \cup { <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
            ELSE {}
    ELSE {}
    : pe \in FieldPendingsOf(KamoshikaNo, "OPENED_TO_HAND")
  })
====
