---
name: tla-plus
description: TLA-Plus ワークスペース（バトルスピリッツ TLA+ 仕様 BSChoices.tla / BSField.tla、TLC 検証、日本語マッピングフィルタ tla2nl.py / tla2nl.html、プレイマット可視化、s4_tictactoe FastTool Kotlin 連携、テスト・検証手順）の設計・運用リファレンス。TLA+ 仕様改修・tla2nl.html UI 改修・プリセット同期・TLC/テスト実行時に参照。
generated: AI
update: 2026-12-05
---

<!-- 🤖 AI 生成: 2026-11-28 作成。TLA-Plus ワークスペースの仕様・実装・検証知見に基づく -->
<!-- 🤖 AI 更新: 2026-11-28 公式ルールマニュアル照合による BSChoices.tla 修正 (11ステップ化・ブロック宣言フラッシュ廃止・ノーブロックもバトル解決経由)、.gitignore、検証手順を反映 -->
<!-- 🤖 AI 更新: 2026-11-28 TLC を局面ごとの選択肢列挙エンジンとして使う手法 (2b)、tla2nl.html プリセット不一致を追記 -->
<!-- 🤖 AI 更新: 2026-12-05 s4_tictactoe (Kotlin + tla2tools FastTool JVM 直接評価) および追跡下生成物の注意点を追記 -->

# tla-plus — TLA-Plus ワークスペース設計・運用リファレンス

## 1. ディレクトリ・ファイル構成

ワークスペースルート: `C:\Users\kyoya\projs\samples\2026\TLA-Plus`

| パス | 役割 |
| :--- | :--- |
| `s1_safe/Counter.tla`, `Counter.cfg` | 安全なマルチプロセス加算仕様 |
| `s2_unsafe/Counter.tla`, `Counter.cfg` | 競合バグを含む比較用仕様 |
| `s3_battlespirits/BSChoices.tla` | バトルスピリッツ局面別選択肢列挙・11ステップ状態遷移・7不変条件（`EXTENDS BSField`） |
| `s3_battlespirits/BSField.tla` | 色 (`Colors`, `RedReq`)・カード定義 (`C_*`)・盤面 (`SampleP1/P2`, `InitP1/InitP2`) モジュール |
| `s3_battlespirits/BSChoices.cfg` | TLC 設定（`SPECIFICATION Spec` と 7 つの `INVARIANT`） |
| `s3_battlespirits/BSChoices.map.json` | バトスピ用語の日本語ドメインマッピング辞書 |
| `s3_battlespirits/mise.toml` | Java / Python 3.12 / `tla2tools.jar` (`1.7.4`) および `tlc` / `summary` / `export` / `nl*` タスク定義 |
| `s3_battlespirits/out.txt` | `mise run export` による TLC 実行出力ログ（`.gitignore` 対象・git 追跡解除済み） |
| `s3_battlespirits/states/` | TLC メタディレクトリ（実行毎の状態キュー `.st` / 指紋集合 `.fp`、`-recover` 用。`.gitignore` 対象・git 追跡解除済み） |
| `s3_battlespirits/.gitignore` | `/out.txt`, `/states/` を除外 |
| `tla2nl.py` | TLA+ → 日本語自然言語変換 CLI（`--mode cards/md/plain/side-by-side/json`, `--section`, `--only`, `-` 標準入力対応） |
| `tla2nl.html` | 単一ファイル・オフライン動作版 Web アプリ（`#tla2nl-presets` / `#tla2nl-engine` / `#tla2nl-ui`） |
| `test_tla2nl.py` | `tla2nl.py` 用 Python ユニットテスト（13件） |
| `test_tla2nl_html.mjs` | `tla2nl.html` 用 Node.js ユニットテスト（16件、`vm` サンドボックス実行） |
| `s4_tictactoe/TicTacToe.tla`, `TicTacToe.cfg`, `module.yaml`, `src/Main.kt` | 🤖 3×3 2次元配列の三目並べ TLA+ 仕様と、Kotlin (JVM / Amper `kotlin.bat`) から `tla2tools` の `tlc2.tool.impl.FastTool` (`initStates` / `getNextStates` / `CurrentStatus` 式評価) を直接呼び出す対話 CLI (`TlaTicTacToe`)。外部プロセス起動や `PrintT` 文字列パースなしで TLA+ 状態遷移を実行する最小構成 |

