# 🤖 AI生成 (Claude Opus 5.6): 起動口  python -m bscouter [--host 0.0.0.0] [--port 8102] [--tls-port 8502]
import argparse
import json
import signal
import sys
import threading
import time
from pathlib import Path

from .engine import Engine
from .httpd import App
from .security import lan_ips


def main():
    ap = argparse.ArgumentParser(prog="bscouter")
    ap.add_argument("--host", default="0.0.0.0", help="127.0.0.1 にすると PC 内のみ")
    ap.add_argument("--port", type=int, default=8102)
    ap.add_argument("--tls-port", type=int, default=8502)
    ap.add_argument("--profile", help="config/models.json の profiles[].id")
    ap.add_argument("--no-learn", action="store_true", help="学習した特徴をファイルへ保存しない")
    # 🤖 AI 追記 (2026-12-30): ローカル利用既定でトークン不要 (認証が必要な場合のみ --require-auth)
    ap.add_argument("--require-auth", action="store_true", help="役割別トークン認証を有効化する")
    a = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    # 🤖 AI 修正 (2026-12-31): 設定の書き間違いを、内部エラーの表示ではなく直す場所で示す
    try:
        ids = [p["id"] for p in json.loads((root / "config/models.json").read_text("utf-8"))["profiles"]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        sys.exit(f"config/models.json を読めない: {type(e).__name__}: {e}")
    if a.profile and a.profile not in ids:
        sys.exit(f"--profile {a.profile} は無い。使えるのは {' / '.join(ids)}")
    eng = Engine(root, persist=not a.no_learn)
    if a.profile:
        eng.set_profile(a.profile)
    if "ocr" in eng.profile["stages"]:
        threading.Thread(target=eng.ocr, daemon=True).start()
    try:
        app = App(root, eng, a.host, a.port, a.tls_port, no_auth=not a.require_auth)
    except OSError as e:
        eng.close()
        sys.exit(f"ポート {a.port}/{a.tls_port} を開けない: {e}")
    app.start()
    t = app.tokens.t
    if app.no_auth:
        print(f"利用者画面 : http://127.0.0.1:{a.port}/")
    else:
        print(f"利用者画面 : http://127.0.0.1:{a.port}/login#t={t['admin']}")
    if a.host in ("127.0.0.1", "localhost"):
        print("PC 内のみで待受 (スマホからは接続不可)")
    else:
        for ip in lan_ips():
            if app.no_auth:
                print(f"スマホ(Web): https://{ip}:{a.tls_port}/camera")
            else:
                print(f"スマホ(Web): https://{ip}:{a.tls_port}/camera#t={t['camera']}")
        print("Android App: 利用者画面の「カメラ接続」の QR を読む")
    print("終了: Ctrl+C", flush=True)
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", signal.SIGTERM)):
        signal.signal(s, lambda *_: stop.set())
    while not stop.is_set():
        time.sleep(0.3)
    app.stop()


if __name__ == "__main__":
    main()
