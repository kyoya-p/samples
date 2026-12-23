# Web Playmat UI Integration Reference

<!-- 🤖 AI 更新: 2026-11-28 コア移動パネル・アクション一覧の開閉/選択/セクション統合に書き換え (旧: 推測マッチングと5件以下展開) -->
## 1. Core Move Panel (コア移動パネル: 個数を先に指定 → 移動先を指定)

### Event Flow
1. **移動元のコアをクリック** (リザーブ `p1-reserve-tray` / フィールドのカードのコア `.card-cores-overlay .core-gem`) → `selectOrAddCoreMove(sourceId, "soul"|"normal")`。
   - その移動元からの移動・交換の選択肢が1つも無い局面 (メインステップ以外など) ではパネルを開かず `hand-instruction` に案内を出す。
   - 同じ移動元をもう一度クリック: ソウルコアなら有無を切替、通常コアなら個数 +1 (上限で 1 に戻る)。
2. **パネル `#core-move-panel`** (画面下中央・固定):
   - モード `➔ 移動` / `⇄ 交換 (🔶⇄🔷)`、通常コア数チップ `0..所持数`、ソウルコア `含めない/含める`。
   - 選択肢索引 `coreMoveIndex()`: 移動 = `core_effects` の from/to が1件ずつの手 (`core_target` を持つ一括再配置・支払いのみの召喚は除外)、交換 = グループ category に `コア交換`。サーバーに無い個数・モードのボタンは disabled。
   - 移動先: 指定の個数・モードと **完全一致** する手だけ。パネルのボタンと盤面 (`.core-target-candidate[data-move-preview]` = `+ Lv1→2` / `⇄ Lv2` / `⚠️`) の両方に出す。Lv 予告は `lv_costs` + `shinkai` (`WebCardDto.shinkai`) で `levelFor` と同じ計算。
3. **確定**: `executeDirectCoreMove(fromId, toId)` は完全一致した選択肢だけ `doAct`。一致しなければパネルに理由を表示 (近い個数・暗黙の交換への置き換えはしない。旧「安全優先マッチング」は廃止)。
4. **キー** (パネル表示中・capture で処理し伝播停止): `0-9` 個数 / `S` ソウル / `X` 移動⇄交換 / `Enter` 移動先が1つなら確定 / `Esc` 取消 / `Space` (ステップ終了) は無効化。

## 2. Action List Sections (アクション一覧のカード別セクション)

- `groupActionGroupsByCard`: 手札はカード番号、フィールドは instanceId ごとに1セクション。**同じカードを2セクションに分けない**: `resolveFieldSectionId` で、移動先がリザーブ (`target_instance_id == "Reserve"`) のコア移動はコアの移動元のフィールドのカードへ付け替える (召喚など手札グループは付け替えない)。
- 手札・フィールドのセクションは **初期状態で閉じる** (`.collapsed`、見出しに ▶・件数)。見出しクリックで開閉し、`actionSectionOpen` (キー `hand:<cardNo>` / `field:<instanceId>`) で再描画後も保持 (ページ再読込で閉じる)。共通 (ステップ終了・パス) は常に表示。
- 🤖 (2026-11-28 ユーザー指示) ステップ終了系 (共通セクション = ステップ終了・フラッシュパス・ブロックしない) は **一覧の先頭に1行ずつ** (`.quick-action-list` / `.quick-action-btn`、カード絞り込み中も表示) 出し、セクションとしては描画しない。`n_index` の手が行にあれば上部の `#btn-step-end` は隠し、行に `(Space)` を付ける。一覧へ要素を足すときは `innerHTML +=` を使わない (既存ボタンのイベントが消える)。
- カード選択 (`selectCard` → `currentActionFilter`) 時は **選択したカード自身のセクションだけ開いて先頭・黄枠** (`isSelectedSection` / `.selected-card-section`)。関連セクション (例: フィールドのカードのコアで支払える召喚) は表示するが開閉は保存値のまま。

