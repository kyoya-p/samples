---
name: bs-rule-engine-dev
description: >-
  Comprehensive engineering, testing, and UI debugging runbook for the Battle Spirits
  Rule Engine (BSRuleEngineServer_TLA: Kotlin engine + TLA+ card/choice rules + playmat2.html). Use this skill when modifying, debugging, or verifying
  Battle Spirits card logic, core movement and allocation, maintaining official rules,
  running test suites, or updating the Web Playmat interface.
---

# Battle Spirits Rule Engine & UI Development Skill

This skill provides the architecture reference, official rule compliance invariants, and Web UI integration patterns for `2026/BSRuleEngineServer_TLA` (🤖 2026-11-29: 旧 `2026/BSRuleEngineServer` の Kotlin `CardScript` 方式から TLA+ 単独定義へ移行済み).

---

## 1. Core Rule Invariants (Battle Spirits Comprehensive Rules)

### Core Movement & Level Invariants
1. **Nexus Maintain Cost (維持コスト - 総合ルール 3-3-3-3)**:
   - Nexus cards have a Lv1 maintain cost of 0 (`lvCosts = listOf(0, ...)`).
   - A Nexus with 0 cores does **NOT** vanish (消滅). Never hardcode category checks; always evaluate `lvCosts.firstOrNull() ?: 0`.
   - Spirits require at least 1 core (or their specified Lv1 cost); reducing them to 0 cores causes immediate vanish (`vanish = true`).

2. **No Artificial Core Cap on Summon Placement (召喚時配置コア上限の撤廃 / 総合ルール 11-1-1)**:
   - Placement options for summoned spirits must include all counts up to total remaining cores (`(minimum..maxPlace).toList()`).
   - Never cap placements at `maxCost` (e.g. `minOf(maxCost, maxPlace)`), allowing strategic self-destruction of field spirits or core stockpiling.

3. **Soul Core Exchange (コア交換 - 総合ルール 11-2)**:
   - **Core Move vs Core Swap**:
     - `MOVE_CORE`: Changes total core count on donor and receiver. Removing all cores causes a spirit to vanish.
     - `SWAP_CORE` (`🔄【コア交換】`): Atomic 1-to-1 exchange between Soul Core (🔶/🔴) and Normal Core (🔷). Total cores on both cards remain unchanged.
     - **No Vanish Invariant**: Since core counts do not change, Core Swap never causes vanishing (`vanishing_card_ids = emptyList()`). This allows safely transferring the Soul Core away from a 1-core spirit without destroying it.

4. **Multiple-Choice Target Resolution on Triggers (召喚時・誘発効果の複数対象選択原則 / 総合ルール 8-1 / 10-1)**:
   - When an on-summon or trigger effect (e.g. すくいーど: 相手の疲労状態のスピリット1体を重疲労させる) has multiple legal targets, the engine must enumerate an individual action for **each valid target**, rather than picking an arbitrary single default.

5. **Step Start Effects & Simultaneous Resolution (ステップ開始時効果・同時発揮 / 総合ルール 8-1)**:
   - Cards with step-start triggers (e.g. `[Lv2]『自分のメインステップ開始時』...`) implement `enumerateStepStartActions` / `onStepStartAction`.
   - When pending step-start effects exist, normal step actions (Summon, Core Move, End Step) are blocked.
   - If multiple effects trigger simultaneously, the player selects the resolution order one by one until all are resolved.

6. **Two Flash Timings per Battle & Priority (2回のフラッシュタイミング / 総合ルール 8-1-2 & 8-1-4)**:
   - **Flash 1 (After Attack / 8-1-2)**: Priority begins with defending player. 2 consecutive passes advance to Block Declaration. "End Step" is strictly illegal.
   - **Flash 2 (After Block / 8-1-4)**: If a block is declared, a **second Flash Timing occurs** before BP comparison. Priority again starts with defending player (8-1-4-1). 2 consecutive passes advance to Battle Resolution.
   - *(If block was passed/skipped in Block Declaration, Flash 2 is omitted and battle proceeds to Battle Resolution (`resolveBattle`), where life damage is applied)*.

