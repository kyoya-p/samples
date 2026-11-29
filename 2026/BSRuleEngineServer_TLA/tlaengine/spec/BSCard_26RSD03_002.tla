---- MODULE BSCard_26RSD03_002 ----
\* AI: [26RSD03-002] パッファー のカード固有ルール (TLA+ 単独定義)。AI 生成。
\*   [Lv1-2]『召喚時』ボイドからコア1個を自分のトラッシュに置く。
EXTENDS BSCardCommon

PufferNo == "26RSD03-002"

PufferTrigger == { <<"SUMMON", PufferNo, "VOID_CORE:Trash:1">> }
====
