---- MODULE BSCardCommon ----
\* AI: カード固有ルール (BSCard_<カード番号>.tla) が共通で使う定義。AI 生成。
\* AI: 系統名は ASCII で書き出す ("sys:" + 文字コード16進、tlaengine の systemTag)。
EXTENDS BSEngineRules

Kogyo == "sys:7532,9b5a"   \* 系統「甲魚」

\* 手札のカード番号 no の (同名の先頭の) カード
HandOf(no) == { x \in HandFirst(P) : x.cardNo = no }

\* フィールドのカード番号 no のカード
FieldOf(no) == { f \in P.field : f.cardNo = no }

\* 〔ターン1回〕等の使用済み記録 (Kotlin の usedOncePerTurnEffects のキー) にないか
NotUsed(key) == key \notin UsedOnce
====
