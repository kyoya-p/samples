---- MODULE BSCardRules ----
\* AI: カード固有ルールのまとめ (TLA+ 単独定義)。各カードのルールは BSCard_<カード番号>.tla に1カード1ファイルで定義する。AI 生成。
EXTENDS BSCard_26RSD03_001,   \* フラッティ          (フラッシュ召喚)
        BSCard_26RSD03_002,   \* パッファー          (召喚時: ボイド→トラッシュ +1コア)
        BSCard_26RSD03_003,   \* ラスヘッド          (召喚時: コスト4以下疲労、Lv2 アタック中 BP+2000)
        BSCard_26RSD03_006,   \* 海幻コエラ＝カンサス (召喚時: コアを置く→回復)
        BSCard_26RSD03_007,   \* ガリザロト          (アタック時: 疲労ブロック強制、Lv2 アタック中 BP+2000)
        BSCard_26RSD03_008,   \* 重顎ドロゴリアス    (アタック中 BP+1000×甲魚、Lv2 アタック時: コスト3以下疲労)
        BSCard_26RSD03_009,   \* 透笠オリンディアス  (召喚時: 3枚オープン→甲魚召喚/配置、ブロック時: 疲労)
        BSCard_26RSD03_010,   \* 最奥：緑淵深        (アタック中甲魚オーラ BP+1000、【起動：メイン】)
        BSCard_26RSD03_011,   \* 水泡群域            (配置時: 疲労、メインステップ開始時: コアブースト)
        BSCard_26RSD03_013,   \* ボルテクスシェイブ  (フラッシュマジック: 疲労)
        BSCard_26RSD03_014,   \* テンタクルアタック  (《ソウルマジック：緑》・重疲労)
        BSCard_26RSD03_X01,   \* 甲手スクィード      (召喚時: 重疲労、Lv2 バトル終了時: 回復)
        BSCard_26RSD03_X02    \* 深巣ダンテクレオ    (【起動：フラッシュ】)

\* 未解決効果の選択肢 (他の選択肢より先に解決する)
PendingChoices ==
  RasheadPending \cup SqueedPending \cup CoelaPending \cup OlyndPending \cup BubblePending \cup VortexPending \cup TentaclePending

\* ステップ開始時効果の選択肢 (メインステップで他の選択肢より先に解決する)
StepStartChoices == BubbleStepStart

\* 通常の選択肢に加わるカード固有の選択肢
CardChoices ==
  FlattyChoices \cup DanteChoices \cup GariChoices \cup DrogoChoices \cup DeepChoices \cup TentacleSoulMagic

\* カード固有の選択肢により置き換えられる通常の選択肢
CardReplaced == GariReplaced \cup DrogoReplaced

\* 召喚・アタック・ブロック・マジック使用後のトリガ (<<event, key, effectCmd>>)
CardTriggers ==
  PufferTrigger \cup RasheadTriggers \cup CoelaTrigger \cup GariAttackTriggers \cup DrogoAttackTriggers
  \cup DeepAuraTriggers \cup SqueedTriggers \cup BubbleTrigger \cup OlyndTriggers
  \cup VortexTrigger \cup TentacleTrigger
====
