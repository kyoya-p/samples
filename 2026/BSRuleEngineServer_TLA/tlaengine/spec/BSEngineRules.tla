---- MODULE BSEngineRules ----
\* AI: BSRuleEngineServer_TLA の基本ルール (カード固有効果を除く) の選択肢列挙。AI 生成。
\* AI: 局面は tlaengine (TlaChoiceEngine.kt) が BSEngineState.tla として書き出す。カード固有ルールは BSCardRules.tla。
\* AI: 根拠: engine/src/Rules.kt (coreSources / placementOptions / playOptions / coreMoveOptions / enumerateRawActions)、
\* AI:       Model.kt (levelFor) と公式ルールマニュアル (スタンダード): 軽減は強制・色ごとに軽減シンボル数まで /
\* AI:       フラッシュはフラッシュタイミングのみ / ブロック宣言はブロック・ブロックしないのみ /
\* AI:       回復状態の Lv1 以上のスピリットだけがアタック・ブロックできる。
EXTENDS Integers, FiniteSets, Sequences, TLC, BSEngineState

Min(a, b) == IF a < b THEN a ELSE b
Max(a, b) == IF a > b THEN a ELSE b

\* 集合 S の各要素 x に対する f[x] の合計
RECURSIVE SumF(_, _)
SumF(f, S) == IF S = {} THEN 0 ELSE LET x == CHOOSE x \in S : TRUE IN f[x] + SumF(f, S \ {x})

\* 供給元集合 srcs から合計 total 個の通常コアを取り出す全パターン (各供給元の在庫 avN[s] まで)
RECURSIVE DistsNRec(_, _, _)
DistsNRec(total, srcs, avN) ==
  IF srcs = {} THEN
    IF total = 0 THEN { [x \in {} |-> 0] } ELSE {}
  ELSE
    LET s    == CHOOSE x \in srcs : TRUE
        rest == srcs \ {s}
    IN UNION { { [x \in srcs |-> IF x = s THEN k ELSE d[x]] : d \in DistsNRec(total - k, rest, avN) }
               : k \in 0..Min(total, avN[s]) }

\* ---------------- カード状態 (Model.kt: levelFor) ----------------
\* Lvコスト表 lvCosts を満たす最大の Lv。Lvコスト 0 は Lv1 なら常に満たし (ネクサス)、Lv2 以上ならソウルコアが要る。
\* 《真界放》(shinkai) はソウルコアがあれば Lv2 になる
Level(f) ==
  LET n    == Len(f.lvCosts)
      tot  == f.cores.n + f.cores.s
      sat  == { i \in 1..n : IF f.lvCosts[i] > 0 THEN tot >= f.lvCosts[i] ELSE IF i = 1 THEN TRUE ELSE f.cores.s > 0 }
      base == IF sat = {} THEN 0 ELSE CHOOSE m \in sat : \A j \in sat : j <= m
  IN IF f.shinkai /\ f.cores.s > 0 /\ base >= 1 /\ n >= 2 THEN Max(base, 2) ELSE base

LvOK(f) == Level(f) >= 1

ActiveField(p) == { f \in p.field : ~f.soulState }
Grandwalker == "創界神"

\* 回復状態の Lv1 以上のスピリット (アタック・ブロックできる。【転神】等でスピリット扱いも含む)
Ready(p) == { f \in ActiveField(p) : (f.kind = "spirit" \/ f.tenshin) /\ ~f.exh /\ LvOK(f) }

\* 同名カードはどれをプレイしても同じなので、手札はカード番号ごとの先頭1枚だけを使う
HandFirst(p) == { h \in p.hand : h.first }

\* ---------------- コスト軽減 (Rules.kt: reductionFor / summonCost) ----------------
\* Lv0 または魂状態のカードはシンボルを持たない。疲労状態でもシンボルは数える。
FieldSym(p, col) ==
  SumF([f \in p.field |-> IF ~f.soulState /\ LvOK(f) /\ (f.sym[col] > 0 \/ col \in f.altSym) THEN IF f.sym[col] > 0 THEN f.sym[col] ELSE 1 ELSE 0], p.field)

\* 創界神の「神」シンボルや複数色扱いシンボル (altSym) は1シンボルにつき最大1軽減まで厳密にマッチングする。
IsFlexFor(f, c) ==
  ~f.soulState /\ LvOK(f) /\ f.altSym # {} /\ (\E col \in f.altSym : c.red[col] > 0) /\ SumF(f.sym, Colors) > 0

FixedSymFor(p, c, col) ==
  SumF([f \in p.field |-> IF ~f.soulState /\ LvOK(f) /\ ~IsFlexFor(f, c) THEN f.sym[col] ELSE 0], p.field)

