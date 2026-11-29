---- MODULE BSPlaymatUI ----
\* AI: Web UI (server/web/playmat2.html) の状態機械と不変条件の TLA+ 仕様。AI 生成。
\* AI: 根拠: playmat2.html (pendingSummon / selectedCoreMoveSource / selectedCard / #card-effect-popover / #board-edit-dialog / keydown)。
EXTENDS Integers, FiniteSets

CONSTANTS MaxCost, MaxCores

Phases == {"MAIN", "ATTACK", "FLASH", "BLOCK", "MANDATORY", "GAME_OVER"}
Cards  == {"NONE", "HAND_1", "HAND_2", "FIELD_1"}
Kinds  == {"NONE", "SPIRIT", "NEXUS", "MAGIC"}

VARIABLES
  phase,
  selectedCard,
  popoverOpen,
  popoverPhase,
  coreMoveOpen,
  coreMoveMode,
  coreMoveN,
  coreMoveS,
  pendingActive,
  pendingKind,
  pendingStep,
  pendingReqPay,
  pendingPay,
  pendingReqPlace,
  pendingPlace,
  boardEditOpen,
  stepEndIllegal,
  confirmIllegal

vars == <<
  phase, selectedCard, popoverOpen, popoverPhase,
  coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
  pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
  boardEditOpen, stepEndIllegal, confirmIllegal
>>

PendingBothComplete ==
  pendingActive /\ pendingPay = pendingReqPay /\ pendingPlace >= pendingReqPlace

ClearPending ==
  /\ pendingActive'   = FALSE
  /\ pendingKind'     = "NONE"
  /\ pendingStep'     = 1
  /\ pendingReqPay'   = 0
  /\ pendingPay'      = 0
  /\ pendingReqPlace' = 0
  /\ pendingPlace'    = 0

KeepPending == UNCHANGED <<pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace>>

ClearCoreMove ==
  /\ coreMoveOpen' = FALSE
  /\ coreMoveMode' = "move"
  /\ coreMoveN'    = 0
  /\ coreMoveS'    = 0

KeepCoreMove == UNCHANGED <<coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS>>

ClearPopover ==
  /\ popoverOpen'  = FALSE
  /\ popoverPhase' = "NONE"

Init ==
  /\ phase           = "MAIN"
  /\ selectedCard    = "NONE"
  /\ popoverOpen     = FALSE
  /\ popoverPhase    = "NONE"
  /\ coreMoveOpen    = FALSE
  /\ coreMoveMode    = "move"
  /\ coreMoveN       = 0
  /\ coreMoveS       = 0
  /\ pendingActive   = FALSE
  /\ pendingKind     = "NONE"
  /\ pendingStep     = 1
  /\ pendingReqPay   = 0
  /\ pendingPay      = 0
  /\ pendingReqPlace = 0
  /\ pendingPlace    = 0
  /\ boardEditOpen   = FALSE
  /\ stepEndIllegal  = FALSE
  /\ confirmIllegal  = FALSE

\* ---------------- カードクリック・ポップオーバー ----------------
ClickHandCard(h) ==
  /\ h \in {"HAND_1", "HAND_2"}
  /\ ~boardEditOpen
  /\ phase \in {"MAIN", "FLASH"}
  /\ IF pendingActive THEN
       /\ ClearPending
       /\ selectedCard' = h
       /\ ClearPopover
       /\ KeepCoreMove
       /\ UNCHANGED <<phase, boardEditOpen, stepEndIllegal, confirmIllegal>>
     ELSE
       /\ KeepPending
       /\ selectedCard' = h
       /\ popoverOpen'  = (phase = "MAIN")
       /\ popoverPhase' = IF phase = "MAIN" THEN phase ELSE "NONE"
       /\ ClearCoreMove
       /\ UNCHANGED <<phase, boardEditOpen, stepEndIllegal, confirmIllegal>>

ClickFieldCard ==
  /\ ~boardEditOpen
  /\ ~pendingActive
  /\ phase \in {"MAIN", "ATTACK", "FLASH", "BLOCK", "MANDATORY"}
  /\ IF phase = "MANDATORY" THEN
       /\ phase'        = "MAIN"
       /\ selectedCard' = "NONE"
       /\ ClearPopover
       /\ ClearCoreMove
       /\ KeepPending
       /\ UNCHANGED <<boardEditOpen, stepEndIllegal, confirmIllegal>>
     ELSE
       /\ selectedCard' = "FIELD_1"
       /\ popoverOpen'  = TRUE
       /\ popoverPhase' = phase
       /\ ClearCoreMove
       /\ KeepPending
       /\ UNCHANGED <<phase, boardEditOpen, stepEndIllegal, confirmIllegal>>

ClosePopover ==
  /\ popoverOpen
  /\ ~boardEditOpen
  /\ ClearPopover
  /\ UNCHANGED <<phase, selectedCard, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

\* ---------------- コア移動パネル (#core-move-panel) ----------------
OpenCoreMove ==
  /\ phase = "MAIN"
  /\ ~boardEditOpen
  /\ ~pendingActive
  /\ ClearPopover
  /\ coreMoveOpen' = TRUE
  /\ coreMoveMode' = "move"
  /\ coreMoveN'    = 1
  /\ coreMoveS'    = 0
  /\ KeepPending
  /\ UNCHANGED <<phase, selectedCard, boardEditOpen, stepEndIllegal, confirmIllegal>>

CoreMoveSetN(n) ==
  /\ n \in 0..MaxCores
  /\ coreMoveOpen
  /\ ~pendingActive
  /\ ~boardEditOpen
  /\ coreMoveN' = n
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveS,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

CoreMoveToggleSoul ==
  /\ coreMoveOpen
  /\ ~pendingActive
  /\ ~boardEditOpen
  /\ coreMoveS' = 1 - coreMoveS
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

CoreMoveToggleMode ==
  /\ coreMoveOpen
  /\ ~pendingActive
  /\ ~boardEditOpen
  /\ coreMoveMode' = IF coreMoveMode = "move" THEN "swap" ELSE "move"
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

CoreMoveExecute ==
  /\ coreMoveOpen
  /\ ~pendingActive
  /\ ~boardEditOpen
  /\ coreMoveMode = "swap" \/ coreMoveN + coreMoveS >= 1
  /\ ClearCoreMove
  /\ KeepPending
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, boardEditOpen, stepEndIllegal, confirmIllegal>>

CoreMoveCancel ==
  /\ coreMoveOpen
  /\ ~pendingActive
  /\ ~boardEditOpen
  /\ ClearCoreMove
  /\ KeepPending
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, boardEditOpen, stepEndIllegal, confirmIllegal>>

\* ---------------- 仮召喚・仮配置・マジック HUD (pendingSummon) ----------------
StartPending(kind, reqPay) ==
  /\ reqPay \in 0..MaxCost
  /\ ~boardEditOpen
  /\ (phase = "MAIN" /\ kind \in {"SPIRIT", "NEXUS", "MAGIC"}) \/ (phase = "FLASH" /\ kind = "MAGIC")
  /\ LET initPay  == IF reqPay > 0 THEN 1 ELSE 0
         initReqP == IF kind = "SPIRIT" THEN 1 ELSE 0
         initStep == IF kind # "MAGIC" /\ initPay = reqPay THEN 2 ELSE 1
     IN
       /\ pendingActive'   = TRUE
       /\ pendingKind'     = kind
       /\ pendingReqPay'   = reqPay
       /\ pendingPay'      = initPay
       /\ pendingReqPlace' = initReqP
       /\ pendingPlace'    = 0
       /\ pendingStep'     = initStep
       /\ ClearPopover
       /\ ClearCoreMove
       /\ UNCHANGED <<phase, selectedCard, boardEditOpen, stepEndIllegal, confirmIllegal>>

PendingAddPay ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ pendingPay < pendingReqPay
  /\ pendingPay' = pendingPay + 1
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

PendingRemovePay ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ pendingPay > 0
  /\ pendingPay'  = pendingPay - 1
  /\ pendingStep' = 1
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingReqPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

PendingGoStep2 ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ pendingStep = 1
  /\ pendingPay = pendingReqPay
  /\ pendingKind # "MAGIC"
  /\ pendingStep' = 2
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

PendingGoStep1 ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ pendingStep = 2
  /\ pendingStep' = 1
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

PendingAddPlace ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ pendingKind # "MAGIC"
  /\ pendingPlace < MaxCores
  /\ pendingPlace' = pendingPlace + 1
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

PendingRemovePlace ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ pendingKind # "MAGIC"
  /\ pendingPlace > 0
  /\ pendingPlace' = pendingPlace - 1
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

\* AI: #btn-pending-confirm は PendingBothComplete のときだけ enabled (disabled 時は押せない)
PendingConfirm ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ PendingBothComplete
  /\ ClearPending
  /\ selectedCard' = "NONE"
  /\ ClearPopover
  /\ UNCHANGED <<phase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

PendingCancel ==
  /\ pendingActive
  /\ ~boardEditOpen
  /\ ClearPending
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 boardEditOpen, stepEndIllegal, confirmIllegal>>

\* ---------------- キー操作・背景クリック ----------------
PressEscape ==
  IF boardEditOpen THEN
    /\ boardEditOpen' = FALSE
    /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                   pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                   stepEndIllegal, confirmIllegal>>
  ELSE IF popoverOpen THEN ClosePopover
  ELSE IF coreMoveOpen THEN CoreMoveCancel
  ELSE IF pendingActive THEN PendingCancel
  ELSE UNCHANGED vars

PressSpace ==
  IF boardEditOpen \/ coreMoveOpen THEN
    UNCHANGED vars
  ELSE IF pendingActive THEN
    IF PendingBothComplete THEN PendingConfirm
    ELSE IF pendingStep = 1 /\ pendingPay = pendingReqPay /\ pendingKind # "MAGIC" THEN PendingGoStep2
    ELSE UNCHANGED vars
  ELSE IF phase \in {"MAIN", "ATTACK"} THEN
    /\ phase'        = IF phase = "MAIN" THEN "ATTACK" ELSE "MAIN"
    /\ selectedCard' = "NONE"
    /\ ClearPopover
    /\ ClearCoreMove
    /\ KeepPending
    /\ UNCHANGED <<boardEditOpen, stepEndIllegal, confirmIllegal>>
  ELSE
    UNCHANGED vars

ClickOutside ==
  /\ ~boardEditOpen
  /\ IF pendingActive THEN
       PendingCancel
     ELSE
       /\ selectedCard' = "NONE"
       /\ ClearPopover
       /\ ClearCoreMove
       /\ KeepPending
       /\ UNCHANGED <<phase, boardEditOpen, stepEndIllegal, confirmIllegal>>

\* ---------------- 盤面編集ダイアログ・サーバー側フェーズ遷移 ----------------
OpenBoardEdit ==
  /\ ~boardEditOpen
  /\ boardEditOpen' = TRUE
  /\ ClearPopover
  /\ ClearCoreMove
  /\ ClearPending
  /\ UNCHANGED <<phase, selectedCard, stepEndIllegal, confirmIllegal>>

ApplyBoardEdit(np) ==
  /\ np \in Phases
  /\ boardEditOpen
  /\ boardEditOpen' = FALSE
  /\ phase'         = np
  /\ selectedCard'  = "NONE"
  /\ ClearPopover
  /\ ClearCoreMove
  /\ ClearPending
  /\ UNCHANGED <<stepEndIllegal, confirmIllegal>>

CloseBoardEdit ==
  /\ boardEditOpen
  /\ boardEditOpen' = FALSE
  /\ UNCHANGED <<phase, selectedCard, popoverOpen, popoverPhase, coreMoveOpen, coreMoveMode, coreMoveN, coreMoveS,
                 pendingActive, pendingKind, pendingStep, pendingReqPay, pendingPay, pendingReqPlace, pendingPlace,
                 stepEndIllegal, confirmIllegal>>

ServerPhaseChange(np) ==
  /\ np \in Phases
  /\ ~boardEditOpen
  /\ phase' = np
  /\ ClearPopover
  /\ selectedCard' = "NONE"
  /\ ClearCoreMove
  /\ IF np \in {"BLOCK", "MANDATORY", "GAME_OVER"} \/ (pendingActive /\ pendingKind # "MAGIC" /\ np # "MAIN")
     THEN ClearPending
     ELSE KeepPending
  /\ UNCHANGED <<boardEditOpen, stepEndIllegal, confirmIllegal>>

Next ==
  \/ \E h \in {"HAND_1", "HAND_2"} : ClickHandCard(h)
  \/ ClickFieldCard
  \/ ClosePopover
  \/ OpenCoreMove
  \/ \E n \in 0..MaxCores : CoreMoveSetN(n)
  \/ CoreMoveToggleSoul
  \/ CoreMoveToggleMode
  \/ CoreMoveExecute
  \/ CoreMoveCancel
  \/ \E kind \in {"SPIRIT", "NEXUS", "MAGIC"}, reqPay \in 0..MaxCost : StartPending(kind, reqPay)
  \/ PendingAddPay
  \/ PendingRemovePay
  \/ PendingGoStep2
  \/ PendingGoStep1
  \/ PendingAddPlace
  \/ PendingRemovePlace
  \/ PendingConfirm
  \/ PendingCancel
  \/ PressEscape
  \/ PressSpace
  \/ ClickOutside
  \/ OpenBoardEdit
  \/ \E np \in Phases : ApplyBoardEdit(np)
  \/ CloseBoardEdit
  \/ \E np \in Phases : ServerPhaseChange(np)

Spec == Init /\ [][Next]_vars

\* ---------------- 安全性の不変条件 ----------------
TypeOK ==
  /\ phase \in Phases
  /\ selectedCard \in Cards
  /\ popoverOpen \in BOOLEAN
  /\ popoverPhase \in (Phases \cup {"NONE"})
  /\ coreMoveOpen \in BOOLEAN
  /\ coreMoveMode \in {"move", "swap"}
  /\ coreMoveN \in 0..MaxCores
  /\ coreMoveS \in 0..1
  /\ pendingActive \in BOOLEAN
  /\ pendingKind \in Kinds
  /\ pendingStep \in {1, 2}
  /\ pendingReqPay \in 0..MaxCost
  /\ pendingPay \in 0..MaxCost
  /\ pendingReqPlace \in 0..1
  /\ pendingPlace \in 0..MaxCores
  /\ boardEditOpen \in BOOLEAN
  /\ stepEndIllegal \in BOOLEAN
  /\ confirmIllegal \in BOOLEAN

InvExclusiveOverlays ==
  /\ ~(pendingActive /\ coreMoveOpen)
  /\ ~(pendingActive /\ popoverOpen)
  /\ ~(coreMoveOpen /\ popoverOpen)
  /\ (boardEditOpen => (~pendingActive /\ ~coreMoveOpen /\ ~popoverOpen))

InvPopoverValid ==
  /\ (popoverOpen => (selectedCard # "NONE" /\ popoverPhase = phase))
  /\ (~popoverOpen => popoverPhase = "NONE")

InvPendingConsistency ==
  /\ (~pendingActive => (pendingKind = "NONE" /\ pendingPay = 0 /\ pendingPlace = 0))
  /\ (pendingActive /\ pendingKind = "MAGIC" => (pendingStep = 1 /\ pendingReqPlace = 0 /\ pendingPlace = 0))
  /\ (pendingActive /\ pendingStep = 2 => pendingPay = pendingReqPay)

InvCoreMoveOnlyInMain ==
  coreMoveOpen => phase = "MAIN"

InvMandatoryAndGameOverClean ==
  /\ (phase = "MANDATORY" => (~pendingActive /\ ~coreMoveOpen /\ ~popoverOpen))
  /\ (phase = "GAME_OVER" => (~pendingActive /\ ~coreMoveOpen /\ ~popoverOpen))

InvNoIllegalActions ==
  ~stepEndIllegal /\ ~confirmIllegal
====