## 3. Hand Card Summon Accordion & Option Hierarchy

### 2-Tier Grouping Pattern
1. **Tier 1 (Header/Accordion Grouping)**:
   - Grouped strictly by required cost and total placed core count.
   - **Vanish Label Separation**: Vanish annotations (`⚠️...消滅` / `▲...消滅`) must be stripped from the `costPlacement` key, so choices are not fragmented into dozens of lines simply due to different vanishing donors.
   - **Soul Core Normalization (`normalizeCostPlacement`)**: Soul cores (🔶) and Normal cores (🔷) in cost/placement are normalized to their total count (e.g. `コスト🔷, 配置コア🔷`).
   - Result: Hand cards always collapse into clean rows grouped by placement count (e.g. `1個`, `2個`, `3個`).
2. **Tier 2 (Individual Choice Buttons)**:
   - Specific donor combinations, vanishing warnings (`⚠️#3 ストラレイ消滅`), and exact Soul Core usage (`(支払:R:🔷, 配置:#1:🔶)`) are clearly presented in the second-tier buttons inside the opened accordion.
   - **Placement Soul Core Separation**: Always separate `配置コア 1個 [🔷] (通常コア)` and `配置コア 1個 [🔴] (ソウルコア)` into distinct sub-headers.

- 🤖 (2026-12-22) **Payment Pattern Vanish Badge (`getUniquePaymentPatterns`)**: 支払パターン (支払元の組み合わせ) の ⚠️消滅バッジは、パターン内に消滅しない配置の選択肢が1つでもあれば付けない。付与は全選択肢が消滅する場合のみ (最初の選択肢だけで判定しない)。消滅対象は配置コアを取るスピリットであり、ボイド支払元の創界神ネクサス (`lvCosts=[0]`) は判定対象外。
  - 🤖 (2026-12-24 ユーザー選択 a) `setPendingPaymentPattern` は配置コア数の差が同じなら消滅しない選択肢を優先する (消滅する選択肢に +0.5 のペナルティ)。
  - 齟齬: `playmat2.html` の `getVanishingCardIds` は `vanishing_card_ids.length > 0` でガードしており、下記「空配列も信頼」原則と不一致。

## 4. Pending Summon & Core Allocation Invariants (仮召喚・コア要求枠の充足仕様)

- **Donor Net Contribution & Strict Vanishing Guard (`syncPendingSummonWithAllocatedPayment`)**:
  - The server lists `moves` in internal order (`placeFrom` then `payFrom`). Never rely on positional array matching.
  - Calculate the **net contribution per donor** (`{ [donorId]: totalCoresContributed }`) across both payment and placement allocations.
  - **Strict Vanishing Guard**: Even if an action matches contribution counts, if `option.vanishing_card_ids` contains any spirit that currently has remaining cores $> 0$ on the board (i.e. the player did not intentionally empty all its cores), that option is **100% strictly excluded**.

- **Summon Button Enablement on Full Fulfillment (すべて充足したら召喚ボタンを有効化原則)**:
  - `isPendingBothComplete()` evaluates:
    ```javascript
    const isPayComplete = (pendingSummon.allocatedPayDonors?.length === pendingSummon.requiredPayCost);
    const isPlaceComplete = (allocatedPlace.length >= reqPlace);
    return isPayComplete && isPlaceComplete;
    ```
  - Regardless of whether the wizard HUD is in Step 1 or Step 2, once all required payment cores and placement cores are allocated, `#btn-pending-confirm` is immediately enabled (`✅ 召喚確定 (Space)` / `✅ 配置確定 (Space)`).
  - Pressing Space or clicking the button instantly confirms the summon without forcing the player through redundant intermediate steps.
  - If unfulfilled, the button is disabled and displays the explicit shortage count (`⚠️ コスト不足 (あと N 個)` / `⚠️ 維持コア未指定 (あと N 個)`).

