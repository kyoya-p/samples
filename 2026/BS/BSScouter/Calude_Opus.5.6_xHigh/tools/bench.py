# 🤖 AI生成 (Claude Opus 5.6): 実サーバを起動し、HTTP 経由でサンプルを流して実測する
"""python tools/bench.py --still a.jpg --video b.mp4 [--profiles hybrid,visual] [--out results/bench.json]
自分で起動したサーバは終了時に必ず止める。映像はカメラApp と同じ手順 (HTTPS・応答の interval_ms に追従) で送る。"""
import argparse
import http.client
import json
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")


class Client:
    def __init__(self, port, tls, token):
        self.port, self.tls, self.token = port, tls, token
        self.c = None

    def call(self, method, path, body=None, retried=False):
        if self.c is None:
            ctx = ssl.create_default_context(cafile=str(ROOT / "data/tls/server.crt")) if self.tls else None
            self.c = (http.client.HTTPSConnection("127.0.0.1", self.port, timeout=300, context=ctx) if self.tls
                      else http.client.HTTPConnection("127.0.0.1", self.port, timeout=300))
        try:
            self.c.request(method, path, body, {"Authorization": "Bearer " + self.token})
            r = self.c.getresponse(); d = r.read()
        except (ConnectionError, http.client.BadStatusLine):     # 無通信が続くとサーバが接続を閉じるため1回だけつなぎ直す
            self.c.close(); self.c = None
            if retried:
                raise
            return self.call(method, path, body, True)
        if r.status != 200:
            raise RuntimeError(f"{path}: {r.status} {d[:300].decode(errors='replace')}")
        return json.loads(d) if "json" in r.headers["Content-Type"] else d


# 🤖 AI 追記 (2026-12-31): 既定のポート (8102/8502) では、利用中のサーバがあると計測も試験もできなかった
def free_ports() -> list[int]:
    ss = [socket.socket() for _ in range(2)]
    for s in ss:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in ss]
    for s in ss:
        s.close()
    return ports


