---- MODULE BSChoices ----
\* AI: バトルスピリッツ 局面別 選択肢列挙・状態遷移仕様 (TLA+)。
\* 根拠: BSRuleEngineServer/engine/src/Rules.kt, Model.kt の実装および公式総合ルール。
EXTENDS Integers, FiniteSets, TLC, BSField

Min(a, b) == IF a < b THEN a ELSE b
Max(a, b) == IF a > b THEN a ELSE b

\* 集合 S の各要素に対する関数 f の値の合計を計算する再帰関数
RECURSIVE SumF(_, _)
SumF(f, S) == IF S = {} THEN 0 ELSE LET x == CHOOSE x \in S : TRUE IN f[x] + SumF(f, S \ {x})

\* 供給元集合 srcs から合計 total 個の通常コアを取り出す全パターン (ハードコード上限なし)
RECURSIVE DistsNRec(_, _, _)
DistsNRec(total, srcs, avN) ==
  IF srcs = {} THEN
    IF total = 0 THEN { [x \in {} |-> 0] } ELSE {}
  ELSE
    LET s == CHOOSE x \in srcs : TRUE
        rest == srcs \ {s}
        cap == Min(total, avN[s])
    IN UNION { { [x \in srcs |-> IF x = s THEN k ELSE d[x]] : d \in DistsNRec(total - k, rest, avN) }
               : k \in 0..cap }

\* ---------------- カード状態ヘルパー (色・カード・盤面定義は BSField を継承) ----------------
\* フィールド上のカードの総コア数と現在Lv (ネクサスは lv1=0 のため 0コアでも Lv1 維持)
CardCores(f) == f.cores.n + f.cores.s
CardLevel(f) == IF CardCores(f) >= f.lv1 THEN 1 ELSE 0

\* アタック・ブロック可能な回復状態の Lv1 以上スピリット (ネクサス・疲労・Lv0 を除外)
ReadySpirits(p) == { f \in p.field : f.kind = "spirit" /\ ~f.exh /\ CardLevel(f) >= 1 }

\* ---------------- コスト軽減 (Rules.kt: fieldSymbolCounts / reductionFor / summonCost) ----------------
\* バトスピでは軽減に疲労は不要。疲労状態のスピリットや 0 コアのネクサス (Lv1) もシンボル数に含まれる
FieldSymCount(field, col) ==
  SumF([f \in field |-> IF CardLevel(f) >= 1 /\ f.col = col THEN f.sym ELSE 0], field)

\* 軽減量はカード記載の軽減シンボル数 (c.red[col]) が上限
Reduction(c, field) ==
  SumF([col \in Colors |-> Min(c.red[col], FieldSymCount(field, col))], Colors)

\* 軽減は強制 (過剰支払い不可)
SummonCost(c, field) == Max(0, c.cost - Reduction(c, field))

\* ---------------- コア供給元・支払い・配置・移動 ----------------
\* 取り出し可能な供給元 (リザーブ "R" と 1個以上のコアが置かれたフィールドカード)
CoreSrcs(p) == {"R"} \cup { f.id : f \in { q \in p.field : CardCores(q) > 0 } }
\* 移動先として指定可能な場所 (0コアのネクサスを含む全フィールドカードと "R")
CoreDsts(p) == {"R"} \cup { f.id : f \in p.field }

AvailN(p) ==
  [s \in CoreSrcs(p) |-> IF s = "R" THEN p.reserve.n ELSE (CHOOSE f \in p.field : f.id = s).cores.n]

AvailS(p) ==
  [s \in CoreSrcs(p) |-> IF s = "R" THEN p.reserve.s ELSE (CHOOSE f \in p.field : f.id = s).cores.s]

TotalAvail(p) == SumF(AvailN(p), CoreSrcs(p)) + SumF(AvailS(p), CoreSrcs(p))

MinPlace(c) == IF c.kind = "magic" THEN 0 ELSE c.lv1
MaxPlace(c, cost, p) == IF c.kind = "magic" THEN 0 ELSE TotalAvail(p) - cost

\* ソウルコアの使い方: 未使用 / コスト支払い / 召喚先への配置
SoulUses(cost, place, srcs, avS) ==
  { [src |-> "NONE", role |-> "none"] }
  \cup { [src |-> s, role |-> "pay"]   : s \in { x \in srcs : avS[x] > 0 /\ cost > 0 } }
  \cup { [src |-> s, role |-> "place"] : s \in { x \in srcs : avS[x] > 0 /\ place > 0 } }