- **Dynamic Attention Blinking & Clutter Suppression (点滅枠ハイライトと冗長ラベル抑制)**:
  - Both `.trash-pending-pay-enclosure` (Trash payment tray) and `.card-pending-place-enclosure` (Ghost card maintenance/placement slot):
    - **Unfulfilled State**: Highlighted by an orange dashed border that pulses smoothly (`animation: blink-orange-pay-enclosure 0.9s ease-in-out infinite`).
    - **Fulfilled State**: Blinking stops immediately (`animation: none`), and transitions to a calm green completed border (`border: 1.5px solid rgba(34, 197, 94, 0.75)`).
    - **Clutter Suppression**: Never overlay intrusive text labels (e.g. `コスト支払い中`, `維持コア指定中`) via `::before` pseudo-elements onto cards or trays. Visual dashed/solid border cues and HUD progress indicators provide sufficient, clean feedback without obscuring card art.

- 🤖 **仮召喚 HUD を消さない (2026-11-28 修正)**: HUD は `#hand-instruction` に描画される。`clearCoreMoveSelection` は仮召喚中 `#hand-instruction` を消さず、document の click ハンドラはコア移動中のときだけ `clearCoreMoveSelection` を呼ぶ。もう一つの document click ハンドラは、仮召喚中に **ダイアログ (HUD) と操作対象 (カード・コア・リザーブ・トラッシュ支払枠・ボタン類) 以外** をクリックしたら仮召喚を取り消す (ユーザー指示)。取消手段: 枠外クリック / Esc / HUD の `✖ 召喚キャンセル (Esc)` (`#btn-pending-cancel`、手順1・2とも表示。ネクサスは「配置キャンセル」、マジックは「使用キャンセル」)。
- 🤖 クリックで中身を描き直すパネル (`#core-move-panel` 等) は、document click 時点で `e.target` が DOM から外れている (`!isConnected`) ことがあるので、`closest()` 判定の前に `isConnected` を確認する。

- 🤖 (2026-11-28) 手札は同名カードが複数あり得るため、仮召喚の元カード (`.pending-origin` = グレー・クリック不可) と選択中 (`.card-selected`) は **手札の個別 ID (`hand_<cardNo>_<idx>`)** で判定する (カード番号で判定すると同名の全カードがグレーになる)。仮召喚中に別の手札 (同名の別の1枚を含む) をクリックしたら、仮召喚を取り消してそのカードの選択に切り替える。

## 5. Status Badge Orientation on Card Rotation (疲労・重疲労時のLv/BPバッジ水平維持原則)

- When a card rotates 90° (`.mat-card.exhausted`) or 180° (`.mat-card.heavy-exhausted`), status badges (`.card-badge-lv`, `.card-badge-bp`) counter-rotate (`transform: rotate(-90deg)` / `rotate(-180deg)`) to remain horizontally upright (0°).
- Badges must be repositioned to stay strictly within card corner boundaries without protruding beyond the rotated card perimeter.
- 🤖 (2026-11-28) 選択 (`.card-selected`)・盤面プレビュー (`.core-preview-from/to`) の `transform: … !important` は回転を打ち消すため、`.mat-card.exhausted.card-selected` 等で `translateY(…) rotate(90deg|180deg) scale(…)` を併記して疲労 (横向き)・重疲労 (逆向き) の向きを保つ。transform を !important で指定する状態クラスを足すときは同様の組み合わせ規則も足す。

- 🤖 (2026-11-28) `overflow-x: auto` を付けた並び (`.field-cards-grid` 等) は縦方向も切れる。選択 (上へ12px・1.08倍)・ホバー (手札: 上へ24px・1.18倍、下端基準) の浮き上がりで上端が切れないよう、`.field-cards-grid` は上 22px の余白、`.hand-cards-row` は `overflow: visible` + 上 30px の余白 + `flex-wrap: wrap`。カードの浮き上がり量を増やすときは余白も見直す。

## 6. Vanish Detection Preview (`getVanishingCardIds`)

