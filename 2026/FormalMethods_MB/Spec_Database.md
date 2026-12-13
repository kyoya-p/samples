# サンプル:データベース仕様(Firestore)

<!-- 🤖 AI 生成: 2026-12-13 以下全体。Firebase 公式ドキュメント (末尾「参照」) を Web 調査して要約 -->

# 対象

Web アプリ (Firebase JS SDK, モジュラー API) から利用する Cloud Firestore (Standard edition)。

# 前提: アプリ組込み

- P1: Firebase コンソールでプロジェクト作成。プロジェクト ID は作成後変更不可。
- P2: プロジェクトに Web アプリを登録し、構成オブジェクト `firebaseConfig` を取得。
- P3: `initializeApp(firebaseConfig)` で Firebase App を生成。App は共通構成を保持し、各サービス間で認証を共有。
- P4: `getFirestore(app)` で Firestore インスタンスを取得。

# データモデル

- D1: NoSQL・ドキュメント指向。テーブル/行はなく、ドキュメントをコレクションに格納。
- D2: ドキュメントは必ずコレクションに属する。コレクションはドキュメントのみを含む (フィールド・コレクションを直接含まない)。
- D3: パスはコレクションとドキュメントが交互。ドキュメントはサブコレクションを持てる (最大 100 階層)。
- D4: ドキュメント ID はコレクション内で一意。指定または自動生成。
- D5: コレクション/ドキュメントはデータ書込み時に暗黙作成。全ドキュメント削除でコレクション消滅。
- D6: ドキュメント削除でサブコレクションは削除されない。
- D7: スキーマレス。同一コレクション内でフィールド構成・型が異なってよい。
- D8: 型: 64bit 整数, 浮動小数 (IEEE 754 倍精度), 真偽, 文字列, バイト列, 日時 (マイクロ秒), 地理座標, 配列, マップ, 参照, ベクトル, Null。配列の要素に配列は不可。

# 制限値

| 項目                           | 上限                                                |
| ------------------------------ | --------------------------------------------------- |
| ドキュメントサイズ             | 1 MiB (1,048,576 bytes)                             |
| フィールド値サイズ             | 1,048,487 bytes                                     |
| ドキュメント ID / フィールド名 | 1,500 bytes, `/` 不可, `.` `..` 不可, `__.*__` 不可 |
| ドキュメント名 (パス)          | 6 KiB                                               |
| マップ/配列の入れ子深さ        | 20                                                  |
| API リクエストサイズ           | 10 MiB                                              |
| トランザクション               | 270 秒, アイドル 60 秒, ロック期限 20 秒            |

# 書込み操作

- W1: トランザクション = 読取りと書込みの集合。バッチ書込み = 書込み (`set` / `update` / `delete`) のみの集合。
- W2: いずれもアトミック。全操作成功か、全操作未適用。部分適用なし。
- W3: トランザクション内では読取りを書込みより先に実行。書込み後の読取りは失敗。
- W4: トランザクションで読んだドキュメントが外部で変更された場合、自動で再実行 (有限回)。トランザクション関数は複数回実行されうる。
- W5: バッチ書込みは再試行なし。
- W6: オフライン時、トランザクションは失敗。バッチ書込みは実行される。
- W7: `set()` は未存在のドキュメントを作成、既存のドキュメントは上書き (`{ merge: true }` 指定時を除く)。

# オフライン

- O1: Web ではオフライン永続化はデフォルト無効。`initializeFirestore(app, {localCache: persistentLocalCache({})})` で有効化。対応ブラウザは Chrome / Safari / Firefox。
- O2: キャッシュはセッション間で自動消去されない。
- O3: オフライン中の書込みはキューに保持し、再接続時に送信。同一ドキュメントへの複数変更は後勝ち (last write wins)。
- O4: オフライン読取りはキャッシュから返却。キャッシュにない単一ドキュメントはエラー、キャッシュにないコレクションクエリは空結果。
- O5: リスナーの `fromCache` が `true` の場合、データはキャッシュ由来で古い/不完全の可能性あり。

# セキュリティルール

- S1: 構造 `service cloud.firestore { match /databases/{database}/documents { match <path> { allow <op>: if <cond>; } } }`。`match` はコレクションでなくドキュメントを指す。
- S2: 操作: `read` = `get` (単一) + `list` (クエリ)、`write` = `create` + `update` + `delete`。
- S3: デフォルト拒否。許可されたドキュメントのみアクセス可。要求中のいずれかのパスが拒否されれば要求全体が失敗。
- S4: 複数 `match` が一致する場合、いずれかの条件が `true` なら許可。
- S5: ルールは一致したパスのみに適用。親のルールはサブコレクションに及ばない。再帰ワイルドカード `{name=**}` は version 2 で 0 階層以上に一致。
- S6: サーバークライアントライブラリはセキュリティルールを経由しない。
- S7: `exists()` / `get()` / `getAfter()` の呼出しは 1 要求あたり 10 回 (複数ドキュメント読取り・トランザクション・バッチは 20 回)。`match` の入れ子は最大 10。

# 参照

- https://firebase.google.com/docs/web/setup
- https://firebase.google.com/docs/firestore/data-model
- https://firebase.google.com/docs/firestore/manage-data/data-types
- https://firebase.google.com/docs/firestore/quotas
- https://firebase.google.com/docs/firestore/manage-data/add-data
- https://firebase.google.com/docs/firestore/manage-data/delete-data
- https://firebase.google.com/docs/firestore/manage-data/transactions
- https://firebase.google.com/docs/firestore/manage-data/enable-offline
- https://firebase.google.com/docs/firestore/security/get-started
- https://firebase.google.com/docs/firestore/security/rules-structure