7. **Core Movement Enumeration**:
   - In the Main Step, players can freely move cores between Field cards and Reserve as many times as desired without artificial turn/window restrictions (`coreWindow` restrictions removed).
   - All core movements (Normal core, Soul core, and mixed) are unified under the category `🔷【コア移動】 移動元 ➔ 移動先`.
   - For any donor holding $N$ normal cores and $S$ soul cores ($S \in \{0, 1\}$):
     - Normal core moves: Enumerate every quantity $k \in 1 \dots N$.
     - Soul core moves: Enumerate $S=1$ alone ($0$ normal + $1$ soul) and mixed moves ($k$ normal + $1$ soul for $k \in 1 \dots N$).

8. **Battle Flow Invariants (公式ルールマニュアル［スタンダード］page08 / バトスピWiki「ターンの流れ」)**:
   - Flash is legal only in Flash 1 / Flash 2. **Block Declaration itself has no flash** (only BLOCK / forced BLOCK / PASS_BLOCK).
   - Attack-time / block-time effects resolve immediately after exhausting, before the following Flash Timing.
   - Unblocked life loss = **number of the attacker's symbols** (0 symbols ⇒ 0 loss). Never `maxOf(1, ...)`.
   - If the attacker leaves the field before Battle Resolution, the battle ends after the current flash with **no life damage**.
   - Once a block is declared, no life damage even if the blocker later leaves.
   - Battle end: `バトル終了時` effects of **both** attacker and blocker trigger; `アタック中/ブロック中/このバトル中` effects expire.
   - Destruction: turn player orders all `破壊時` effects (🤖 TLA+ 側の `BSCard_*.tla` トリガ。旧 `CardScript.onDestroy` は削除済み), then destroyed cards go to trash simultaneously. Destroyed/vanished cards pass through 待機状態; cores go to reserve.

9. **Setup & Win/Loss (page03 / page04 / Wiki「基本ルール」)**:
   - Deck ≥40 cards, ≤3 copies per name, Standard 2026/4/1–2027/3/31: block icon `A` only.
   - Life 5, reserve 3 normal + 1 soul, hand 4, one mulligan each (first player decides first).
   - First player turn 1: no Core / Attack / 2nd Main step; **draw happens**.
   - Loss: life 0, or deck 0 at the start of (or during) own Start Step.
   - Cost reduction is fixed before removing cores from field donors; reduction is mandatory.

