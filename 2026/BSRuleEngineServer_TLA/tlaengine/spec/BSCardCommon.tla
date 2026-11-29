---- MODULE BSCardCommon ----
\* AI: カード固有ルール (BSCard_<カード番号>.tla) が共通で使う定義。AI 生成。
\* AI: 系統名は日本語文字列をそのまま使う (例: "甲魚" \in f.systems)。新しい系統の追加時も BSCardCommon.tla の変更は不要。
EXTENDS BSEngineRules

Kogyo   == "甲魚"
Indida  == "インディーダ"
Yusei   == "遊精"
Kenzoku == "眷属"
Teio    == "締皇"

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
====
