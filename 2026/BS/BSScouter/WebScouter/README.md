<!-- 🤖 AI 生成 -->
# BSCardScouter Web (PCサーバ認識 + スマホカメラ表示)

スマホの背面カメラ映像を WebSocket で PC サーバへリアルタイム送信し、PC サーバ側で OpenCV + RapidOCR（+ 任意のローカル VLM フォールバック）により最大 6 枚のバトルスピリッツカード No を識別・オーバーレイ表示する Web アプリです。

## 起動

```powershell
cd C:\Users\kyoya\projs\samples\2026\BS\BSScouter\WebScouter
.\.venv\Scripts\python.exe server.py --http-port 8095 --https-port 8443
```

- **PC ビューア**: `http://127.0.0.1:8095/` または `https://<PCのLAN IP>:8443/`
- **スマホカメラ送信 (LAN / Wi-Fi)**: PC ビューアの QR コード（`https://<PCのLAN IP>:8443/phone`）を読み取り、自己署名証明書の警告を許可して「カメラ送信開始」
- **スマホカメラ送信 (USB `adb reverse`)**:
  ```powershell
  adb reverse tcp:8095 tcp:8095
  # スマホブラウザで http://localhost:8095/phone を開く（証明書警告なし）
  ```