Known gaps vs official rules (as of 2026-11-08, 🤖 1/2/A/B/6/7/D fixed 2026-11-28): see [Core Rules Reference §2](./references/core_rules.md).
🤖 カード固有効果・選択肢列挙は TLA+ 単独定義 (`2026/BSRuleEngineServer_TLA`、`tlaengine` モジュール、検証 `mise run test-tla`)。旧 `rl/`、`index.html`、`CardScriptRegistry`、`LevelActions`、`CompactActions`、`Rearrange`、`tests/e2e/` は削除済 (`/` と `/playmat2` の両方が `server/web/playmat2.html` を配信)。
🤖 2026-12-05 更新: 仕様は `tlaengine/spec/` に配置。`BSCardRules.tla` はリポジトリから削除され、`TlaChoiceEngine.generateCardRulesModule(specDir)` が `specDir` 内の全 `BSCard_*.tla` を自動走査して実行時に動的生成する（新規カードは `BSCard_<cardNo>.tla` を 1 ファイル置くだけで自動組込）。`BSCardSchema.tla` に基づき各 `BSCard_*.tla`（🤖 2026-12-20 更新: 現在 **38 枚** = `26RSD03_001`〜`011`, `013`, `014`, `X01`, `X02` の 15 枚 + `BS77_CP05` + `BS51_031`/`032`/`033`/`038`/`042`/`X03`/`X10` + `BS52_020` + `BS63_033` + `BS76_025`/`029`/`CX02` + `BS77_021`/`075`/`CP02`/`RV008`/`X06` + `BS27_021`/`024`/`070` + `BS49_081` + `PX26_01`）は `CardInfo == [...]` + `Invariant == CardInfoInvariant(CardInfo)` / `ASSUME Invariant` + 任意フック (`Pending`, `StepStart`, `Choices`, `Replaced`, `Triggers`) を 1 ファイルで完結定義する。`engine/src/CardLoader.kt` が `BSCard_*.tla` の `CardInfo`（および `TreatAsColors` / `TreatAsColorsMinLv` / `OpenToHand` / `DestroyReturnHandSystem` / `DestroyReturnHandMinLv` / `FieldCostCountThreshold` / `FieldCostOverride`）を直接パースするため、`engine/src/cards/` の `26RSD03-*.kt`・`BS76-*.kt` は削除済み（`CardDefinition.kt` と `26RSD05-001`〜`014`, `X01`, `X02` のみ残存）。基本ルールは `BSEngineRules.tla`、合成は `BSEngineChoices.tla`、検証は `TlaConformanceTest` で行う (系統名は日本語文字列をそのまま使用)。
🤖 2026-12-20 追加の汎用機構:
- `CardColor.GOD` (`神`軽減シンボル) と創界神の色付き神シンボル・`TreatAsColors`（例: `BS52-020` / `BS51-X10` の赤扱い）の 1 物理シンボル最大 1 軽減マッチング（`BSEngineRules.tla` `MaxFlexRed` & `Rules.kt` `reductionFor`）。
- `【音速】` (`BSCardCommon.tla` `OnsokuPlays` / `GameAction.payVoidFrom`): お互いのアタックステップのフラッシュでリザーブ（→トラッシュ）＋赤/緑創界神（→ボイド）の組合せ支払＆フィールド/リザーブ配置。`detail` 末尾括弧内は `[ボイド]` 表記（丸括弧入れ子禁止）。
- `《顕現》` (`KengenPlays` / `CARD_KENGEN_SUMMON`)・`《超顕現》` (`ChokengenPlays` / `CARD_CHOKENGEN_SUMMON`、公式 Q31396 準拠でトラッシュのソウルコアも配置可)・`【界放】` (`GW_CORE_TO_SELF:` / `GW_CORE_FROM:`)。
- `FieldCard.underCards`（煌臨元・合体ブレイヴ保持）と `CARD_COST_OVERRIDE_PLAY`（コスト変更召喚。`BS76-029` 等）。`playmat2.html` は複数召喚グループを `showCardEffectPopover` で個別選択可能・ドラッグ時は最小支払コストを優先選択。
- `OpenToHand == "GREEN_SPIRIT_HAND_LE_5"`: 緑スピリットによる `OPEN_TOP` 時点で手札5枚以下なら `OPENED_TO_HAND` を `BSEngineChoices.tla` で最優先解決、`TAKE_OPENED` で手札追加。`OPEN_TOP` トリガ（`BS77-021`/`BS51-033`）、`TAKE_ALL_OPENED:` / `TRASH_OPENED` / `EXILE_OPENED` / `DRAW:` / `DISCARD_HAND:` / `COUNT_ADD:` / `OPP_NO_BURST_TURN` / `OPP_NO_END_ATTACK_STEP_TURN` / `TENSHIN_FILTER:` にも対応。
- `RETURN_TO_DECK_BOTTOM` / `SEND_TO_DECK_BOTTOM`: デッキ下戻し（契約カード離脱時は `CONTRACT_LEAVE_TO_DECK_BOTTOM` で魂状態/デッキ下選択）。
- **非公開視点プライバシー保護 (`WebBoard.kt` / `playmat2.html`)**: `!canAct` 時は `groups=[]`・`mandatory_selection=false`・`pending_effect=null`・`pending_queue=[]`・`n_label="P2 の選択待ち"`、`!isGod` 時は `replay_steps[].available_action_count=0`。裏向き手札（`data-face-up="0"`）には `_card`・`title`・ホバー詳細・`⚡` フラッシュマークを一切付与しない。ヘッダ `#viewer-quick` で `1: P1 (相手非公開)`（既定）/ `0: GodMode` / `2: P2` 切替可。`autoActAs` は `fetch` 直接指定で返却 DTO を `render` せず SSE `broadcast` 経由で同期。
🤖 2026-12-23 更新: `Rules.kt` の `resolveVanish` / `SEND_TO_TRASH` を `CardLoader.allCards()` / `OFFICIAL_CARDS` 復元（未登録時も全属性保持）へ修正し、`WebBoard.kt`（`/api/state`）へ構造化・マルコフ状態フィールド（`step`, `format`, `colors`, `reduction_symbols`, `systems`, `lv_bps`, `timings`, `cores_normal`/`cores_soul`, `reserve_normal`/`reserve_soul`, `trash_normal`/`trash_soul`, `exiled_cards`, `used_once_per_*_effects`, `opp_no_*_this_turn`, `pending_queue`, `hand_index`, `cost_to_pay`, `pay_from`, `pay_void_from`, `place_from`, `core_moves`, `pending_effect_type`, `tla_effect` 等）を後方互換で追加。非場外カードの `lv=0`・`shinkai`・`grandwalker` 統一、非GodMode時の `seed=null` マスク。さらに機械学習専用の正規化・ノイズレス API `GET /api/ml-state`（`MlState.kt`、`viewer=auto|0|1|2`、`auto` は `choosing_player` 基準・相手非公開・自山札 `deck_counts` 出力・UI/評価値/文字列/`seed` 除外・`legal_actions` 統合）を追加。