\* 通常コアの pay/place 分担の重複を畳み込み、実質的な到達盤面が同一の選択肢を1つにまとめる (Rules.kt: playOptions)
PlaysForCard(c, verb, p) ==
  LET cost == SummonCost(c, p.field)
      srcs == CoreSrcs(p)
      avN  == AvailN(p)
      avS  == AvailS(p)
      minP == MinPlace(c)
      maxP == MaxPlace(c, cost, p)
  IN IF TotalAvail(p) < cost \/ maxP < minP THEN {}
     ELSE UNION {
       UNION {
         LET soulUsed == IF su.src = "NONE" THEN 0 ELSE 1
             needN    == cost + place - soulUsed
         IN IF needN < 0 THEN {}
            ELSE { [act |-> verb, card |-> c.id, cost |-> cost, place |-> place, takeN |-> takeN, soul |-> su]
                   : takeN \in DistsNRec(needN, srcs, avN) }
         : su \in SoulUses(cost, place, srcs, avS)
       }
       : place \in minP..maxP
     }

PlayVerb(c) == CASE c.kind = "spirit" -> "Summon" [] c.kind = "nexus" -> "PlaceNexus" [] OTHER -> "CastMagic"

\* メインステップではフラッシュマジックを含む全種別の手札が使用可能 (Rules.kt: enumerateAllPlays)
MainPlays(p)  == UNION { PlaysForCard(c, PlayVerb(c), p) : c \in p.hand }

\* フラッシュタイミングではフラッシュタイミングを持つマジックのみ使用可能
FlashPlays(p) == UNION { PlaysForCard(c, "CastFlash", p) : c \in { h \in p.hand : h.kind = "magic" /\ h.timing = "flash" } }

\* コア移動とソウルコア交換 (Rules.kt: coreMoveOptions)
CoreMovesFrom(p, s, avN, avS) ==
  UNION {
    UNION {
      { [act |-> "MoveCore", from |-> s, to |-> u, n |-> kn, s |-> ks]
        : ks \in { k \in 0..avS[s] : kn + k >= 1 } }
      : kn \in 0..avN[s]
    }
    : u \in CoreDsts(p) \ {s}
  }

CoreSwapsFrom(p, s, avN, avS) ==
  IF avS[s] = 0 THEN {}
  ELSE { [act |-> "SwapCore", from |-> s, to |-> u] : u \in { x \in CoreSrcs(p) \ {s} : avN[x] > 0 } }

CoreMoves(p) ==
  LET srcs == CoreSrcs(p)
      avN  == AvailN(p)
      avS  == AvailS(p)
  IN UNION { CoreMovesFrom(p, s, avN, avS) \cup CoreSwapsFrom(p, s, avN, avS) : s \in srcs }

\* ---------------- 11ステップ定義と局面別選択肢 (Model.kt / Rules.kt) ----------------
\* AI: 公式マニュアルにアタックステップ開始の独立手順はなく、アタック宣言から開始するため ATTACK_START を廃止
Steps == {"START","CORE","DRAW","REFRESH","MAIN","ATTACK_DECLARATION","FLASH_TIMING","BLOCK_DECLARATION","BATTLE_RESOLUTION","MAIN_2","END"}

Choices(step, activeP, oppP, chooserP, turn, format) ==
  CASE step \in {"START","CORE","DRAW","REFRESH","BATTLE_RESOLUTION","END"} -> { [act |-> "AutoAdvance"] }
    [] step = "MAIN" ->
         MainPlays(activeP) \cup CoreMoves(activeP) \cup { [act |-> IF turn = 1 THEN "GoEndStep" ELSE "GoAttackStep"] }
    [] step = "ATTACK_DECLARATION" ->
         { [act |-> "Attack", attacker |-> f.id] : f \in ReadySpirits(activeP) } \cup { [act |-> "EndAttackStep"] }
    [] step = "FLASH_TIMING" ->
         { [act |-> "PassFlash"] } \cup FlashPlays(chooserP)
    \* AI: ブロック宣言は防御側 (oppP) の選択。フラッシュはメインステップと2回のフラッシュタイミングのみ使用可能 (公式マニュアル) のため含めない
    [] step = "BLOCK_DECLARATION" ->
         { [act |-> "Block", blocker |-> o.id] : o \in ReadySpirits(oppP) } \cup { [act |-> "NoBlock"] }
    [] step = "MAIN_2" ->
         MainPlays(activeP) \cup CoreMoves(activeP) \cup { [act |-> "EndTurn"] }

