# 🤖 AI 生成
"""アプリの認識結果を受信して表示するテスト Web サーバ (PC のループバックのみ)。

usage: python test_server.py [--port 8766] [--save report.html]
"""
import argparse
import html
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 5 * 1024 * 1024
latest = None
count = 0


def page(refresh):
    meta = '<meta http-equiv="refresh" content="2">' if refresh else ""
    head = f'<!doctype html><meta charset="utf-8">{meta}<title>BSCardScouter test</title>'
    if latest is None:
        return head + "<p>受信待ち</p>"
    w, h = int(latest["width"]), int(latest["height"])
    shapes, rows = [], []
    for card in latest["cards"]:
        points = [(float(x) * w, float(y) * h) for x, y in card["points"]]
        label = html.escape(str(card["cardNo"]))
        left, top = min(p[0] for p in points), min(p[1] for p in points)
        shapes.append(
            f'<polygon points="{" ".join(f"{x:.0f},{y:.0f}" for x, y in points)}" fill="none" stroke="yellow" stroke-width="3"/>'
            f'<text x="{left:.0f}" y="{top + 20:.0f}" fill="white" stroke="black" stroke-width="4" paint-order="stroke" font-size="22">{label}</text>'
        )
        rows.append(f"<tr><td>{int(card['id'])}</td><td>{label}</td></tr>")
    image = html.escape(latest["image"])
    return (
        head + f"<p>受信 {count} 回 / 最終 {latest['time']} / 検出 {len(rows)} 枚</p>"
        f'<table border="1"><tr><th>ID</th><th>カード番号</th></tr>{"".join(rows)}</table>'
        f'<svg width="{w}" height="{h}"><image href="data:image/jpeg;base64,{image}" width="{w}" height="{h}"/>{"".join(shapes)}</svg>'
    )


class Handler(BaseHTTPRequestHandler):
    save = None

    def do_GET(self):
        body = page(refresh=True).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global latest, count
        length = int(self.headers.get("Content-Length", 0))
        if self.path != "/report" or not 0 < length <= MAX_BODY:
            return self.send_error(400)
        data = json.loads(self.rfile.read(length))
        data["time"] = time.strftime("%H:%M:%S")
        latest, count = data, count + 1
        print(data["time"], [c["cardNo"] for c in data["cards"]], flush=True)
        if self.save:
            with open(self.save, "w", encoding="utf-8") as f:
                f.write(page(refresh=False))
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--save")
    args = parser.parse_args()
    Handler.save = args.save
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