---

## 2. Server API & Data Contract

Server endpoint: `http://localhost:8090` (Room parameter: API は `?room=<room_id>` / `?session=<id>` (または body の `"room"`)。🤖 `?sid=` は API では無視され `default` になる。playmat2 ページの URL は `?room=` / `?sid=` どちらも可)。

### State JSON Structure (`/api/state`)
- **Phase field**: `data.phase` contains strings like `"メインステップ [スタンダード]"`.
  > [!WARNING]
  > Never use `data.step` or `data.phase === "MAIN"`. Always test with `data.phase.includes("メインステップ")`.
- **Action Groups**: Available actions are grouped in `data.groups` (NOT `data.actions`).
  - Each group has `category`, `options`, `best_eval`, `all_forbidden`, `target_instance_id`.
  - Each option inside `g.options` has:
    - `index`: Global action index for `/api/step?sid=...&act=<index>` (or `POST /api/act`)
    - `detail`: Human-readable description
    - `core_effects`: Array of `{ source_id, label, normal, soul, direction: "from" | "to" }`
    - `vanishing_card_ids`: Array of card IDs that will vanish upon executing this action
    - `repeats_position`: Boolean indicating return to previously visited state

---

## 3. Web UI Architecture (`server/web/playmat2.html`)

🤖 2026-11-28 追加の UI 仕様は [UI Integration Reference](./references/ui_integration.md) §1 (コア移動パネル) / §2 (アクション一覧: 初期で閉じる・選択カードのセクションを開く・先頭1行のステップ終了系) / §9 (自動フラグ保存) / §10 (公開カード通知) / §11 (カード効果選択ダイアログ) / §12 (シンボル画像) / §13 (必須選択を盤面に) / §14 (盤面 JSON 編集) / §15 (フラッシュの ⚡ マーク・フラッシュしない / ブロック宣言の 🛡 マーク・ブロックしない / 疲労カードの余白) / §16 (カード固有の文言を UI に書かない) を参照。

