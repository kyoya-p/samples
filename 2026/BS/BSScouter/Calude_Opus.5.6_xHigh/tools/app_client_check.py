# 🤖 AI生成 (Claude Opus 5.6): Android App の通信コードを JVM 上で動かし、実サーバへ接続する結合試験 (エミュレータ不要)
"""python tools/app_client_check.py <映像.mp4> <静止画.jpg>"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import bench  # noqa: E402

(ROOT / "data").mkdir(exist_ok=True)
d = Path(tempfile.mkdtemp(prefix="frames-", dir=ROOT / "data"))
srv = None
try:
    cap = cv2.VideoCapture(sys.argv[1]); i = 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        cv2.imwrite(str(d / f"f{i:04d}.jpg"), f, [cv2.IMWRITE_JPEG_QUALITY, 80]); i += 1
    shutil.copy(sys.argv[2], d / "still.jpg")
    hp, tp = bench.free_ports(); srv = bench.start(hp, tp, "--require-auth")      # 🤖 AI 修正 (2026-12-31): トークンの拒否も試すため認証あり、ポートは空いている物
    adm = bench.Client(hp, False, json.loads((ROOT / "data/secrets.json").read_text())["admin"])
    env = {**os.environ, "BSS_PAIR": adm.call("GET", "/api/pairing?ip=127.0.0.1")["app"], "BSS_FRAMES": str(d)}
    r = subprocess.run(["pwsh", "-NoProfile", "-File", str(ROOT / "android/build.ps1"), "testDebugUnitTest", "--rerun"], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("\n".join(x.strip() for x in r.stdout.splitlines() if any(k in x for k in ("LIVE", "STILL", "FAILED", "PASSED", "BUILD", "e: ", "Error"))))
    code = r.returncode or not all(k in r.stdout for k in ("LIVE frames=", "STILL "))      # 実行されずに成功扱いになるのを防ぐ
    if code:
        print(r.stdout[-3000:], r.stderr[-2000:])
finally:
    if srv:
        bench.stop(srv)
    shutil.rmtree(d, ignore_errors=True)
sys.exit(code)
