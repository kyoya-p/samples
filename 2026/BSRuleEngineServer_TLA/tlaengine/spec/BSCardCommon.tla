---- MODULE BSCardCommon ----
\* AI: カード固有ルール (BSCard_<カード番号>.tla) が共通で使う定義。AI 生成。
\* AI: 系統名は日本語文字列をそのまま使う (例: "甲魚" \in f.systems)。新しい系統の追加時も BSCardCommon.tla の変更は不要。
EXTENDS BSEngineRules, BSCardSchema

Kogyo   == "甲魚"
Indida  == "インディーダ"
Yusei   == "遊精"
Kenzoku == "眷属"
Teio    == "締皇"
Keshin  == "化神"
Hatashu == "旗種"
Hekirai == "碧雷"
Flag    == "フラッグ"
Imajin  == "異魔神"

\* 手札のカード番号 no の (同名の先頭の) カード
HandOf(no) == { x \in HandFirst(P) : x.cardNo = no }

\* フィールドのカード番号 no のカード (魂状態は除く)
FieldOf(no) == { f \in ActiveField(P) : f.cardNo = no }

\* フィールドで魂状態になっているカード番号 no のカード
SoulFieldOf(no) == { f \in P.field : f.soulState /\ f.cardNo = no }

\* 〔ターン1回〕等の使用済み記録 (Kotlin の usedOncePerTurnEffects のキー) にないか
NotUsed(key) == key \notin UsedOnce

\* フィールド上のカード番号 no のうち未解決効果 ptype を持つ要素 (同時誘発すべて列挙する)
FieldPendingsOf(no, ptype) ==
  { pe \in Pendings : pe.type = ptype /\ pe.card \in { f.id : f \in P.field } /\ CardOf(P, pe.card).cardNo = no }

\* マジック等を含むカード番号 no・未解決効果 ptype を持つ要素
PendingsOf(no, ptype) ==
  { pe \in Pendings : pe.cardNo = no /\ pe.type = ptype }