### Core Interaction Workflows
1. **Core Move Panel (コア移動パネル: 個数を先に指定 → 移動先を指定) — 🤖 2026-11-28 改訂**:
   - Click source core (Reserve `Reserve` or Field Card `fc_...`) → floating panel `#core-move-panel` opens (`selectOrAddCoreMove`).
   - Panel: mode tabs `➔ 移動` / `⇄ 交換 (🔶⇄🔷)`, normal-core count chips `0..max`, soul toggle `含めない/含める`. Chips/tabs are enabled only when a server option exists for that count (`coreMoveIndex`: single from→to `core_effects`; swaps = group category `コア交換`).
   - Destinations matching the exact count/mode are listed in the panel and highlighted on the board (`.core-target-candidate[data-move-preview]` shows `Lv a→b`, `⚠️` when `vanishing_card_ids` non-empty). Lv preview uses `lv_costs` + `shinkai` (DTO `WebCardDto.shinkai`).
   - Click destination (board or panel) → `executeDirectCoreMove(fromId, toId)` runs **only the exactly matching option** (no closest-count / implicit swap fallback; mismatch shows a message in the panel).
   - Keys while open: `0-9` count, `S` soul, `X` move/swap, `Enter` confirm when one destination, `Esc` cancel; `Space` (step end) is suppressed.

2. **Drag-and-Drop Pending Summon & Allocation UI (仮召喚ドラッグ＆コア移動確定仕様)**:
   - 手札からフィールドへドラッグ＆ドロップすると、フィールド上に**半透明の仮召喚カード（`.pending-card`）**が出現する。
   - リザーブや仮召喚カード上のコア、またはHUDの増減ボタン（`➖`, `➕`, `🔴ソウルコア切替`）を操作して、支払いコストと配置コアをグラフィカルに移動・決定できる。
   - **Donor Net Contribution & Strict Vanishing Guard (`syncPendingSummonWithAllocatedPayment`)**:
     - サーバーの `moves` 順序（配置移動 ➔ 支払移動）に依存せず、各供出元の純拠出数（`allocatedPayDonors` + `allocatedPlaceDonors`）で完全照合する。
     - **厳格消滅防壁 (Strict Vanishing Guard)**: ユーザーが0個までコアを使い切っていないスピリットを消滅させる選択肢（`option.vanishing_card_ids` に残コア $> 0$ のカードが含まれる手）は **100% 厳格に除外** される。
   - **すべて充足したら召喚ボタンを有効化原則 (`isPendingBothComplete`)**:
     - 支払コストが充足（`allocatedPayDonors.length === requiredPayCost`）かつ配置／維持コアが充足（`allocatedPlaceDonors.length >= requiredPlaceCores`）した瞬間、ステップ番号（Step 1/Step 2）に関わらず即座に召喚確定ボタン（`#btn-pending-confirm`）が有効化（`✅ 召喚確定 (Space)`）される。
     - ユーザーは不要な「次へ」ボタンのクリックを挟むことなく、Spaceキーまたはボタン押下で即時召喚できる。
     - 未充足時は理由を明記して無効化（`⚠️ コスト不足 (あと N 個)` / `⚠️ 維持コア未指定 (あと N 個)`）。
   - **点滅枠ハイライトと冗長ラベル文字抑制の原則**:
     - トラッシュの支払コスト枠（`.trash-pending-pay-enclosure`）および仮召喚カードの維持／配置コア枠（`.card-pending-place-enclosure`）は、未充足時はオレンジ破線枠で滑らかに点滅（`blink-orange-pay-enclosure`）してユーザーの注意を促す。
     - 充足した瞬間に点滅を停止（`animation: none;`）し、落ち着いたグリーンの完了枠に切り替わる。
     - 「コスト支払い中」「維持コア指定中」などのカードや盤面を覆い隠す冗長なテキストラベルは非表示（`display: none !important;`）とし、クリーンな表示を徹底する。

3. **Card States & Rotation Invariants (疲労・重疲労時のステータスバッジ水平維持原則)**:
   - カードが90°回転（疲労 / `.exhausted`）または180°回転（重疲労 / `.heavy-exhausted`）しても、Lvバッジ（`.card-badge-lv`）およびBPバッジ（`.card-badge-bp`）は逆回転（`transform: rotate(-90deg)` / `rotate(-180deg)`)を適用し、常に水平（0° 正立）で視認可能に保つ。
   - バッジの位置調整（`top`/`bottom`/`right`/`left`）は、回転後のカード四隅の内側にぴったり収まり、カード外へはみ出さないように配置する。

