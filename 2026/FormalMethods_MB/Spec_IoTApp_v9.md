# サンプル:IoTDvM v9 仕様

<!-- 🤖 AI 生成: 2026-12-13 以下全体。IoTDvM v9 の readme.md・firestore.rules・device/frontend 実装から抽出。出典は各項目の括弧内 -->

# 対象

IoTDvM v9 (readme.md「概要」)。

| 構成要素 | 役割 |
| :--- | :--- |
| クラウドDB | Firebase (Firestore) |
| Front-end | クラウドDB を操作する SPA |
| Device (Agent) | PC 上で動作し、ネットワーク上の MFP と SNMP / MFPIF で通信してクラウドDB を更新 |

# DBコレクション構成 (readme.md「DBコレクション構成」)

- C1: `tenants/{tenantId}`
- C2: `tenants/{tenantId}/devices/{deviceId}`
- C3: `tenants/{tenantId}/devices/{deviceId}/config/{category}` (category は `DEVICE_CLONE_CATEGORIES` の 14 種)
- C4: `tenants/{tenantId}/devices/{deviceId}/queries/{queryId}`: アクション要求 (1 回だけ動作)
- C5: `tenants/{tenantId}/addressBook/{docId}`, `user/{userId}`, `user/{userId}/addressBook/{docId}`

モデル化対象のフィールド (readme.md「データ構造」):

| ドキュメント | フィールド |
| :--- | :--- |
| Device | `upTime`, `heartBeat`, `bootTime`, `polling-interval`, `remotemanagement`, `serialId`, `ip`, `snmpData` |
| Query | `type` (`collectDeviceClone` / `applyDeviceClone` / `managePower`), `state`, `result`, `message`, `expiresAt`, `startedAt`, `finishedAt`, `upTime` |

# DBルール (firestore.rules, readme.md「DBルール」)

- R1: 全ドキュメントの create / update で `request.resource.data.upTime == request.time`。
- R2: 列挙数上限 50 はクライアント規約 (`limit(50)`)。ルールの `withinListLimit()` は常に `true`。
- R3: `queries` の存続期間は 24 時間。Front-end の `cleanupOldQueries()` が要求の追加/参照の直前に `upTime` が 24 時間より古いドキュメントを削除 (MfpScreen.kt:47-48)。
- R4: 全アクセスに `withinDevWindow()` = `request.time < timestamp.date(2026, 12, 1)` (firestore.rules:5-6)。
- R5: `request.auth` の条件なし (firestore.rules 全体)。全コレクションで同一ルール。

# 機器監視 (Device)

- E1: IP 範囲全体の SNMP スキャンを起動直後と `-r` 秒 (既定 3600) 毎に実行。発見機器の `heartBeat` / `upTime` / `snmpData` / `polling-interval` / `bootTime` を毎回書込み (snmp.kt:406-442)。
- E2: 発見機器を 10 秒間隔 (`DEVICE_POLL_INTERVAL_MS`) で個別ポーリング。前回書込み値 (`lastMfp`) から変化した場合のみ書込み、`heartBeat` も同時に更新 (snmp.kt:582-600)。
- E3: 個別ポーリングの書込みは `DEVICE_DB_WRITE_MIN_INTERVAL_MS` (60000 ms) 以上の間隔に間引く。間引かれた場合は `lastMfp` を更新せず、次回以降のポーリングで再試行 (snmp.kt:586-611)。
- E4: `bootTime` は書込みのたびに `現在時刻 - sysUpTime` で再計算 (snmp.kt:320-326, 432-441, 497-502)。

# アクション要求 (queries)

- Q1: Front-end が `state = "requested"`, `expiresAt = 現在時刻 + 期限` (managePower 5 分、collectDeviceClone / applyDeviceClone 10 分) で作成 (MfpScreen.kt:53-56)。
- Q2: Device は `state == "requested"` かつ `limit(50)` で購読。処理済み ID 集合 (`handled`) と実行中フラグ (`busy`) で 1 件ずつ、各 ID を 1 回だけ実行 (ConfigCollector.kt:449-482)。
- Q3: 状態遷移 `requested` → `running` → `done`。`result` は `ok` / `expired` / `error`。
- Q4: キャンセル: Front-end は `requested` の要求を削除 (MfpScreen.kt:1019, 1283)。Device は実行開始時 (`claimQuery`) に再読取りし、削除済み、または `state != "requested"` なら何も送らず終了 (ConfigCollector.kt:240-252)。
- Q5: 期限: 購読時点の内容 (`finishIfExpired`) と `claimQuery` 時点で `expiresAt` を Device のローカル時刻と比較。期限切れなら `state = "done"`, `result = "expired"` (機器へは送らない)。`expiresAt` のない要求は期限なし (ConfigCollector.kt:207-237)。
- Q6: 送信前チェック (managePower / applyDeviceClone): 機器ドキュメントなし、`remotemanagement != true`、SNMP 無応答 (2 秒)、シリアル不一致のいずれかなら送信せず `state = "done"`, `result = "error"`。チェック中は `requested` のまま (ConfigCollector.kt:280-297)。
- Q7: 実行手順: `claimQuery` (読取り) → `markRunning` (`state = "running"` に更新) → 機器へ送信 → `finishQuery` (`state = "done"`)。各手順は別々の DB 操作。`markRunning` の結果 (削除済みで更新失敗) は使われない (ConfigCollector.kt:196-205, 313, 323, 365, 437)。

# 検証する性質

- V1 (R1): 許可された create / update では `upTime == request.time`。
- V2 (R4): 2026-12-01 以降は全アクセス拒否。
- V3 (Q2): 実行中は 1 件以下。各 ID の実行開始は 1 回以下。
- V4 (Q4): キャンセルされた要求は機器へ送られない。
- V5 (Q5): `claimQuery` 時点で期限切れの要求は機器へ送られない。
- V6 (E2/E3): 個別ポーリングの書込み間隔は 60000 ms 以上。無変化では書き込まない。
- V7 (E4): 書込み後の `bootTime` は書込み時点の sysUpTime と整合 (`bootTime + sysUpTime = 書込み時刻`)。
- V8 (R3): `cleanupOldQueries()` 直後、`upTime` が 24 時間より古い要求は残らない。

# readme と実装の差異 (v9 内)

| 項目 | readme.md | 実装 |
| :--- | :--- | :--- |
| `bootTime` | sysUpTime が減った場合のみ更新 (118 行) | 書込みのたびに再計算 (snmp.kt:432-441) |
| `polling-interval` | 既定 3600000 = `-r` × 1000 (134 行) と、既定 60 秒 (「主要機能」) が併存 | 60000 を書込み (snmp.kt:417, 456) |
| 送信前チェック NG | `state="error"` (661 行) | `state="done"`, `result="error"` (ConfigCollector.kt:300) |
| applyDeviceClone | Agent 側は現状未実装 (465 行) | advanced-settings / network のみ実装 (ConfigCollector.kt:337, 350-353) |