RECURSIVE MaxFlexRed(_, _)
MaxFlexRed(flexSet, rem) ==
  IF flexSet = {} \/ SumF(rem, Colors) = 0 THEN 0
  ELSE LET f == CHOOSE x \in flexSet : TRUE
           rest == flexSet \ {f}
           opts == { col \in Colors : rem[col] > 0 /\ (f.sym[col] > 0 \/ col \in f.altSym) }
           skip == MaxFlexRed(rest, rem)
       IN IF opts = {} THEN skip
          ELSE LET takeVals == { 1 + MaxFlexRed(rest, [rem EXCEPT ![col] = @ - 1]) : col \in opts }
                   bestTake == CHOOSE m \in takeVals : \A v \in takeVals : v <= m
               IN Max(skip, bestTake)

\* 軽減量は色ごとにカード記載の軽減シンボル数が上限。軽減は強制 (過剰支払い不可)。
\* 「ALL」(◇) 軽減は、他の色軽減に使われていない任意のシンボル1個につき1軽減する。
Reduction(c, p) ==
  LET colorSet == Colors \ {"ALL", "NONE"}
      fixedRed == SumF([col \in colorSet |-> Min(c.red[col], FixedSymFor(p, c, col))], colorSet)
      rem      == [col \in Colors |-> IF col \in colorSet THEN Max(0, c.red[col] - FixedSymFor(p, c, col)) ELSE 0]
      flexSet  == { f \in p.field : IsFlexFor(f, c) }
      flexRed  == MaxFlexRed(flexSet, rem)
      totalSym == SumF([f \in p.field |-> IF ~f.soulState /\ LvOK(f) THEN SumF(f.sym, Colors) ELSE 0], p.field)
      usedSym  == fixedRed + flexRed
      allRed   == Min(c.red["ALL"], Max(0, totalSym - usedSym))
  IN usedSym + allRed
Cost(c, p) == Max(0, c.cost - Reduction(c, p))

\* ---------------- コアの供給元・移動先 (Rules.kt: coreSources / coreMoveOptions) ----------------
\* 創界神ネクサスおよび魂状態のカードは通常のコア移動・コスト支払いに使えない
Srcs(p) == {"Reserve"} \cup { f.id : f \in { q \in ActiveField(p) : Grandwalker \notin q.systems /\ q.cores.n + q.cores.s > 0 } }
Dsts(p) == {"Reserve"} \cup { f.id : f \in { q \in ActiveField(p) : Grandwalker \notin q.systems } }
CardOf(p, id) == CHOOSE f \in p.field : f.id = id
AvN(p) == [s \in Srcs(p) |-> IF s = "Reserve" THEN p.reserve.n ELSE CardOf(p, s).cores.n]
AvS(p) == [s \in Srcs(p) |-> IF s = "Reserve" THEN p.reserve.s ELSE CardOf(p, s).cores.s]

\* ---------------- プレイ (召喚・配置・マジック使用) ----------------
\* ソウルコアの使い方: 未使用 / 配置に回す / 支払いに回す (どの供給元から取るかも選択肢)
SoulUses(cost, place, srcs, avS) ==
  { <<"NONE", "none">> }
  \cup { <<s, "place">> : s \in { x \in srcs : avS[x] > 0 /\ place > 0 } }
  \cup { <<s, "pay">>   : s \in { x \in srcs : avS[x] > 0 /\ cost > 0 } }

\* 選択肢: <<tag, 手札index, コスト, 配置コア数, {<<供給元, 通常コア数>>}, ソウルコア供給元, ソウルコアの使い方>>
\* 供給元 srcs (Srcs(p) の部分集合) のコアだけで支払い・配置する。
\* 通常コアの支払い/配置の内訳だけが違う手は盤面の結果が同じなので1つにまとめる (Rules.kt: playOptions)
PlaysFrom(tag, c, p, srcs) ==
  LET cost  == Cost(c, p)
      avN   == [s \in srcs |-> AvN(p)[s]]
      avS   == [s \in srcs |-> AvS(p)[s]]
      total == SumF(avN, srcs) + SumF(avS, srcs)
      minP  == IF c.kind = "magic" THEN 0 ELSE c.minPlace
      maxP  == IF c.kind = "magic" \/ Grandwalker \in c.systems THEN 0 ELSE total - cost
  IN UNION {
       UNION {
         LET soulUsed == IF su[1] = "NONE" THEN 0 ELSE 1
             needN    == cost + place - soulUsed
         IN IF needN < 0 THEN {}
            ELSE { <<tag, c.hidx, cost, place, { <<s, d[s]>> : s \in srcs }, su[1], su[2]>>
                   : d \in DistsNRec(needN, srcs, avN) }
         : su \in SoulUses(cost, place, srcs, avS)
       }
       : place \in minP..maxP
     }

\* 魂状態の契約カード f を【復活】等でフィールドから再配置する選択肢
RevivePlaysFrom(tag, f, p, srcs, op) ==
  LET cost  == Cost(f, p)
      avN   == [s \in srcs |-> AvN(p)[s]]
      avS   == [s \in srcs |-> AvS(p)[s]]
      total == SumF(avN, srcs) + SumF(avS, srcs)
      minP  == f.minPlace
      maxP  == IF f.kind = "magic" \/ Grandwalker \in f.systems THEN 0 ELSE total - cost
  IN UNION {
       UNION {
         LET soulUsed == IF su[1] = "NONE" THEN 0 ELSE 1
             needN    == cost + place - soulUsed
         IN IF needN < 0 THEN {}
            ELSE { <<tag, f.id, cost, place, { <<s, d[s]>> : s \in srcs }, su[1], su[2], op>>
                   : d \in DistsNRec(needN, srcs, avN) }
         : su \in SoulUses(cost, place, srcs, avS)
       }
       : place \in minP..maxP
     }