4. **Action List Rendering (`renderGroups` / playmat2 `renderActionList`)**:
   - 🤖 (2026-11-28 ユーザー指示) playmat2 の手札・フィールドのカード別セクション (`.card-action-section`) は **初期状態で詳細を閉じる** (`.collapsed`、見出しに ▶・件数)。見出しクリックで開閉し、状態は `actionSectionOpen` (キー `hand:<cardNo>` / `field:<instanceId>`) で再描画後も保持。カード選択時は **選択したカード自身のセクション** (手札: カード番号 / フィールド: instanceId が一致、`isSelectedSection`) だけを開いて先頭に置き黄枠 (`.selected-card-section`) で示す。関連セクション (例: そのカードのコアで支払える召喚) は表示するが開閉状態は保存値のまま。共通 (ステップ終了・パス) は常に表示。
   - (旧規則「5件以下のコア移動は閉じたアコーディオンに隠さない」は上記指示で置き換え)
   - 🤖 (2026-11-28 ユーザー指示) 同じフィールドのカードのセクションを2つに分けない: `resolveFieldSectionId` で、移動先がリザーブ (`target_instance_id == "Reserve"`) のコア移動はコアの移動元のフィールドのカードのセクションへまとめる (召喚などの手札グループは付け替えない)。

5. **UI Duplication & Clutter Suppression Invariants (無駄なUI・重複ボタンの抑制原則)**:
   - **Single Source of Control**: When a system operation is already accessible from persistent global toolbars (e.g., `#btn-undo` / `◀ 戻る`, `新規ゲーム開始`, `同じ条件でリスタート`), **never duplicate** those action buttons inside transient or notification banners (such as the victory `#winner` banner).
   - Notification banners must strictly present status information (e.g. `🏆 ゲーム終了: プレイヤーX の勝利！`) and avoid cluttering the interface with redundant action buttons.

6. **Strict Instance ID Matching Invariant (カード名判定の禁止・インスタンスID照合原則)**:
   - **Never match or look up field cards by card name (`card.name` / `rawName`)** for game actions (Attack declaration, Block declaration, Attacker identification, Level/Core actions).
   - Server action categories include sequence numbers (e.g., `🗡️【アタック】 #5 パッファー`), while `card.name` on the client is `"パッファー"`, and multiple copies of the same card can exist on the field simultaneously.
   - Always bind and resolve field card actions strictly by unique instance ID (`g.target_instance_id === o.id`, `data.attacking_card_id === o.id`).
   - For hand card actions, always match by `g.card_no === c.card_no` (never substring matching on card names).

7. **Hand Card Summon Accordion & Option Hierarchy (手札アコーディオン2段階グルーピング原則)**:
   - **Vanish Label Separation**: Vanish notices (`⚠️...消滅`) must be stripped from the `costPlacement` grouping key so that different vanishing donors do not fracture the options into dozens of fragmented rows.
   - **Soul Core Count Normalization (`normalizeCostPlacement`)**: Both soul cores and normal cores in cost/placement are normalized to total core counts, guaranteeing that hand card menus cleanly collapse into rows by placement count (e.g. 1, 2, 3 cores).
   - **Placement Soul Core Separation Invariant**: Always separate `配置コア 1個 [🔷] (通常コア)` and `配置コア 1個 [🔴] (ソウルコア)` into distinct sub-headers.

8. **Vanish Detection Preview Invariant (`getVanishingCardIds`)**:
   - When the server provides `option.vanishing_card_ids` (even if empty `[]`), always trust and return it directly. Never guard with `length > 0` which falsely triggers client fallback logic.
   - In fallback calculations, explicitly exempt cards where `category === "NEXUS"` or `lv_costs[0] === 0` from vanishing.

9. **Hot-Reloading Static Web Assets & Playmat2 Routing**:
   - `loadHtmlFile()` reads `server/web/playmat2.html` directly from disk on every request without keeping an in-memory cache, enabling immediate UI updates upon browser reload (F5) without restarting the daemon.
   - **Playmat 2 (`playmat2.html` at `/` and `/playmat2`)**: Graphical authentic TCG physical card playmat interface (`index.html` deleted).

