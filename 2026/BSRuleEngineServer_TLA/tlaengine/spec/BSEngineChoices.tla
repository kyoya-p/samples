---- MODULE BSEngineChoices ----
\* AI: BSRuleEngineServer_TLA の局面別選択肢列挙 (TLC で評価するトップモジュール)。AI 生成。
\* AI: 基本ルール BSEngineRules.tla とカード固有ルール BSCardRules.tla を合成し、ASSUME 内の PrintT で選択肢とトリガを出力する。
EXTENDS BSCardRules

\* 解決しなければならない効果 (オープン時手札追加 → 未解決効果 → ステップ開始時効果) があればそれだけを選ぶ。
\* 無ければ基本ルールの選択肢 (カード効果で置き換えられるものを除く) とカード固有の選択肢
OpenToHandChoices == { ch \in PendingChoices : ch[1] = "CARD_PENDING_EFFECT" /\ ch[3] = "OPENED_TO_HAND" }
Choices ==
  IF OpenToHandChoices # {} THEN OpenToHandChoices
  ELSE IF PendingChoices # {} THEN PendingChoices
  ELSE IF StepName \in {"MAIN", "MAIN_2"} /\ StepStartChoices # {} THEN StepStartChoices
  ELSE (BaseChoices \ CardReplaced) \cup CardChoices

\* ---------------- 出力 (tlaengine が "BSCOUNT" / "BSCHOICE" / "BSTRIGGER" の行を解析する) ----------------
ASSUME PrintT(<<"BSCOUNT", Cardinality(Choices)>>)
ASSUME \A ch \in Choices : PrintT(<<"BSCHOICE", ch>>)
ASSUME \A tr \in CardTriggers : PrintT(<<"BSTRIGGER", tr>>)

\* TLC 起動用の最小の状態機械 (列挙自体は上の ASSUME で完了する)
VARIABLE dummy
Init == dummy = 0
Next == UNCHANGED dummy
====