def start(http_port, tls_port, *opts):
    for port in (http_port, tls_port):               # 🤖 AI 追記 (2026-12-31): 利用中のサーバへつながって成功扱いになり、訂正や合否が本番に入るのを防ぐ
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                raise SystemExit(f"ポート {port} は使用中")
    p = subprocess.Popen([sys.executable, "-m", "bscouter", "--host", "127.0.0.1", "--port", str(http_port), "--tls-port", str(tls_port), "--no-learn", *opts],
                         cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    for _ in range(120):
        if p.poll() is not None:
            raise SystemExit("サーバ起動失敗:\n" + p.stdout.read().decode(errors="replace"))
        try:
            c = http.client.HTTPConnection("127.0.0.1", http_port, timeout=1); c.request("GET", "/api/health")
            if c.getresponse().status == 200:
                return p
        except OSError:
            time.sleep(0.25)
    p.kill(); raise SystemExit("サーバが応答しない")


def stop(p):
    import signal
    try:
        p.send_signal(getattr(signal, "CTRL_BREAK_EVENT", signal.SIGTERM)); p.wait(12)
    except Exception:  # noqa: BLE001
        for c in psutil.Process(p.pid).children(recursive=True):
            c.kill()
        p.kill()


def bench_still(cl, path, exp, profile, repeat, save=None):
    data = Path(path).read_bytes()
    runs = [cl.call("POST", f"/api/recognize?profile={profile}", data) for _ in range(repeat)]
    r = runs[-1]
    got = [c["no"] for c in r["cards"]]
    if save:
        save.write_bytes(cl.call("POST", f"/api/recognize/overlay?profile={profile}", data))
    med = lambda k: round(float(np.median([x["ms"][k] for x in runs])), 1)  # noqa: E731
    return {"profile": profile, "detected": r["count"], "expected": len(exp), "nos": got,
            "correct": sum(a == b for a, b in zip(got, exp)), "wrong": sum(bool(a) and a != b for a, b in zip(got, exp)),
            "status": [c["status"] for c in r["cards"]], "ms_detect": med("detect"), "ms_per_card": med("identify_per_card"),
            "ms_total": med("total"), "repeat": repeat, "texts": [[s.get("texts") for s in c["stages"] if s.get("texts")] for c in r["cards"]]}


def bench_video(cam, adm, path, exp, seconds, save=None):
    cap = cv2.VideoCapture(str(path)); src_fps = cap.get(cv2.CAP_PROP_FPS); frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
    adm.call("POST", "/api/diag/reset", b"{}")
    t0 = time.perf_counter(); nxt = t0; n = 0; rtt = []; counts = {}; ok = wrong = blank = 0; first = None; drops = 0
    while (now := time.perf_counter()) - t0 < seconds:
        if now < nxt:
            time.sleep(nxt - now)
        t = time.perf_counter()
        k = int((t - t0) * src_fps)                      # 実時間で再生中の映像から、その瞬間のフレームを送る
        k = k % (2 * len(frames)); k = k if k < len(frames) else 2 * len(frames) - 1 - k      # 往復再生 (場面の飛びを作らない)
        r = cam.call("POST", "/api/frame?cam=bench", frames[k])
        rtt.append((time.perf_counter() - t) * 1e3); n += 1; drops += bool(r.get("dropped"))
        c = r["cards"]; counts[len(c)] = counts.get(len(c), 0) + 1
        nos = [x["no"] for x in c]
        if len(c) == len(exp):
            ok += sum(a == b for a, b in zip(nos, exp)); wrong += sum(bool(a) and a != b for a, b in zip(nos, exp)); blank += sum(a is None for a in nos)
        if first is None and nos == exp:
            first = round(time.perf_counter() - t0, 2)
        nxt = max(nxt + r["interval_ms"] / 1000, time.perf_counter())
    el = time.perf_counter() - t0
    st = adm.call("GET", "/api/state")
    if save:
        save.write_bytes(adm.call("GET", "/api/overlay.jpg?cam=bench"))
    s = st["metrics"]["stages_ms"]
    return {"seconds": round(el, 1), "frames": n, "dropped": drops, "fps": round(n / el, 2), "rtt_ms_p50": round(float(np.percentile(rtt, 50)), 1),
            "rtt_ms_p95": round(float(np.percentile(rtt, 95)), 1), "count_histogram": counts, "labels_correct": ok, "labels_wrong": wrong,
            "labels_blank": blank, "first_all_identified_s": first, "final_nos": nos, "server_ms": {k: s[k] for k in ("decode", "detect", "track", "frame_total", "visual", "ocr", "identify") if k in s},
            "rss_mb": st["resources"]["rss_mb"]}


def main():
    a = argparse.ArgumentParser(); a.add_argument("--still"); a.add_argument("--video"); a.add_argument("--profiles", default="hybrid")
    a.add_argument("--seconds", type=float, default=25); a.add_argument("--repeat", type=int, default=5)
    a.add_argument("--port", type=int); a.add_argument("--tls-port", type=int); a.add_argument("--out")
    a = a.parse_args()
    hp, tp = free_ports(); a.port, a.tls_port = a.port or hp, a.tls_port or tp      # 🤖 AI 修正 (2026-12-31): 指定が無ければ空きポート
    exp = [c[0] for c in json.loads((ROOT / "tests/expected.json").read_text("utf-8"))["cards"]]
    psutil.cpu_percent(None); time.sleep(1.0)
    res = {"_comment": "tools/bench.py の出力 (実測値)", "at": time.strftime("%Y-%m-%d %H:%M"), "host_cpu_pct_before": psutil.cpu_percent(None),
           "cores": psutil.cpu_count(False), "still": [], "video": None}
    p = start(a.port, a.tls_port)
    try:
        tok = json.loads((ROOT / "data/secrets.json").read_text())
        adm, cam = Client(a.port, False, tok["admin"]), Client(a.tls_port, True, tok["camera"])
        for pr in a.profiles.split(",") if a.still else []:
            res["still"].append(bench_still(adm, a.still, exp, pr, 1 if pr.startswith("llm") else a.repeat, ROOT / "results" / f"still_{pr}.jpg" if a.out and not pr.startswith("llm") else None))
            print(json.dumps(res["still"][-1], ensure_ascii=False), flush=True)
        if a.video:
            res["video"] = bench_video(cam, adm, a.video, exp, a.seconds, ROOT / "results" / "video_hybrid.jpg" if a.out else None)
            print(json.dumps(res["video"], ensure_ascii=False), flush=True)
    finally:
        stop(p)
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