\* ---------------- サンプル局面の選択肢と検証 (ASSUME / 盤面は BSField.tla) ----------------
\* サンプル局面の選択肢 (ターン2・スタンダード、フラッシュ開始時は防御側 SampleP2 が優先権を持つ)
SampleChoices(step) == Choices(step, SampleP1, SampleP2, SampleP2, 2, "STANDARD")

ASSUME FieldSymCount(SampleP1.field, "R") = 3
ASSUME Reduction(C_S_cost2, SampleP1.field) = 1
ASSUME Reduction(C_S_cost4, SampleP1.field) = 2
ASSUME Reduction(C_M_main1, SampleP1.field) = 0
ASSUME \E o \in MainPlays(SampleP1) : o.card = "M_flash"
ASSUME { f.id : f \in ReadySpirits(SampleP1) } = {"f1"}
ASSUME { f.id : f \in ReadySpirits(SampleP2) } = {"o1"}
\* AI: ブロック宣言の選択肢はブロック/ノーブロックのみ、防御側フラッシュはフラッシュタイミングで使用
ASSUME \A o \in SampleChoices("BLOCK_DECLARATION") : o.act \in {"Block", "NoBlock"}
ASSUME \E o \in SampleChoices("FLASH_TIMING") : o.act = "CastFlash" /\ o.card = "Opp_M_flash"

ASSUME \A s \in Steps : PrintT(<<s, Cardinality(SampleChoices(s))>>)
ASSUME \A s \in {"ATTACK_DECLARATION","FLASH_TIMING","BLOCK_DECLARATION"} : \A o \in SampleChoices(s) : PrintT(<<s, o>>)
ASSUME \A o \in SampleChoices("MAIN") : o.act \in {"GoAttackStep","MoveCore","SwapCore"} => PrintT(<<"MAIN", o>>)
ASSUME \A o \in SampleChoices("MAIN") : o.act \in {"Summon","PlaceNexus","CastMagic"} => PrintT(<<"MAIN", o.act, o.card, o.cost, o.place, o.takeN, o.soul>>)

\* ---------------- 状態遷移モデルと不変条件 ----------------
\* Lv0 になったカードをフィールドから消滅させ、載っていたコアをリザーブへ戻す (Rules.kt: resolveVanish)
ResolveVanish(p) ==
  LET vanished == { f \in p.field : CardLevel(f) = 0 }
      retN     == SumF([f \in vanished |-> f.cores.n], vanished)
      retS     == SumF([f \in vanished |-> f.cores.s], vanished)
  IN [p EXCEPT !.reserve = [n |-> p.reserve.n + retN, s |-> p.reserve.s + retS],
               !.field   = p.field \ vanished]

ApplyPlay(p, act) ==
  LET c        == CHOOSE x \in p.hand : x.id = act.card
      takenN(s) == IF s \in DOMAIN act.takeN THEN act.takeN[s] ELSE 0
      takenS(s) == IF act.soul.src = s THEN 1 ELSE 0
      payS     == IF act.soul.role = "pay" THEN 1 ELSE 0
      payN     == act.cost - payS
      placeS   == IF act.soul.role = "place" THEN 1 ELSE 0
      placeN   == act.place - placeS
      newRes   == [n |-> p.reserve.n - takenN("R"), s |-> p.reserve.s - takenS("R")]
      newTrash == [n |-> p.trash.n + payN, s |-> p.trash.s + payS]
      updField == { [f EXCEPT !.cores = [n |-> f.cores.n - takenN(f.id), s |-> f.cores.s - takenS(f.id)]] : f \in p.field }
      newCard  == [id |-> c.id, kind |-> c.kind, cores |-> [n |-> placeN, s |-> placeS], lv1 |-> c.lv1, sym |-> c.sym, col |-> c.col, bp |-> c.bp, exh |-> FALSE]
      allField == IF c.kind = "magic" THEN updField ELSE updField \cup {newCard}
  IN ResolveVanish([life |-> p.life, reserve |-> newRes, trash |-> newTrash, hand |-> p.hand \ {c}, field |-> allField])