\* 【音速】支払元: リザーブ (→トラッシュ) + 自分の赤/緑の創界神ネクサス (→ボイド)
GwRedGreenSrcs(p) ==
  { f.id : f \in { q \in ActiveField(p) : Grandwalker \in q.systems /\ (q.colors \cap {"RED", "GREEN"}) # {} /\ q.cores.n > 0 } }

OnsokuPaySrcs(p) == {"Reserve"} \cup GwRedGreenSrcs(p)

OnsokuPayAvN(p) == [s \in OnsokuPaySrcs(p) |-> IF s = "Reserve" THEN p.reserve.n ELSE CardOf(p, s).cores.n]

\* 【音速】フラッシュ召喚の選択肢列挙 (お互いのアタックステップ)
\* 選択肢: <<"CARD_ONSOKU_SUMMON", 手札index, コスト, 配置コア数, 支払マップ, paySoul(BOOL), 配置マップ, placeSoulSrc>>
OnsokuPlays(h, p) ==
  LET cost      == Cost(h, p)
      paySrcs   == OnsokuPaySrcs(p)
      payAvN    == OnsokuPayAvN(p)
      placeSrcs == Srcs(p)
      paySoulOpts == IF p.reserve.s > 0 /\ cost > 0 THEN {FALSE, TRUE} ELSE {FALSE}
  IN UNION {
       LET paySoulUsed == IF paySoul THEN 1 ELSE 0
           payNeedN    == cost - paySoulUsed
       IN IF payNeedN < 0 THEN {}
          ELSE UNION {
                 LET remResN == p.reserve.n - payD["Reserve"]
                     remResS == p.reserve.s - paySoulUsed
                     plAvN   == [s \in placeSrcs |-> IF s = "Reserve" THEN remResN ELSE CardOf(p, s).cores.n]
                     plAvS   == [s \in placeSrcs |-> IF s = "Reserve" THEN remResS ELSE CardOf(p, s).cores.s]
                     plTot   == SumF(plAvN, placeSrcs) + SumF(plAvS, placeSrcs)
                 IN UNION {
                      LET plSoulOpts == {"NONE"} \cup { s \in placeSrcs : plAvS[s] > 0 /\ place > 0 }
                      IN UNION {
                           LET plSoulUsed == IF plSoul = "NONE" THEN 0 ELSE 1
                               plNeedN    == place - plSoulUsed
                           IN IF plNeedN < 0 THEN {}
                              ELSE { <<"CARD_ONSOKU_SUMMON", h.hidx, cost, place,
                                       { <<s, payD[s]>> : s \in paySrcs }, paySoul,
                                       { <<s, plD[s]>> : s \in placeSrcs }, plSoul>>
                                     : plD \in DistsNRec(plNeedN, placeSrcs, plAvN) }
                           : plSoul \in plSoulOpts
                         }
                      : place \in h.minPlace..plTot
                    }
                 : payD \in DistsNRec(payNeedN, paySrcs, payAvN)
               }
       : paySoul \in paySoulOpts
     }

\* 自分の緑のスピリットの効果でデッキからオープンされたとき、手札5枚以下なら手札に加えられる
GreenSpiritOpenedToHandPending(no) ==
  IF OpenedByGreenSpirit /\ OpenedHandCount <= 5
  THEN UNION {
    LET matches == { o \in Opened : o.cardNo = no }
    IN IF matches = {} THEN {}
       ELSE LET pick == CHOOSE o \in matches : \A m \in matches : o.oidx <= m.oidx
            IN { <<"CARD_PENDING_EFFECT", pe.card, pe.type, ToString(pick.oidx), "TAKE_OPENED">>,
                 <<"CARD_PENDING_EFFECT", pe.card, pe.type, "NONE", "NONE">> }
    : pe \in PendingsOf(no, "OPENED_TO_HAND")
  }
  ELSE {}

\* 《顕現》召喚の選択肢列挙: ソウルコア1個と対象の創界神ネクサス上の通常コア1個をトラッシュへ支払い、手札から召喚する
\* 選択肢: <<"CARD_KENGEN_SUMMON", 手札index, 対象創界神id, ソウルコア供給元, 配置コア数, 配置マップ>>
KengenPlays(h, p, targetName) ==
  LET gwTargets == { f \in ActiveField(p) : Grandwalker \in f.systems /\ NameContains(f, targetName) /\ f.cores.n >= 1 }
      soulSrcs  == { s \in Srcs(p) : AvS(p)[s] > 0 }
      placeSrcs == Srcs(p)
      plAvN     == AvN(p)
      plTot     == SumF(plAvN, placeSrcs)
  IN IF gwTargets = {} \/ soulSrcs = {} THEN {}
     ELSE UNION {
       UNION {
         UNION {
           { <<"CARD_KENGEN_SUMMON", h.hidx, gw.id, soulSrc, place, { <<s, plD[s]>> : s \in placeSrcs }>>
             : plD \in DistsNRec(place, placeSrcs, plAvN) }
           : place \in h.minPlace..plTot
         }
         : soulSrc \in soulSrcs
       }
       : gw \in gwTargets
     }

\* 文字列集合 S を区切り文字 sep で連結する (3体選択 ID リスト構築等)
RECURSIVE JoinStrSet(_, _)
JoinStrSet(S, sep) ==
  IF S = {} THEN ""
  ELSE LET x == CHOOSE a \in S : TRUE
           rest == S \ {x}
       IN IF rest = {} THEN x ELSE x \o sep \o JoinStrSet(rest, sep)

\* 《超顕現》フラッシュ召喚の選択肢列挙 (公式 Q31396 準拠)
\* 自分のライフ/フィールド/リザーブ/トラッシュのソウルコアを上に置くことで、対象創界神にコア+1し、召喚コスト支払済扱いで手札から召喚する
\* 選択肢: <<"CARD_CHOKENGEN_SUMMON", 手札index, 対象創界神id, ソウルコア供給元, 配置コア総数, 追加通常コア配置マップ, 追加効果命令>>
ChokengenPlays(h, p, targetName, op) ==
  LET gwTargets == { f \in ActiveField(p) : Grandwalker \in f.systems /\ NameContains(f, targetName) }
      soulSrcs  == { s \in Srcs(p) : AvS(p)[s] > 0 } \cup (IF p.trash.s > 0 THEN {"Trash"} ELSE {})
      placeSrcs == Srcs(p)
      plAvN     == AvN(p)
      plTot     == SumF(plAvN, placeSrcs)
  IN IF gwTargets = {} \/ soulSrcs = {} THEN {}
     ELSE UNION {
       UNION {
         UNION {
           { <<"CARD_CHOKENGEN_SUMMON", h.hidx, gw.id, soulSrc, 1 + extra, { <<s, plD[s]>> : s \in placeSrcs }, op>>
             : plD \in DistsNRec(extra, placeSrcs, plAvN) }
           : extra \in 0..plTot
         }
         : soulSrc \in soulSrcs
       }
       : gw \in gwTargets
     }
====