- Always trust the server's `option.vanishing_card_ids` array when present, even if empty (`[]`). Do not bypass with `length > 0` which falsely triggers client fallbacks.
- In client fallback calculations, always inspect `card.category === "NEXUS"` or `card.lv_costs[0] === 0` to guarantee Nexuses are never marked as vanishing (`keep = 0`).
- Ensure `WebCardDto` includes `category` and `lv_costs`.

## 7. Instance ID Binding & Anti-Patterns

- **Attack / Block Action Mapping**:
  - `attackActionsMap` and `blockActionsMap` must be keyed exclusively by `g.target_instance_id` and looked up via `o.id`.
  - Do **NOT** strip prefixes from `g.category` to register or look up by `rawName` / `o.name`. Sequence prefixes (`#1`, `#5`) or duplicate copies of the same card will break name-based lookups.
- **Attacker Identification**:
  - Use `o.is_attacking === true` or `o.id === data.attacking_card_id`. Never parse battle outcome strings to guess the attacker by name.

## 8. Hot-Reloading Static Web Assets & Playmat2 Routing

- The server's `loadHtmlFile()` must read directly from the filesystem on every request without keeping an in-memory cache (`cachedHtml`).
- Static file edits to `server/web/playmat2.html` (served at `/` and `/playmat2`) take effect on F5 without daemon restart (`index.html` deleted).
- Playwright scripts connect to SSE streams; always use `waitUntil: 'domcontentloaded'` instead of `'networkidle0'`.

## 9. Auto-Play Flags Persistence (🤖 2026-11-28 ユーザー指示)

- `P1自動` / `P2自動` (`#auto-p1` / `#auto-p2`) は localStorage (`bs_auto_p1` / `bs_auto_p2`。🤖 旧 `index.html` は削除済み) に保存し、ページ再読み込み・サーバー再起動後も復元する (`saveAutoFlags` / `restoreAutoFlags`)。
- 変更時と「戻る」(undo で自動を解除) 時に保存。localStorage が使えない環境では保持しない (例外は握りつぶす)。

## 10. Opened (Revealed) Cards (🤖 2026-11-28 ユーザー指摘)

- `GameState.openedCards` は「公開した手の直後」だけの記録。`applyAction` の先頭と `advanceStep` で消す (公開後のカードはデッキの下などへ移っており、公開中ではない)。
- playmat2 の `renderOpenedCards(openedCards, data)` は通知として約4秒だけ表示し、同じ公開 (ターン・手数・カード番号のキー) は再描画で出し直さない。見出しは「オープンしたカード」。
- 🤖 (2026-11-29 ユーザー指示) UI 上の操作ガイド・冗長説明文を最小化し、短文表示に統一 (盤面編集注意書き・勝敗メッセージ・仮召喚 HUD・コア移動パネル・効果選択ダイアログ・先頭クイックアクションのパス表記)。
- 🤖 (2026-11-29 ユーザー指示) 仮召喚 HUD は 2 段コンパクト配置 (`.pending-wizard-steps` / Step 2 の重複 `◀ 支払に戻る` / ボタン文言内の `(Space)` 表記を削除し、操作ボタン群を上段右へ配置)。ブロックしない等でライフが減った際は `triggerLifeToReserveAnimation` によりライフ領域からリザーブへコア移動アニメーション (`.anim-flying-core.life`) を再生。
- 🤖 (2026-11-29 ユーザー指示) コア移動アニメーション (`.anim-flying-core`) は盤面と同じ六角クリスタル形状に統一し、`.soul` (赤クリスタル＋金色発光芯) と `.normal` / `.life` (水色クリスタル) を明確に区別。`animatePlayerCoreDiff` で P1/P2 全ゾーン (Reserve / Trash / Field) 間のソウルコアと通常コアの増減を独立追跡し、交換・混合召喚・消滅・リフレッシュ・ボイド増加を区別して再生。
- 🤖 (2026-11-29) UI の状態遷移・操作排他・キーボード操作の仕様は `tlaengine/spec/BSPlaymatUI.tla` (`.cfg`) に定義し、`mise run test-ui-tla` / `tlaengine/test/TlaUiModelTest.kt` で TLC 網羅検証を実施。

