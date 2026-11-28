---- MODULE BSCard_26RSD03_001 ----
\* AI: [26RSD03-001] フラッティ のカード固有ルール。AI 生成。根拠: engine/src/cards/26RSD03-001.kt enumerateFlashActions
\*   [フラッシュ]『相手のアタックステップ』手札のこのカードは、召喚コストの支払いと上に置くコアを
\*   リザーブから使用して召喚できる。
\* 選択肢: <<"CARD_FLASH_SUMMON", 手札index, コスト, 配置コア数, {<<"Reserve", 通常コア数>>}, ソウルコア供給元, 使い方>>
EXTENDS BSCardCommon

FlattyNo == "26RSD03-001"

FlattyChoices ==
  IF StepName = "FLASH_TIMING" /\ ~ActiveIsP
  THEN UNION { PlaysFrom("CARD_FLASH_SUMMON", h, P, {"Reserve"}) : h \in HandOf(FlattyNo) }
  ELSE {}
====