ApplyMoveCore(p, act) ==
  LET dN(id) == (IF act.to = id THEN act.n ELSE 0) - (IF act.from = id THEN act.n ELSE 0)
      dS(id) == (IF act.to = id THEN act.s ELSE 0) - (IF act.from = id THEN act.s ELSE 0)
      newRes == [n |-> p.reserve.n + dN("R"), s |-> p.reserve.s + dS("R")]
      updField == { [f EXCEPT !.cores = [n |-> f.cores.n + dN(f.id), s |-> f.cores.s + dS(f.id)]] : f \in p.field }
  IN ResolveVanish([p EXCEPT !.reserve = newRes, !.field = updField])

ApplySwapCore(p, act) ==
  LET dN(id) == (IF act.from = id THEN 1 ELSE 0) - (IF act.to = id THEN 1 ELSE 0)
      dS(id) == (IF act.to = id THEN 1 ELSE 0) - (IF act.from = id THEN 1 ELSE 0)
      newRes == [n |-> p.reserve.n + dN("R"), s |-> p.reserve.s + dS("R")]
      updField == { [f EXCEPT !.cores = [n |-> f.cores.n + dN(f.id), s |-> f.cores.s + dS(f.id)]] : f \in p.field }
  IN ResolveVanish([p EXCEPT !.reserve = newRes, !.field = updField])

DestroySpirit(p, cid) ==
  LET targets == { f \in p.field : f.id = cid }
      retN    == SumF([f \in targets |-> f.cores.n], targets)
      retS    == SumF([f \in targets |-> f.cores.s], targets)
  IN [p EXCEPT !.reserve = [n |-> p.reserve.n + retN, s |-> p.reserve.s + retS],
               !.field   = p.field \ targets]

VARIABLES turn, format, step, active, chooser, flashPass, attacker, blocker, players, voidAdded, done
vars == <<turn, format, step, active, chooser, flashPass, attacker, blocker, players, voidAdded, done>>

Init ==
  /\ turn \in {1, 2}
  /\ format \in {"STANDARD", "ETERNAL"}
  /\ step = "START"
  /\ active = 1
  /\ chooser = 1
  /\ flashPass = 0
  /\ attacker = "NONE"
  /\ blocker = "NONE"
  /\ players = [id \in {1, 2} |-> IF id = 1 THEN InitP1 ELSE InitP2]
  /\ voidAdded = [id \in {1, 2} |-> 0]
  /\ done = FALSE

StepStart ==
  /\ step = "START"
  /\ step' = IF turn = 1 THEN "DRAW" ELSE "CORE"
  /\ UNCHANGED <<turn, format, active, chooser, flashPass, attacker, blocker, players, voidAdded, done>>

StepCore ==
  /\ step = "CORE"
  /\ players' = [players EXCEPT ![active].reserve.n = @ + 1]
  /\ voidAdded' = [voidAdded EXCEPT ![active] = @ + 1]
  /\ step' = "DRAW"
  /\ UNCHANGED <<turn, format, active, chooser, flashPass, attacker, blocker, done>>

StepDraw ==
  /\ step = "DRAW"
  /\ step' = "REFRESH"
  /\ UNCHANGED <<turn, format, active, chooser, flashPass, attacker, blocker, players, voidAdded, done>>

StepRefresh ==
  /\ step = "REFRESH"
  /\ LET p == players[active]
         newP == [p EXCEPT
                    !.reserve = [n |-> p.reserve.n + p.trash.n, s |-> p.reserve.s + p.trash.s],
                    !.trash   = [n |-> 0, s |-> 0],
                    !.field   = { [f EXCEPT !.exh = FALSE] : f \in p.field }]
     IN players' = [players EXCEPT ![active] = newP]
  /\ step' = "MAIN"
  /\ UNCHANGED <<turn, format, active, chooser, flashPass, attacker, blocker, voidAdded, done>>