## 11. Card Effect Popover (カード効果選択ダイアログ、🤖 2026-11-28 ユーザー指示)

- 手札のカード・自分のフィールドのカードをクリックして選択すると、そのカードが発揮できる効果を **マウス位置** の `#card-effect-popover` に表示 (`showCardEffectPopover(ev, card, "hand"|"field")`、画面内に収まるよう位置を補正)。右パネルの絞り込み (`selectCard`) も従来どおり行う。
- 中身はアクション一覧のそのカードのセクション (`cardEffectSection`) から作る: 召喚・配置・マジック使用は1行「召喚する… (n通り)」→ `startPendingSummon` (仮召喚ダイアログ)、コア移動は「このカードからコアを動かす…」「リザーブからこのカードへ…」→ コア移動パネル、それ以外 (アタック・ブロック・起動・フラッシュ効果等) は選択肢をそのまま並べて `doAct`。
- マジック・フラッシュ召喚の手札は従来どおりクリックで即仮召喚 (ダイアログは出さない)。仮召喚中は出さない。
- 閉じる: 枠外クリック (キャプチャ段階で判定し `stopPropagation()` や再描画による DOM 切り離しより先に閉じる) / Esc / ✕ / 行の実行 / `doAct` / `selectCard` / `clearCardSelection` / サーバー状態更新 (`render(data)` で `data !== lastState`)。`BSPlaymatUI.tla` の不変条件 `InvPopoverValid` によりフェーズ跨ぎ残存を禁止。document click の選択解除除外対象に `#card-effect-popover` を含める。

## 12. Symbol Images (シンボル画像、🤖 2026-11-28 ユーザー指示)

- 軽減シンボル・シンボルは漢字 (`WebCardDto.reduction` / `symbols` の "緑緑緑") を表示せず、色ごとのシンボル画像 (インライン SVG) を並べる: `bsSymbolsHtml(str, size, fallback)` / `bsSymbolSvg(colorName)` (色は `BS_SYMBOL_COLORS`: 赤・紫・緑・白・黄・青・無)。外部画像には依存しない。
- 適用箇所: playmat2 の手札コストバッジ (`.hand-badge-cost` = コスト + 軽減シンボル)、インスペクタ (軽減・シンボル)、公開カードの通知。(🤖 旧 index.html の `formatReductionGems` は削除済み)

## 13. Mandatory Selection on Field (必須選択を盤面にも出す、🤖 2026-11-28 ユーザー指示)

- サーバー DTO: `WebGameStateDto.mandatory_selection` (= `hasMandatoryPendingEffects`)、`pending_effect` (`card_id` / `effect_type` / `description`)、各選択肢の `action_type` (GameAction.type) と `effect_target_id` (GameAction.effectTargetId)。
- `renderMandatorySelectionOnField(data)` (render の最後): 必須選択中は、選択肢の対象カード (`effect_target_id`、ステップ開始時効果はグループの `target_instance_id`) を両プレイヤーの場で強調 (`.effect-choice-target` + `🎯 ＋コア/回復/重疲労…` バッジ) し、カードクリックで `doAct` (同じカードに複数あればマウス位置で選ばせる)。対象の無い選択肢 (「指定しない」等) は盤面上部の `#mandatory-choice-prompt` にボタンで出す。右パネルの一覧も従来どおり使える。

## 14. Board JSON Editor (盤面 JSON 編集、🤖 2026-11-28 ユーザー指示 案b)

