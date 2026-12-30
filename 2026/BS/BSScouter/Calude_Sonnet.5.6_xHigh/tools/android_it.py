# 🤖[AI 生成 (Claude)] Android の通信部と画面を実サーバと結合して試験する (端末・エミュレータ不要)
#     .venv/Scripts/python.exe tools/android_it.py  (mise と Android SDK が必要)
import json, os, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import httpx
from common import BASE, ROOT, WORK, SAMPLES, HTTPS_PORT, server
from bsscouter.certs import fingerprint

GRADLE = "mise x java@temurin-21.0.13.1+2.0.LTS gradle@9.6.1 -- gradle --no-daemon"
failed = 0
for task in (":client-core:test", ":app:testDebugUnitTest"):
    with server("android_it", "--no-llm-fallback", "--require-token") as data:
        token = json.loads((data / "tokens.json").read_text())["admin"]
        env = {**os.environ, "BSSCOUTER_TEST_URL": f"https://127.0.0.1:{HTTPS_PORT}", "BSSCOUTER_TEST_TOKEN": token,
               "BSSCOUTER_TEST_CERT_SHA256": fingerprint(WORK / "certs" / "server.crt"),
               "BSSCOUTER_TEST_STILL": str(SAMPLES / "sample_still.jpg"), "BSSCOUTER_TEST_OUT": str(ROOT / "docs")}
        r = subprocess.run(f"{GRADLE} {task} --rerun-tasks", cwd=ROOT / "android", env=env, shell=True,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        keys = ("Test >", "PASS", "FAIL", "SKIP", "overlay:", "status:", "BUILD", "Exception", "Error", "error:", "e: ", "wrong")
        print("\n".join(l for l in (r.stdout + r.stderr).splitlines() if any(k in l for k in keys)))
        print(task, "exit", r.returncode)
        failed |= r.returncode
        if task.startswith(":app"):  # 画面テストが通知した端末状態がサーバに届いたか
            summary = httpx.get(f"{BASE}/api/v1/diag/summary", headers={"Authorization": f"Bearer {token}"}).json()
            print("diag client:", summary["cameras"].get("android-screen", {}).get("client"))
sys.exit(1 if failed else 0)