StepMainLike(st) ==
  /\ step = st
  /\ \E act \in Choices(st, players[1], players[2], players[1], turn, format) :
       CASE act.act \in {"Summon", "PlaceNexus", "CastMagic"} ->
              /\ players' = [players EXCEPT ![active] = ApplyPlay(players[active], act)]
              /\ step' = st
         [] act.act = "MoveCore" ->
              /\ players' = [players EXCEPT ![active] = ApplyMoveCore(players[active], act)]
              /\ step' = st
         [] act.act = "SwapCore" ->
              /\ players' = [players EXCEPT ![active] = ApplySwapCore(players[active], act)]
              /\ step' = st
         [] act.act = "GoAttackStep" ->
              /\ step' = "ATTACK_DECLARATION"
              /\ UNCHANGED players
         [] OTHER ->
              /\ step' = "END"
              /\ UNCHANGED players
  /\ UNCHANGED <<turn, format, active, chooser, flashPass, attacker, blocker, voidAdded, done>>

StepAttackDecl ==
  /\ step = "ATTACK_DECLARATION"
  /\ \E act \in Choices("ATTACK_DECLARATION", players[1], players[2], players[1], turn, format) :
       IF act.act = "Attack" THEN
         /\ players' = [players EXCEPT ![1].field = { IF f.id = act.attacker THEN [f EXCEPT !.exh = TRUE] ELSE f : f \in players[1].field }]
         /\ attacker' = act.attacker
         /\ blocker' = "NONE"
         /\ step' = "FLASH_TIMING"
         /\ chooser' = 2
         /\ flashPass' = 0
       ELSE
         /\ step' = IF format = "STANDARD" THEN "MAIN_2" ELSE "END"
         /\ chooser' = 1
         /\ UNCHANGED <<players, attacker, blocker, flashPass>>
  /\ UNCHANGED <<turn, format, active, voidAdded, done>>

StepFlash ==
  /\ step = "FLASH_TIMING"
  /\ \E act \in Choices("FLASH_TIMING", players[1], players[2], players[chooser], turn, format) :
       IF act.act = "CastFlash" THEN
         /\ players' = [players EXCEPT ![chooser] = ApplyPlay(players[chooser], act)]
         /\ flashPass' = 0
         /\ chooser' = 3 - chooser
         /\ step' = "FLASH_TIMING"
       ELSE
         /\ UNCHANGED players
         /\ IF flashPass = 0 THEN
              /\ flashPass' = 1
              /\ chooser' = 3 - chooser
              /\ step' = "FLASH_TIMING"
            ELSE
              /\ flashPass' = 0
              /\ IF blocker = "NONE" THEN
                   /\ step' = "BLOCK_DECLARATION"
                   /\ chooser' = 2
                 ELSE
                   /\ step' = "BATTLE_RESOLUTION"
                   /\ chooser' = 1
  /\ UNCHANGED <<turn, format, active, attacker, blocker, voidAdded, done>>

StepBlockDecl ==
  /\ step = "BLOCK_DECLARATION"
  /\ \E act \in Choices("BLOCK_DECLARATION", players[1], players[2], players[2], turn, format) :
       CASE act.act = "Block" ->
              /\ players' = [players EXCEPT ![2].field = { IF f.id = act.blocker THEN [f EXCEPT !.exh = TRUE] ELSE f : f \in players[2].field }]
              /\ blocker' = act.blocker
              /\ step' = "FLASH_TIMING"
              /\ chooser' = 2
              /\ flashPass' = 0
              /\ UNCHANGED attacker
         \* AI: ブロックなしは第2フラッシュを飛ばしバトル解決へ (ライフ減少はバトル解決で行う / 公式マニュアル)
         [] OTHER ->
              /\ UNCHANGED <<players, attacker, blocker>>
              /\ step' = "BATTLE_RESOLUTION"
              /\ chooser' = 1
              /\ flashPass' = 0
  /\ UNCHANGED <<turn, format, active, voidAdded, done>>

