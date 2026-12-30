# 🤖 AI 作成 (Claude Fable 5.2): 接続用 QR コード (SVG) の生成
"""スマホのブラウザ用カメラページと Android アプリの両方が読める接続 URL を QR にする。

URL の形: https://<PC の LAN アドレス>:<HTTPS ポート>/cam#token=<接続トークン>&fp=<証明書の公開鍵ピン>

- トークンと公開鍵ピンは # 以降 (フラグメント) に置く。フラグメントはサーバへ送られないので、
  アクセス記録やリファラーに残らない
- ブラウザはページの JavaScript がフラグメントからトークンを取り出す
- Android アプリは fp (公開鍵の SHA-256) と一致する証明書だけを信頼する
"""
from __future__ import annotations

import io
from urllib.parse import quote

import segno


def connect_url(address: str, https_port: int, token: str, spki_pin: str) -> str:
    host = f"[{address}]" if ":" in address else address
    return f"https://{host}:{https_port}/cam#token={quote(token, safe='')}&fp={quote(spki_pin, safe='')}"


def qr_svg(content: str, scale: int = 6, border: int = 3) -> str:
    """QR コードを SVG 文字列で返す (外部への通信なし)。"""
    qr = segno.make(content, error="m", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=scale, border=border, dark="#000", light="#fff", xmldecl=False, svgns=True,
            nl=False)
    return buf.getvalue().decode("utf-8")
