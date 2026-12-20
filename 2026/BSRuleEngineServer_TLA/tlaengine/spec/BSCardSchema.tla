---- MODULE BSCardSchema ----
\* AI: バトルスピリッツ公式ルール (総合ルール第2章「カードの情報」/ ルールマニュアル「カードの見方」) に基づく券面情報スキーマ。
\*   公式ルールに記載のある要素のみを保持し、UI専用フラグ (attackIcon 等) は含めない。
\* AI: 各カードは tlaengine/spec/BSCard_<カード番号(ハイフン→_)>.tla の1ファイルで完結する。
\*   必須: CardInfo == [ ... ] と Invariant == CardInfoInvariant(CardInfo) / ASSUME Invariant
\*   任意フック (必要なものだけ定義。BSCardRules は tlaengine が自動生成する):
\*     Pending   (未解決効果の選択肢)
\*     StepStart (ステップ開始時効果の選択肢)
\*     Choices   (通常選択肢に追加するカード固有選択肢)
\*     Replaced  (置き換えられる通常選択肢)
\*     Triggers  (召喚・アタック・ブロック・マジック使用・回復後のトリガ)
EXTENDS Naturals, Sequences, FiniteSets

CardColors == { "RED", "PURPLE", "GREEN", "WHITE", "YELLOW", "BLUE" }
SymbolColors == CardColors \cup { "GOD", "ALL" }
CardCategories == { "SPIRIT", "NEXUS", "MAGIC", "BRAVE", "ULTIMATE" }
EffectTimings == { "MAIN", "FLASH" }

CardInfoFields == {
  "cardNo",           \* カードナンバー (例: "26RSD03-001")
  "name",             \* カード名・日本語必須 (総合ルール 2-1)
  "category",         \* カテゴリ (総合ルール 2-5)
  "colors",           \* 色・属性 (総合ルール 2-4)
  "cost",             \* コスト (総合ルール 2-2)
  "reductionSymbols", \* 軽減シンボル色列 (総合ルール 2-3)
  "symbols",          \* シンボル色列 (総合ルール 2-10)
  "systems",          \* 系統・日本語文字列集合 (総合ルール 2-6)
  "lvCosts",          \* Lv維持コア列 (総合ルール 2-7, 2-8, 3-2-5-4, 3-3-3-3)
  "lvBps",            \* Lv別BP列 (総合ルール 2-9)
  "timings",          \* 効果発揮タイミング表記 [メイン]/[フラッシュ] (総合ルール 3-4, 8-1)
  "keywords"          \* キーワード能力表記 《真界放》《ソウルマジック：…》《継召》等
}

AsciiChars == {
  " ", "!", "\"", "#", "$", "%", "&", "'", "(", ")", "*", "+", ",", "-", ".", "/",
  "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", ":", ";", "<", "=", ">", "?",
  "@", "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O",
  "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "[", "\\", "]", "^", "_",
  "`", "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", "n", "o",
  "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z", "{", "|", "}", "~"
}

\* 非空かつ日本語(非ASCII文字)を含む文字列か検査 (仮置きASCII文字列を弾く)
HasNonAscii(s) ==
  /\ s \in STRING
  /\ Len(s) >= 1
  /\ \E i \in 1..Len(s) : SubSeq(s, i, i) \notin AsciiChars

\* 無限集合 Seq(S) を列挙せずに列の要素型を検査
IsSeqOf(seq, S) ==
  /\ DOMAIN seq = 1..Len(seq)
  /\ \A i \in 1..Len(seq) : seq[i] \in S

\* カード名参照効果用ヘルパー: カード名に指定文字列 sub を含むか (総合ルール 2-1)
NameContains(c, sub) ==
  /\ Len(sub) <= Len(c.name)
  /\ \E i \in 1..(Len(c.name) - Len(sub) + 1) : SubSeq(c.name, i, i + Len(sub) - 1) = sub

CardInfoInvariant(c) ==
  /\ DOMAIN c = CardInfoFields
  /\ c.cardNo \in STRING /\ Len(c.cardNo) >= 1
  /\ HasNonAscii(c.name)
  /\ c.category \in CardCategories
  /\ \A col \in c.colors : col \in CardColors
  /\ c.cost \in Nat
  /\ IsSeqOf(c.reductionSymbols, SymbolColors)
  /\ Len(c.reductionSymbols) <= c.cost
  /\ IsSeqOf(c.symbols, SymbolColors)
  /\ \A sys \in c.systems : HasNonAscii(sys)
  /\ IsSeqOf(c.lvCosts, Nat)
  /\ IsSeqOf(c.lvBps, Nat)
  /\ \A i \in 1..Len(c.lvCosts) : \A j \in 1..Len(c.lvCosts) :
       (i < j /\ c.lvCosts[j] > 0) => c.lvCosts[i] < c.lvCosts[j]
  /\ (c.category = "SPIRIT" =>
       /\ Len(c.lvCosts) >= 1 /\ c.lvCosts[1] >= 1
       /\ Len(c.lvBps) = Len(c.lvCosts)
       /\ \A i \in 1..Len(c.lvBps) : c.lvBps[i] > 0)
  /\ (c.category = "NEXUS" =>
       /\ Len(c.lvCosts) >= 1 /\ c.lvCosts[1] = 0
       /\ Len(c.lvBps) = 0)
  /\ (c.category = "MAGIC" =>
       /\ Len(c.lvCosts) = 0 /\ Len(c.lvBps) = 0 /\ Len(c.symbols) = 0
       /\ c.timings # {})
  /\ (c.category = "BRAVE" =>
       /\ Len(c.lvCosts) >= 1 /\ c.lvCosts[1] >= 1
       /\ Len(c.lvBps) >= 1)
  /\ \A tm \in c.timings : tm \in EffectTimings
  /\ \A kw \in c.keywords : HasNonAscii(kw)

====