\* AI: ブロックなし → アタッカーのシンボル数だけライフ減少 (コアはリザーブへ)、ブロックあり → BP比較
\* AI: ブロック後にブロッカーが場を離れてもブロック成立扱いでライフは減らない (公式マニュアル)
StepBattleRes ==
  /\ step = "BATTLE_RESOLUTION"
  /\ LET attSet == { f \in players[1].field : f.id = attacker }
         blkSet == { f \in players[2].field : f.id = blocker }
         dmg    == IF attSet = {} THEN 0 ELSE Min((CHOOSE f \in attSet : TRUE).sym, players[2].life)
     IN IF blocker = "NONE" THEN
          /\ players' = [players EXCEPT ![2].life = @ - dmg, ![2].reserve.n = @ + dmg]
          /\ step' = IF players[2].life - dmg = 0 THEN "END" ELSE "ATTACK_DECLARATION"
        ELSE
          /\ step' = "ATTACK_DECLARATION"
          /\ IF attSet # {} /\ blkSet # {} THEN
               LET att == CHOOSE f \in attSet : TRUE
                   blk == CHOOSE f \in blkSet : TRUE
               IN CASE att.bp > blk.bp -> players' = [players EXCEPT ![2] = DestroySpirit(players[2], blocker)]
                    [] att.bp < blk.bp -> players' = [players EXCEPT ![1] = DestroySpirit(players[1], attacker)]
                    [] OTHER             -> players' = [players EXCEPT ![1] = DestroySpirit(players[1], attacker),
                                                                       ![2] = DestroySpirit(players[2], blocker)]
             ELSE
               UNCHANGED players
  /\ attacker' = "NONE"
  /\ blocker' = "NONE"
  /\ flashPass' = 0
  /\ chooser' = 1
  /\ UNCHANGED <<turn, format, active, voidAdded, done>>

StepEnd ==
  /\ step = "END"
  /\ ~done
  /\ done' = TRUE
  /\ UNCHANGED <<turn, format, step, active, chooser, flashPass, attacker, blocker, players, voidAdded>>

StutterDone ==
  /\ done
  /\ UNCHANGED vars

Next ==
  \/ StepStart \/ StepCore \/ StepDraw \/ StepRefresh
  \/ StepMainLike("MAIN") \/ StepAttackDecl
  \/ StepFlash \/ StepBlockDecl \/ StepBattleRes
  \/ StepMainLike("MAIN_2") \/ StepEnd \/ StutterDone

Spec == Init /\ [][Next]_vars

\* ---------------- 不変条件 ----------------
TotalNormal(p) == p.life + p.reserve.n + p.trash.n + SumF([f \in p.field |-> f.cores.n], p.field)
TotalSoul(p)   == p.reserve.s + p.trash.s + SumF([f \in p.field |-> f.cores.s], p.field)

TypeOK ==
  /\ turn \in {1, 2}
  /\ format \in {"STANDARD", "ETERNAL"}
  /\ step \in Steps
  /\ active \in {1, 2}
  /\ chooser \in {1, 2}
  /\ flashPass \in 0..2
  /\ attacker \in {"NONE"} \cup CardIds
  /\ blocker \in {"NONE"} \cup CardIds
  /\ done \in BOOLEAN
  /\ voidAdded \in [{1, 2} -> 0..1]
  /\ \A id \in {1, 2} :
       /\ players[id].life \in 0..5
       /\ players[id].reserve.n \in 0..10
       /\ players[id].reserve.s \in 0..1
       /\ players[id].trash.n \in 0..10
       /\ players[id].trash.s \in 0..1
       /\ \A f \in players[id].field :
            f.kind \in {"spirit", "nexus"} /\ f.cores.n \in 0..10 /\ f.cores.s \in 0..1 /\ f.exh \in BOOLEAN

CoreConservation ==
  LET initN == [id \in {1, 2} |-> IF id = 1 THEN TotalNormal(InitP1) ELSE TotalNormal(InitP2)]
  IN \A id \in {1, 2} :
       TotalNormal(players[id]) = initN[id] + voidAdded[id] /\ TotalSoul(players[id]) = 1

ChooserInvariant ==
  /\ (step = "BLOCK_DECLARATION" => chooser = 2)
  /\ (step \in {"MAIN", "ATTACK_DECLARATION", "MAIN_2"} => chooser = active)

FirstTurnInvariant ==
  turn = 1 => step \notin {"CORE", "ATTACK_DECLARATION", "FLASH_TIMING", "BLOCK_DECLARATION", "BATTLE_RESOLUTION", "MAIN_2"}

FormatInvariant ==
  format = "ETERNAL" => step # "MAIN_2"

NoVanishedOnField ==
  \A id \in {1, 2} : \A f \in players[id].field : CardLevel(f) >= 1

BattleInvariant ==
  /\ (step = "BLOCK_DECLARATION" => attacker # "NONE" /\ blocker = "NONE")
  /\ (step = "BATTLE_RESOLUTION" => attacker # "NONE")
  /\ (step \in {"MAIN", "MAIN_2", "END"} => attacker = "NONE" /\ blocker = "NONE")
====