- playmat2 ヘッダーの「📝 盤面編集」→ `#board-edit-dialog`: `GET /api/state-json?room=` (SavedBoardDto: version/session/deck1/deck2/savedAt/state) を整形表示 → 編集して「適用」で `POST /api/load?room=` (本文 = JSON) → `render`。読み込みは `beforeChange` で履歴に積まれるので「戻る」で取り消せる。
- クライアントで `JSON.parse` 検証 (書式エラーは位置付きで表示)。サーバーの解析失敗は `GameSession.lastLoadError` を `message` に含めて 400 で返す。
- サーバーの `laxJson` は寛容 (ignoreUnknownKeys・isLenient・既定値) なので、省略・型違いの項目は既定値で補って読み込まれる (例: `{"state":{"turn":"x"}}` でも成功し空の盤面になる)。ダイアログに注意書きあり。検証用の局面作成 (未解決効果・コア配置など) に使う。

## 15. Flash Timing Marks (フラッシュの ⚡ 選択肢マーク、🤖 2026-11-28 ユーザー指示)

- フラッシュタイミング (`phase` に「フラッシュ」) で `can_act` のとき `renderFlashChoiceMarks(data)` (render の最後): 選択肢のあるカード (アクション一覧のセクション: フィールド = instanceId、手札 = カード番号) に `.flash-choice` (黄枠) と `⚡ <件数>` バッジ (`.flash-choice-badge`、カード中央・疲労でも正立) を重ねる。クリックは通常のカード操作 (手札のフラッシュマジック・フラッシュ召喚 → 仮使用/仮召喚、フィールド → 効果選択ダイアログ)。
- フラッシュしない (`action_type == "PASS_FLASH"`) は、フラッシュ手番 (`choosing_player`: 1 → `#p1-field-grid`、2 → `#p2-field-grid`) のフィールド見出し行 (`.field-header-bar`) に `⚡ フラッシュしない` ボタン (`.flash-pass-btn`、括弧書きの補足は非表示)。先頭の1行表示・Space とも併存。
- p1 側の場 = プレイヤー1、p2 側 = プレイヤー2 (`data.player` は視点/手番側なので、神視点で相手が手番だと `data.player` がプレイヤー2)。カード名の解決や「選ぶプレイヤーの場か」の判定は両プレイヤー・`choosing_player` で行う (`groupActionGroupsByCard` の手札名は両手札から探す)。

- 🤖 (2026-11-28) **ブロック宣言も同じスタイル**: `renderFlashChoiceMarks` はブロック宣言 (`phase` に「ブロック宣言」) でも動き、ブロックできるカードに `🛡 ブロック` (`.block-choice` 青枠・`.flash-choice-badge.block`)、選ぶプレイヤーのフィールド見出しに `💔 ブロックしない` (`action_type == "PASS_BLOCK"`、`.flash-pass-btn.block-pass`、括弧書きの補足は非表示)。カードのクリックは効果選択ダイアログ (BP の勝敗付き)。
- 🤖 (2026-11-29 ユーザー指示) `.flash-pass-btn` / `.flash-pass-btn.block-pass` は `.flash-choice-badge` と同一の塗りつぶしピル形状 (`padding: 3px 10px`, `border: 2px`, `border-radius: 14px`, `font-size: 12px`, `font-weight: 900`, `14px` 光彩) と脈動アニメーション (`flash-pass-pulse 0.9s ease-in-out infinite alternate`) に統一し、色のみ維持 (`⚡ フラッシュしない`: 黄 `#facc15`、`💔 ブロックしない`: 赤 `#f87171`)。疲労・重疲労の `.flash-choice-badge` も正立を保ったまま脈動。
- 🤖 (2026-11-28) **疲労カードの見切れ・重なり**: 90°回転したカードは見た目の幅が (高さ - 幅) 広がるため、`.mat-card.exhausted` に左右 `margin: 0 calc((var(--card-h) - var(--card-w)) / 2)`。

## 16. No Card-Specific Text in UI (🤖 2026-11-28)