---

## 2. バトルスピリッツ TLA+ 仕様 (`BSChoices.tla` + `BSField.tla`)

1. **モジュール分割 (`BSChoices.tla` / `BSField.tla`)**
   - `BSField.tla` (`EXTENDS Integers`) にデータ定義（`Colors`, `RedReq(r, b)`, `CardIds`, `C_S_cost2`..`C_Opp_flash`, `SampleP1/P2`, `InitP1/InitP2`）を分離。
   - `BSChoices.tla` は `EXTENDS Integers, FiniteSets, TLC, BSField` で継承し、ルール・選択肢列挙・`SampleChoices`・`ASSUME`・状態遷移・不変条件を記述。
   - `CoreConservation` の `initN` は `TotalNormal(InitP1)` / `TotalNormal(InitP2)` を直接参照して初期盤面と自動連動。

2. **実装済みバトスピルール（根拠: `BSRuleEngineServer/engine/src/Rules.kt`, `Model.kt`, 公式ルールマニュアル）**
   - 公式ルールマニュアル: [Official Rule Manual (Standard), asia-en](https://asia-en.battlespirits.com/pdf/official-rule-manual_standard.pdf)（英語・45頁。日本語総合ルール原文は未取得）。Rules.kt と齟齬がある場合はマニュアルを優先。
   - **コスト軽減**: 軽減は強制（過剰支払い不可）で、`RedReq` により色別の記載軽減シンボル数が上限（マニュアル p.21-22 一致）。疲労スピリット・0コアの Lv1 ネクサスもシンボル数に含む（Rules.kt 準拠。疲労時の扱いはマニュアル記載なし）。
   - **アタック/ブロック制限**: `ReadySpirits(p)` は回復状態 (`~f.exh`) かつ Lv1 以上のスピリットのみ対象（ネクサス・疲労・Lv0 除外）。召喚ターンのスピリットもアタック可（マニュアル p.26）。
   - **フラッシュ**: 使用可能なのは `MAIN` / `MAIN_2`（フラッシュマジック含む全種）と 2 回の `FLASH_TIMING`（アタック後・ブロック後）のみ。両 `FLASH_TIMING` とも防御側（`chooser = 2`）から優先権、使用毎に交互、連続2パスで終了（マニュアル p.28-29）。
   - **ブロック宣言**: `BLOCK_DECLARATION` の選択肢は `Block` / `NoBlock` のみ（フラッシュ不可）。ブロックありは第2 `FLASH_TIMING` を経て `BATTLE_RESOLUTION`、`NoBlock` は直接 `BATTLE_RESOLUTION` へ。
   - **バトル解決 (`StepBattleRes`)**: ブロックなし → アタッカーのシンボル数だけライフ減少（コアは防御側リザーブへ、ライフ 0 で `END`）。ブロックあり → BP 比較（低い方破壊・同値相打ち）、ブロッカー離脱時もブロック成立でライフ不変（マニュアル p.26-27）。
   - **コア管理**: 通常コアは同値な到達盤面の重複を除外し、ソウルコア (`SoulUses`) は未使用/`pay`/`place` を区別。`SwapCore`（ソウルコア交換）と再帰 `DistsNRec(total, srcs, avN)` によりハードコード上限なしで配分を列挙。
   - **11ステップ状態遷移・ターン/フォーマット**: `START` → (`CORE` は `turn > 1` のみ) → `DRAW` → `REFRESH` → `MAIN` → `ATTACK_DECLARATION` ⇄ (`FLASH_TIMING` / `BLOCK_DECLARATION` / `BATTLE_RESOLUTION`) → (`MAIN_2` は `format = "STANDARD"` のみ) → `END`。`ATTACK_START` はマニュアルに独立手順がないため廃止（先攻1ターン目のスキップ対象: コア/アタック/第2メイン、ドローは実施 = マニュアル p.18 一致）。
   - **7不変条件**: `TypeOK`, `CoreConservation`, `ChooserInvariant`, `FirstTurnInvariant`, `FormatInvariant`, `NoVanishedOnField`, `BattleInvariant`（`BATTLE_RESOLUTION` 時は `attacker # "NONE"` のみ要求、`blocker` は `NONE` 可）。

2a. **Rules.kt（Kotlin 実装）との関係**
   - 2026-11-28 に Kotlin 側も修正済み（ブロック宣言中フラッシュ廃止・`PASS_BLOCK` もバトル解決経由・ダメージ=シンボル数・アタッカー離脱でバトル終了・破壊時/ブロッカーのバトル終了時効果・構造化フラッシュ判定・未解決効果中のステップ終了禁止）。詳細は `BSRuleEngineServer/.agents/skills/bs-rule-engine-dev/references/core_rules.md` の Fixed 表。
   - Kotlin はアタッカーが第1フラッシュ中に場を離れるとブロック宣言へ進まずバトル終了。本仕様 (s3) はブロック宣言へ進む（ダメージ0）ため差異あり。
   - `Step.ATTACK_START` enum は存在するが `advanceStep` は `MAIN` → `ATTACK_DECLARATION` 直行。
   - エンジン実装と同じ選択肢を TLC で列挙する別仕様: `2026/BSRuleEngineServer_TLA/tlaengine/spec/`（基本ルール `BSEngineRules.tla`・カード固有ルールは1カード1ファイル `BSCard_<カード番号>.tla`（まとめ `BSCardRules.tla`）・合成 `BSEngineChoices.tla`。局面は `BSEngineState.tla` として自動生成、Kotlin 列挙との照合テストあり）。
   - TLA+ 側の未モデル化: スタートステップのデッキ0枚敗北・ドローのデッキ/手札変化・カード固有効果・強制ブロック・ターン交代（`active = 1` 固定、`END` で `done`）。
   - `BSChoices.map.json` に廃止済み `StepAttackStart` / `ATTACK_START` の訳語が残存（無害）。

2b. **TLC を局面ごとの選択肢列挙に使う手法（`BSRuleEngineServer_TLA/tlaengine` で実証）**
   - 局面を定数だけのモジュール（`BSEngineState.tla`）として毎回生成し、仕様側は `ASSUME PrintT(<<"BSCOUNT", Cardinality(Choices)>>)` と `ASSUME \A ch \in Choices : PrintT(<<"BSCHOICE", ch>>)` で出力。TLC 起動用に `VARIABLE dummy` / `Init` / `Next == UNCHANGED dummy` の最小状態機械を置く（cfg は `INIT Init` / `NEXT Next`）。
   - PrintT の長い値は複数行に整形されるため、出力全体を `<<`・`{`・文字列・整数・TRUE/FALSE の簡易パーサで読む。件数（BSCOUNT）と照合して取りこぼしを検出。
   - 選択肢は異種タプルの集合（先頭要素をタグ: `"PLAY"` / `"MOVE"` / `"CARD_ATTACK"` …）で表すと TLC の集合正規化で問題なく扱える。関数を含めると `:>` / `@@` 表記になるので `{<<key, value>>}` の集合に変換して出力。
   - TLC の `-metadir` 配下は秒単位の時刻名のため、連続実行で「directory already exists」になる → 実行ごとに親ディレクトリを分ける。`-config` に絶対パス（区切り混在）を渡すと見つからないことがある → 作業ディレクトリへ `cd /d` して相対名で起動（cfg は既定の `<Spec>.cfg`）。`-cleanup` で状態ファイルを削除。1回の起動で約 1.1〜1.8 秒。
   - 文字列リテラルは ASCII で扱う（非 ASCII は `_u<16進>` に置換、系統名は `"sys:7532,9b5a"` のようにコード化）。モジュール名は識別子（カード番号のハイフンは `_`: `BSCard_26RSD03_001`）。同じモジュールを複数経路で EXTENDS しても問題ない。
   - カード固有ルールは1カード1ファイル（`BSCard_<番号>.tla`、共通 `BSCardCommon.tla`、まとめ `BSCardRules.tla`）。実装（Kotlin）との一致は同一局面の列挙を多重集合で比較する照合テスト（固定局面 + 固定シードのランダム進行）で担保。

3. **既知の抽象化（`CardLevel`）**
   - `CardLevel(f) == IF CardCores(f) >= f.lv1 THEN 1 ELSE 0` として Lv1 維持・消滅判定のみを表す 2 値モデルを採用。
   - 公式ルール（および `Model.kt` の `levelFor`）にある **Lv2 以上（複数 Lv コスト表）・ソウルコア条件による Lv2（《真界放》）・アルティメット（最低 Lv3）・ブレイヴ合体・消滅待機状態** は現状の仕様スコープ外。

4. **TLC 実行とベースライン検証結果**
   - `s3_battlespirits` で `mise run export`（または `mise run summary`）を実行。
   - 現行ベースライン（`BSChoices.tla` + `BSField.tla`、2026-11-28 マニュアル準拠修正後）:
     - 選択肢数サマリー: `MAIN: 172`, `ATTACK_DECLARATION: 2`, `FLASH_TIMING: 5`, `BLOCK_DECLARATION: 2`, `MAIN_2: 172`, その他ステップ `1`
     - 完全状態空間: `65809 states generated, 30673 distinct states found, 0 states left on queue`, depth 26 (`Model checking completed. No error has been found.`)
     - （修正前: `BLOCK_DECLARATION: 6`, `65541 / 28737`）
   - 作業ツリーを汚さない検証: `java -XX:+UseParallelGC -jar "$(mise where http:tla2tools)/tla2tools.jar" -metadir <scratch> -config BSChoices.cfg BSChoices.tla`（`states/` を生成しない）。アクション到達確認は `-coverage 1` を付けて `<StepXxx ...>: 到達数:評価数` を確認。

---

## 3. TLA+ 日本語マッピングフィルタ (`tla2nl.py` / `tla2nl.html`)

1. **構成と入力方法 (`tla2nl.html`)**
   - `<script id="tla2nl-presets">` (`globalThis.TLA2NL_PRESETS`: `bschoices`, `bsfield`, `counter_safe`, `counter_unsafe`)、`<script id="tla2nl-engine">` (`globalThis.Tla2Nl`)、`<script id="tla2nl-ui">` の 3 ブロックで構成。
   - `fetch` は使わず、埋め込みプリセット選択 / ファイル読込ボタン / ドラッグ＆ドロップ / テキストエリア直接編集でソースを読み込む（ファイル名に `field` を含むか `フィールド (.tla)` タブ選択中の `.tla` 読込は `#editorField` へ読込）。

2. **UI・ナビゲーション仕様**
   - 左右 50/50 分割。左タブは `TLA+ ソース (.tla)` / `フィールド (.tla)` / `TLC 設定 (.cfg)` / `用語辞書 (.map.json)`。
   - `#editorTla` 上に透過入力＋背面 `#tlaHighlight` ハイライト・`#lineGutter` 行番号同期を実装（`mousemove` 時に `hitTestHighlightSymbol` でホバーシンボルへ `.sym-hover` と `cursor: pointer` を付与）。
   - **定義ジャンプ & マウス Y アンカー**: `resolveSymbolAtOffset`（`LET`・引数・束縛変数 `srcs` 等のローカルスコープ解決対応）および別モジュール `state.fieldSymIndex` (`BSField.tla`) へのクロスジャンプに対応。`computeJumpScrollTop` によりクリックした `e.clientY` 位置にジャンプ先行の中央を揃えてスクロール（`ed.focus({ preventScroll: true })` + `setSelectionRange` の後に `scrollTop` 設定）。`← 戻る` (`Alt+←`) は `{ tab, line }` 履歴で元タブへ戻る。
   - **フローティング参照一覧 (`#refPopover`)**: 定義名・カードヘッダの定義名・`参照 N` ボタンをクリックすると `computePopoverPosition` でクリック位置近く（下端では上へ反転）に参照行一覧を表示（`#editorTla` クリック時は `document` 閉じリスナー誤爆防止のため `e.stopPropagation()` 必須。CSS は `.ref-popover[hidden] { display: none; }` 必須）。

3. **プレイマット盤面可視化 (`extractBsBoards` / `renderBsBoardSection`)**
   - `extractBsBoards(mod, sourceText, extraModules)` が `mod` および `BSField.tla` 等の `extraModules` からカードテンプレート・`SampleP1/P2`・`InitP1/P2` をリアルタイム解析し、Lv1 維持・シンボル集計・軽減後実コスト・アタック/ブロック可否を自動算出。
   - `すべて` / `盤面` / `データ` ピル選択時（`cards` モード）にプレイマットを描画。通常コア（シアン）・ソウルコア（赤紫★）・ライフ（金）・疲労（破線横型）・0コアネクサスを表示し、各カードクリックで該当タブ（`sourceTab`: `"tla"` / `"field"`）の該当行へジャンプ。

4. **UI 維持制約（削除済み要素を復活させない）**
   - ヘッダーの「ブラウザ単体・オフライン動作版」文言、および右ペイン上部の固定 `#cursorLineBox` / `#refPanel` はユーザー指示により削除済みのため、再追加しない。

5. **プリセット同期ルール**
   - `s3_battlespirits/BSChoices.tla`, `BSField.tla`, `BSChoices.cfg`, `BSChoices.map.json`, `s1_safe/Counter.*`, `s2_unsafe/Counter.*` を変更した場合は、必ず `tla2nl.html` 内の `<script id="tla2nl-presets">` を実ファイル内容から機械同期する（`test_tla2nl_html.mjs` の `embedded presets match workspace files` がバイト単位の一致を検証）。
   - 🤖 既知の不一致（2026-11-28 時点・未対応）: `BSChoices.tla` 修正後に同期しておらず、`test_tla2nl_html.mjs` の `embedded presets match workspace files` が失敗する。

---

## 4. テスト・検証手順と環境上の注意点 (Windows / PowerShell)

1. **テストコマンド**
   - Python テスト: `mise exec python@3.12 -- python -W error -m unittest -v test_tla2nl.py`
   - Node HTML テスト: `node --test test_tla2nl_html.mjs`
   - TLC モデル検査: `s3_battlespirits` で `mise run export`（完了出力を `out.txt` へ保存）
   - 🤖 **リポジトリ衛生上の注意 (2026-12-05 確認)**: `__pycache__/*.pyc` および空の `s3_battlespirits/states/26-11-17-*` が git 追跡下に残存している。また `test_tla2nl_html.mjs` の `embedded presets match workspace files` は `BSChoices.tla` 未同期のため引き続き失敗する。

2. **環境上の注意点**
   - **公式ルール PDF の読取**: Read ツールの PDF 描画は pdftoppm 未導入で不可。Git Bash の `/mingw64/bin/pdftotext -layout in.pdf out.txt` で抽出（英語 PDF は可、日本語フロアルール PDF は抽出不可）。
   - **PowerShell 5.1**（Claude Code の PowerShell ツールは 7+ のため `&&` 可）: `&&` 演算子は使えないため `;` と `if ($LASTEXITCODE -eq 0)` を使用。`foreach (...) {} | ...` 形式の直接パイプも構文エラーになるため配列変数経由または `$(foreach ...)` を使う。
   - **Python**: グローバル PATH の `python` は Windows Store エイリアスに当たるため、`mise exec python@3.12 -- python`（または `s3_battlespirits` 内の `mise run`）経由で実行する。
   - **Node `vm` テスト**: `test_tla2nl_html.mjs` は `vm.runInNewContext` で `Tla2Nl` を評価するため、`assert.deepEqual` 時は `{ ...obj }` や `Array.from(arr)` でホスト realm に正規化して比較する。
   - **視覚検証**: デスクトップ全体のスクリーンショットは `winops` スキル（`mise run winops ss primary <path>`、`CopyFromScreen` 単体呼び出しは非対話セッションで `"The handle is invalid"` になるため `winops` を使用）。`tla2nl.html` 単体のブラウザ確認は Chrome `--headless=new --remote-debugging-port=0` + Node 組み込み `WebSocket` (CDP) で行う。