---

## 4. Verification & Testing

Run the automated rule & TLA+ test suite:
```bash
# In 2026/BSRuleEngineServer_TLA
mise run test
mise run test-ui-tla
```
- 🤖 公式ルール・状態遷移テストは `engine/test/`、TLA+ カード/基本ルール検証は `tlaengine/test/TlaConformanceTest.kt`、UI モデル検査は `tlaengine/test/TlaUiModelTest.kt` (`BSPlaymatUI.tla`)。
- 🤖 Playwright 等でブラウザ検証する場合、`%LOCALAPPDATA%\Temp` が NULL DACL のため inherited ACL が正常な `TEMP`/`TMP` ディレクトリと `executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe'` を指定し、`waitUntil: 'domcontentloaded'` を使う (SSE のため `networkidle` は使わない)。
- 🤖 API でテスト局面を作るときのルーム指定は `?room=` (`?sid=` は API では無視され `default` に作用する)。既定ルーム `default` / `playmat2` は利用者の対局なので触らない。

### Server operation (🤖)
- `mise run server` は Windows では cmd で実行され、`run` の複数行は `&` で連結される → 複数行 PowerShell は構文エラー。cmd の1行 (`if exist … ( … ) else ( … )`) で書く。
- 🤖 **選択肢キャッシュのキー (2026-11-28 修正)**: `PlaymatEval` の評価キャッシュ (`keyOf`) は `positionHash` だけだと、同名カード間でコアが入れ替わった局面や手札の並び替えを同一視し、古い局面の選択肢 (instanceId・手札位置が違う) を返す (例: 最奥：緑淵深 #4/#5 のソウルコア → 仮召喚で維持コアを指定しても確定できない)。キーには `identityOf` (手札の並び・instanceId ごとのコア/疲労・バトル中カード・未解決効果) を含める。`positionHash` は同一局面判定 (repeats_position) 用でカード個体を区別しない点に注意。
- `server/web/*.html` はリクエスト毎にディスクから読むので F5 で反映。Kotlin (engine / server-core / server / tlaengine) を変えたら server.exe を止めてから `kotlin.bat build -m server` → 再起動 (起動中は exe がロックされる)。
- 🤖 **クロスプラットフォーム & GCP `i2606` 配置 (2026-12-20)**: サーバー本体は `server-core` (`mingwX64`/`linuxX64` 共通 HTTP/SSE・`PlatformSocket.kt`) + `server` (`mingwX64`) + `server-linux` (`linuxX64`)、`tlaengine` は `src@mingw`/`src@linux` に分離。Linux クロスコンパイルは `mise run build-server-linux`。`i2606` では `/home/kyoya/works/bs-playmat2` に配置し systemd `bs-playmat2.service`（ポート `8080`, `http://shokkaa.wjg.jp:8080/playmat2`, Java は Temurin 21 フルパス直指定で `mise` `auto_prune` 回避）で稼働。手順は `README.md`。`playmat2.html` の `BS_SYMBOL_COLORS` に `"神"` 追加・仮召喚時の `【音速】` 創界神コア選択に対応済み。`i2606` は `BS51-031`/`BS51-038`/`BS52-020` 時点（`/api/cards` 35 件）で稼働中。ローカルは 30 TLA+ カード（`/api/cards` 46 件）・非公開フラッシュ保護・`BS76-029` コスト3召喚・`BS51-X10`/`BS76-CX02`/`BS51-X03`/`BS77-CP02` まで反映・再起動済（`i2606` 未再デプロイ）。`i2606` 上の別ディレクトリ `~/works/samples/2026/BSRuleEngineServer_TLA` は未更新であり、`bs-playmat2.service` は `/home/kyoya/works/bs-playmat2` を参照（混同注意）。

Detailed documentation is available in [Core Rules Reference](./references/core_rules.md) and [UI Integration Reference](./references/ui_integration.md).
