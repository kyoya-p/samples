---- MODULE BSField ----
\* バトルスピリッツ 色・カード・サンプル局面・初期盤面定義 (BSChoices から参照)
EXTENDS Integers

Colors == {"R", "B"}
RedReq(r, b) == [R |-> r, B |-> b]
CardIds == {"S_cost2", "S_cost4", "N_cost2", "M_main1", "M_flash", "Opp_M_flash", "f1", "f2", "n1", "o1", "o2", "on1"}

\* ---------------- カード定義 ----------------
C_S_cost2   == [id |-> "S_cost2",     kind |-> "spirit", cost |-> 2, red |-> RedReq(1, 0), lv1 |-> 1, sym |-> 1, col |-> "R", bp |-> 2000, timing |-> "-"]
C_S_cost4   == [id |-> "S_cost4",     kind |-> "spirit", cost |-> 4, red |-> RedReq(2, 0), lv1 |-> 1, sym |-> 1, col |-> "R", bp |-> 4000, timing |-> "-"]
C_N_cost2   == [id |-> "N_cost2",     kind |-> "nexus",  cost |-> 2, red |-> RedReq(1, 0), lv1 |-> 0, sym |-> 1, col |-> "R", bp |-> 0,    timing |-> "-"]
C_M_main1   == [id |-> "M_main1",     kind |-> "magic",  cost |-> 1, red |-> RedReq(0, 0), lv1 |-> 0, sym |-> 0, col |-> "R", bp |-> 0,    timing |-> "main"]
C_M_flash   == [id |-> "M_flash",     kind |-> "magic",  cost |-> 1, red |-> RedReq(0, 0), lv1 |-> 0, sym |-> 0, col |-> "R", bp |-> 0,    timing |-> "flash"]
C_Opp_flash == [id |-> "Opp_M_flash", kind |-> "magic",  cost |-> 2, red |-> RedReq(0, 1), lv1 |-> 0, sym |-> 0, col |-> "B", bp |-> 0,    timing |-> "flash"]

\* ---------------- サンプル局面盤面 ----------------
SampleP1 == [
  life    |-> 5,
  reserve |-> [n |-> 2, s |-> 1],
  trash   |-> [n |-> 0, s |-> 0],
  hand    |-> {C_S_cost2, C_S_cost4, C_N_cost2, C_M_main1, C_M_flash},
  field   |-> {
    [id |-> "f1", kind |-> "spirit", cores |-> [n |-> 2, s |-> 0], lv1 |-> 1, sym |-> 1, col |-> "R", bp |-> 2000, exh |-> FALSE],
    [id |-> "f2", kind |-> "spirit", cores |-> [n |-> 1, s |-> 0], lv1 |-> 1, sym |-> 1, col |-> "R", bp |-> 1000, exh |-> TRUE],
    [id |-> "n1", kind |-> "nexus",  cores |-> [n |-> 0, s |-> 0], lv1 |-> 0, sym |-> 1, col |-> "R", bp |-> 0,    exh |-> FALSE]
  }
]

SampleP2 == [
  life    |-> 5,
  reserve |-> [n |-> 1, s |-> 1],
  trash   |-> [n |-> 0, s |-> 0],
  hand    |-> {C_Opp_flash},
  field   |-> {
    [id |-> "o1",  kind |-> "spirit", cores |-> [n |-> 2, s |-> 0], lv1 |-> 1, sym |-> 1, col |-> "B", bp |-> 3000, exh |-> FALSE],
    [id |-> "o2",  kind |-> "spirit", cores |-> [n |-> 1, s |-> 0], lv1 |-> 1, sym |-> 1, col |-> "B", bp |-> 1000, exh |-> TRUE],
    [id |-> "on1", kind |-> "nexus",  cores |-> [n |-> 0, s |-> 0], lv1 |-> 0, sym |-> 1, col |-> "B", bp |-> 0,    exh |-> FALSE]
  }
]

\* ---------------- 状態遷移モデル用 初期盤面 ----------------
InitP1 == [
  life    |-> 2,
  reserve |-> [n |-> 0, s |-> 1],
  trash   |-> [n |-> 1, s |-> 0],
  hand    |-> {C_S_cost2, C_M_flash},
  field   |-> {
    [id |-> "f1", kind |-> "spirit", cores |-> [n |-> 1, s |-> 0], lv1 |-> 1, sym |-> 1, col |-> "R", bp |-> 2000, exh |-> TRUE],
    [id |-> "n1", kind |-> "nexus",  cores |-> [n |-> 0, s |-> 0], lv1 |-> 0, sym |-> 1, col |-> "R", bp |-> 0,    exh |-> FALSE]
  }
]

InitP2 == [
  life    |-> 2,
  reserve |-> [n |-> 1, s |-> 1],
  trash   |-> [n |-> 0, s |-> 0],
  hand    |-> {C_Opp_flash},
  field   |-> {
    [id |-> "o1",  kind |-> "spirit", cores |-> [n |-> 2, s |-> 0], lv1 |-> 1, sym |-> 1, col |-> "B", bp |-> 3000, exh |-> FALSE],
    [id |-> "on1", kind |-> "nexus",  cores |-> [n |-> 0, s |-> 0], lv1 |-> 0, sym |-> 1, col |-> "B", bp |-> 0,    exh |-> FALSE]
  }
]
====