Plays(c, p) == PlaysFrom("PLAY", c, p, Srcs(p))

\* AI: コスト変更や追加効果命令 op を末尾に持つプレイ選択肢 (8要素タプル)
PlaysWithOpFrom(tag, c, p, srcs, op) ==
  LET cost  == Cost(c, p)
      avN   == [s \in srcs |-> AvN(p)[s]]
      avS   == [s \in srcs |-> AvS(p)[s]]
      total == SumF(avN, srcs) + SumF(avS, srcs)
      minP  == IF c.kind = "magic" THEN 0 ELSE c.minPlace
      maxP  == IF c.kind = "magic" \/ Grandwalker \in c.systems THEN 0 ELSE total - cost
  IN UNION {
       UNION {
         LET soulUsed == IF su[1] = "NONE" THEN 0 ELSE 1
             needN    == cost + place - soulUsed
         IN IF needN < 0 THEN {}
            ELSE { <<tag, c.hidx, cost, place, { <<s, d[s]>> : s \in srcs }, su[1], su[2], op>>
                   : d \in DistsNRec(needN, srcs, avN) }
         : su \in SoulUses(cost, place, srcs, avS)
       }
       : place \in minP..maxP
     }

\* ---------------- コア移動・交換 ----------------
\* 選択肢: <<"MOVE", 移動元, 移動先, 通常コア数, ソウルコア数>> (1個以上)
CoreMoves(p) ==
  LET srcs == Srcs(p)
      avN  == AvN(p)
      avS  == AvS(p)
  IN UNION { { m \in { <<"MOVE", s, u, kn, ks>> : u \in Dsts(p) \ {s}, kn \in 0..avN[s], ks \in 0..Min(1, avS[s]) }
               : m[4] + m[5] >= 1 }
             : s \in srcs }

\* 選択肢: <<"SWAP", ソウルコアのある場所, 通常コアのある場所>> (総数が変わらないので消滅しない)
CoreSwaps(p) ==
  LET srcs == Srcs(p)
      avN  == AvN(p)
      avS  == AvS(p)
  IN UNION { { <<"SWAP", s, u>> : u \in { x \in srcs \ {s} : avN[x] > 0 } } : s \in { x \in srcs : avS[x] > 0 } }

\* ---------------- 局面別の基本ルールの選択肢 (選択するプレイヤー P の視点) ----------------
MainChoices == (UNION { Plays(c, P) : c \in HandFirst(P) }) \cup CoreMoves(P) \cup CoreSwaps(P)

AttackChoices == { <<"ATTACK", f.id>> : f \in Ready(P) }

\* フラッシュタイミング: [フラッシュ] を持つ手札のマジックとパスのみ (マジックの [メイン] 効果は使えない)
FlashChoices == (UNION { Plays(c, P) : c \in { h \in HandFirst(P) : h.kind = "magic" /\ h.flash } }) \cup { <<"PASS_FLASH">> }

\* ブロック宣言: 強制ブロックの指定があればそのスピリットのブロックのみ。無ければ回復状態のスピリットでのブロックか、ブロックしない
Forced == { f \in ActiveField(P) : f.id = MustBlockId /\ (f.kind = "spirit" \/ f.tenshin) /\ LvOK(f) }
BlockChoices ==
  IF Forced # {} THEN { <<"BLOCK", f.id, TRUE>> : f \in Forced }
  ELSE { <<"BLOCK", f.id, FALSE>> : f \in Ready(P) } \cup { <<"PASS_BLOCK">> }

\* 契約カードがフィールドを離れるとき、魂状態にするかトラッシュ/デッキ下に戻すかの選択
ContractLeaveChoices ==
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "ENTER_SOUL_STATE">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "SEND_TO_TRASH">> }
    : pe \in { x \in Pendings : x.type = "CONTRACT_LEAVE_FIELD" /\ x.card \in { f.id : f \in P.field } }
  })
  \cup
  (UNION {
    { <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "ENTER_SOUL_STATE">>,
      <<"CARD_PENDING_EFFECT", pe.card, pe.type, pe.card, "SEND_TO_DECK_BOTTOM">> }
    : pe \in { x \in Pendings : x.type = "CONTRACT_LEAVE_TO_DECK_BOTTOM" /\ x.card \in { f.id : f \in P.field } }
  })

BaseChoices ==
  CASE StepName \in {"MAIN", "MAIN_2"}     -> MainChoices
    [] StepName = "ATTACK_DECLARATION"     -> AttackChoices
    [] StepName = "FLASH_TIMING"           -> FlashChoices
    [] StepName = "BLOCK_DECLARATION"      -> BlockChoices
    [] OTHER                               -> {}
====