- playmat2.html の処理・コメントにカード名・カード番号・カード固有効果名を書かない (コメントの例は `#<通し番号> <カード名>` など一般形)。
- 選択肢の分類は分類名の文言ではなく DTO の `action_type` (USE_MAGIC / FLASH_SUMMON / FLASH_EFFECT / PASS_FLASH / RESOLVE_PENDING_EFFECT / STEP_START_EFFECT …) で判定する (例: 手札クリックの即仮召喚判定は `action_type == "FLASH_SUMMON"`)。残課題: 必須選択バッジの文言 (`mandatoryChoiceLabel`) は説明文の単語から推定している。

## 17. Card Inspector Hover Switching Across Player & Opponent Zones (🤖 2026-11-29 ユーザー指示)

- `updateInspector(card)` (`server/web/playmat2.html`): 空プレースホルダ (`!card || (!card.card_no && !card.image_url && !card.name)`) では上書きしない。状態署名 `lastInspectedSig` により同一カード・同一状態の連続 `mouseover` 再描画を抑制。
- 自分・相手の全カード表示領域で `mouseenter` と `mouseover` の両方から `updateInspector` を呼び出す:
  - フィールドカード (`renderFieldCard`, `#p1-field-grid` / `#p2-field-grid`)
  - トラッシュ一番上のカード (`#p1-trash-pile` / `#p2-trash-pile`, `_topCard`)
  - トラッシュ一覧モーダル (`openTrashModal`, `#trash-gallery .mat-card`)
  - オープンされたカード通知 (`renderOpenedCards`, `.opened-card-item`)
  - 手札 (`renderHand`, `#p1-hand-row` / `#p2-hand-row`): GodMode (`viewer == 0`) や該当プレイヤー視点で DTO に実カード情報 (`card_no` または `image_url`) がある場合のみ相手手札もホバーで切り替える (制限視点の空オブジェクト `{}` では発火せず非公開情報を漏らさない)。`viewer == 2` で P1 側手札が非公開の場合も対称に `{}` プレースホルダとして扱う。
- `render(data)` の末尾 (`renderFlashChoiceMarks` 後) で `:hover` 中のカード (`_card`) またはトラッシュ (`_topCard`) を `updateInspector` に同期し、SSE や自動進行で DOM が再生成された直後もカーソル下のカード詳細表示を維持・更新する。


## 18. Attack Mark & Multi-Donor / Per-Row Cost Display (🤖 2026-11-29 ユーザー指示)

- アタック宣言 (`phase` に「アタック宣言」、フラッシュ・ブロック宣言を除く) のとき `renderFlashChoiceMarks` が、`action_type == "ATTACK"` の選択肢を持つフィールドのカード (`g.target_instance_id`) に `⚔ アタック` バッジ (`.flash-choice-badge.attack`、`.attack-choice` 橙枠) を重ねる。ブロックの `🛡 ブロック` と同じピル形状・`flash-badge-pulse 0.9s` 脈動で色のみ橙 (`#fb923c`)。パスボタンは出さない (ステップ終了は一覧先頭の行)。
- `formatActionOptionContent`: 詳細文 `(支払:A, B, 配置:C)` の **支払元が複数** でも全て連結して表示 (旧実装は最後の `支払:` 部分のみ)。`配置:` が出るまでの項目は支払扱い。
- `extractGroupCostPlacementBadge`: グループ内でコスト表記 (`コスト🔷🔷🔶` 等) が選択肢ごとに違う場合 (例: 軽減後コストの通常支払い=3個 / ソウルマジック=ソウル1個) は、先頭1件のコストをグループ見出しにせず、各行に `.badge-cost` を表示 (`opt._showCost`)。コスト抽出は `/^(コスト[^,、⚠▲]+)/u`。
- 検証: テンタクルアタック相当の局面 (コスト6・緑軽減3) は TLA+ が「軽減後3個 (ソウル含む組合せ可)」と「ソウル1個 (`CARD_SOUL_MAGIC`)」のみを列挙 (69件、全て支払元の組合せ違い) を確認。
