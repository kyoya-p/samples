---
name: link-cert-verifier
description: >-
  Chrome 拡張 LinkCertVerifier: 右クリックメニュー「リンクのアドレスを検証」で
  リンク先へ遷移（HTTP GET）せずに URL 安全性・DNS 解決・TLS 証明書チェーンを検証表示する MV3 拡張機能と
  Node.js Native Messaging Host (com.kyoya.link_cert_verifier) の構成・規約・検証手順。
---

# LinkCertVerifier 運用・開発スキル

## ファイル構成（拡張フォルダルート基準）
- `manifest.json`: MV3 定義（`contextMenus`, `nativeMessaging`, `activeTab`, `scripting`, `storage`、固定公開鍵 `key` により ID `pfkihokdnpmhbgdgpghoahkhmiibgojl` を維持）
- `background.js`:
  - `MENU_ID = 'lcv-verify-link-address'`（タイトル: `リンクのアドレスを検証`, `contexts: ['link']`）
  - `chrome.runtime.sendNativeMessage('com.kyoya.link_cert_verifier', ...)` で Node ホストを呼び出し、未登録時は URL 構文/偽装解析＋登録コマンド案内 (`nativeHostMissing: true`) へフォールバック
  - 通常タブへは `chrome.scripting.executeScript({ files: ['viewer.js', 'content.js'] })` でオンデマンド注入、`chrome://` 等注入不可ページは `result.html?requestId=...` のポップアップウィンドウを開く
- `viewer.js`: `window.__LCV_VIEWER__` として結果 HTML・CSS・コピー/再検証イベントを提供（すべての動的値は `escHtml` でエスケープ必須）
- `content.js`: `#link-cert-verifier-host` に `attachShadow({ mode: 'open' })` でドラッグ移動可能な検証モーダルを構築
- `result.html` / `result.js`: `requestId` 待機モードと `mode=popup`（手動 URL 入力 / アクティブタブ検証）を兼用
- `host/host.js`:
  - stdout は 4-byte UInt32LE 長 + UTF-8 JSON 専用（`console.log = console.error` に転送済み）
  - `tls.getCACertificates('default')` + `tls.getCACertificates('system')` を結合して Windows 信頼ストアも反映
  - `tls.connect({ rejectUnauthorized: false })` で期限切れ・ホスト名不一致・自己署名時も証明書チェーンを取得し、`socket.authorized` / `tls.checkServerIdentity` / `crypto.X509Certificate` で詳細評価
  - デフォルトは TCP + TLS ハンドシェイクのみ（`followRedirects: true` 明示時のみ `HEAD` リクエスト）
- `host/host.cmd` / `host/install.js`: `HKCU\Software\Google\Chrome\NativeMessagingHosts\com.kyoya.link_cert_verifier` と Edge 側の登録/解除

## Native Messaging Host の仕組みと `install.js` の必要性
- **なぜ Native Host が必須か**: Chrome/Edge 拡張機能（MV3）はブラウザのサンドボックス内で動作するため、ページ遷移せずに生の TCP/TLS ソケット接続や X.509 証明書チェーンの取得ができない。そのため TLS 検証はローカルの Node.js (`host/host.js`) に委譲している。
- **なぜ `node host/install.js` の事前実行が必要か**:
  - Chrome/Edge の Native Messaging 仕様上、ブラウザは拡張機能から直接ローカルコマンドを起動したりレジストリを書き換えたりできない。
  - OS の HKCU レジストリ（`Chrome` / `Edge` の `NativeMessagingHosts\com.kyoya.link_cert_verifier`）にマニフェスト JSON のパスが登録されており、かつ `host/com.kyoya.link_cert_verifier.json` の `"path"` に `host/host.cmd` の**絶対パス**（相対パス不可）が記載されている必要がある。
- **再実行が必要なタイミング**: 新しい PC・ユーザー環境へ導入した初回、および `LinkCertVerifier` フォルダを別のパスへ移動したとき（1 回のみ）。
- **未登録時の挙動**: `Specified native messaging host not found.` となり TLS 証明書取得・検証は行われないが、拡張機能単体で完結する URL 構文解析・なりすまし（Punycode 等）警告と登録コマンド案内までは動作する。

## 配置移動・ポータビリティ前提の設計規約
- **ファイル配置は移動する前提とする**: 拡張フォルダの配置先やユーザー環境が変わることを前提とし、コード・UI 案内・ドキュメント・コマンド例に特定ユーザー名や絶対パス（例: `C:\Users\...\LinkCertVerifier`）をハードコードしない。
- **実行時パス解決の徹底**:
  - `host/install.js` は `__dirname` 基準で `host.cmd` と `manifest.json` を解決し、`host/com.kyoya.link_cert_verifier.json` の生成と HKCU レジストリ登録を行う。
  - `host/host.cmd` は `%~dp0` と `%USERPROFILE%` / `PATH` を用いて `node` と `host.js` を解決する。
  - フォルダを移動した際や別環境へコピーした際は、移動先のディレクトリで `node host/install.js` を再実行すればよい。
- **拡張機能 UI の案内表記**: Chrome MV3 拡張機能からはローカルディスク上の自身の配置パスを取得できないため、`background.js` / `viewer.js` の未登録時コマンド案内には `<LinkCertVerifierのフォルダ>\host\install.js` 等のプレースホルダーを用いる。

## 検証手順・落とし穴
1. **構文チェック**（拡張フォルダ直下、またはリポジトリルートから相対パスで実行）:
   ```powershell
   $node = if (Get-Command node -ErrorAction SilentlyContinue) { "node" } else { "$env:USERPROFILE\AppData\Local\mise\shims\node.exe" }
   & $node -c background.js
   & $node -c viewer.js
   & $node -c content.js
   & $node -c result.js
   & $node -c host/host.js
   & $node -c host/install.js
   ```
2. **Native Host 単体試験 & 登録**:
   - `require('./host/host.js').verifyLink(...)` で `https://`、Punycode、`http://`、自己署名/期限切れ等の判定を確認する。
   - `node host/install.js` を実行して `host/com.kyoya.link_cert_verifier.json` 生成と HKCU レジストリ登録を行う。
   - `host/host.cmd` へ Native Messaging バイナリフレーム（4-byte LE + JSON）を流し、`ping` / `verifyLink` が壊れていない（stdout 汚染がない）ことを確認する。
