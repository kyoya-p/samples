"""End-to-end live HTTP (8104) + HTTPS (8504) benchmark & verification runner for BSCardScouter."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import httpx
import websockets.sync.client as ws_sync

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_STILL = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_still.jpg")
SAMPLE_VIDEO = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_video.mp4")
OUT_DIR = ROOT / "data" / "bench_outputs"

HTTP_PORT = int(os.environ.get("BS_HTTP_PORT", "8104"))
HTTPS_PORT = int(os.environ.get("BS_HTTPS_PORT", "8504"))
BASE_HTTP = f"http://127.0.0.1:{HTTP_PORT}"
BASE_HTTPS = f"https://127.0.0.1:{HTTPS_PORT}"


def wait_for_server(url: str, timeout_sec: float = 20.0) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            r = httpx.get(f"{url}/health", timeout=1.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Server at {url} did not become healthy within {timeout_sec}s")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["BS_HTTP_PORT"] = str(HTTP_PORT)
    env["BS_HTTPS_PORT"] = str(HTTPS_PORT)
    env["BS_AUTH_MODE"] = "token"

    proc = subprocess.Popen(
        [sys.executable, "-m", "server.main"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    report: dict = {"http_port": HTTP_PORT, "https_port": HTTPS_PORT}
    try:
        wait_for_server(BASE_HTTP, timeout_sec=25.0)
        boot = httpx.get(f"{BASE_HTTP}/api/v1/auth/local-bootstrap", timeout=5.0).json()
        admin_tok = boot["tokens"]["admin"]
        cam_tok = boot["tokens"]["camera"]
        h_admin = {"Authorization": f"Bearer {admin_tok}"}

        # Check HTTPS 8504 if certs exist
        https_ok = False
        if boot.get("https_enabled"):
            r_tls = httpx.get(f"{BASE_HTTPS}/health", verify=False, timeout=5.0)
            https_ok = (r_tls.status_code == 200)
        report["https_8504_verified"] = https_ok

        # 1. Benchmark sample_still.jpg across models (cold, cleared index before each)
        still_bytes = SAMPLE_STILL.read_bytes()
        still_results = {}
        for mid in ("ocr_fast", "hybrid_v2", "ocr_dbnet"):
            httpx.delete(f"{BASE_HTTP}/api/v1/index", headers=h_admin, timeout=10.0)
            httpx.post(f"{BASE_HTTP}/api/v1/models/select", json={"model_id": mid}, headers=h_admin, timeout=10.0)
            # Warmup run for ONNX session load, then measured run
            if mid in ("ocr_fast", "hybrid_v2"):
                _ = httpx.post(
                    f"{BASE_HTTP}/api/v1/recognize?include_overlay_base64=false",
                    files={"file": ("still.jpg", still_bytes, "image/jpeg")},
                    headers=h_admin,
                    timeout=60.0,
                )
                httpx.delete(f"{BASE_HTTP}/api/v1/index", headers=h_admin, timeout=10.0)

            r = httpx.post(
                f"{BASE_HTTP}/api/v1/recognize?include_overlay_base64=false",
                files={"file": ("still.jpg", still_bytes, "image/jpeg")},
                headers=h_admin,
                timeout=60.0,
            )
            r.raise_for_status()
            d = r.json()
            still_results[mid] = {
                "detected_count": d["detected_count"],
                "recognized_count": d["recognized_count"],
                "cards": [
                    {
                        "index": c["index"],
                        "card_no": c["card_no"],
                        "card_name": c["card_name"],
                        "confidence": c["confidence"],
                        "engine": c["engine_short"],
                        "infer_ms": c["infer_ms"],
                        "raw_text": c["raw_text"],
                    }
                    for c in d["cards"]
                ],
                "timings_ms": d["timings_ms"],
                "rss_mb": d["memory"]["rss_mb"],
            }
            if mid == "hybrid_v2":
                ov = httpx.get(f"{BASE_HTTP}/api/v1/latest/overlay.jpg", headers=h_admin, timeout=10.0)
                (OUT_DIR / "still_overlay.jpg").write_bytes(ov.content)
        report["sample_still"] = still_results

        # 2. Switch back to hybrid_v2 -> benchmark sample_video.mp4 COLD (empty visual index)
        httpx.post(f"{BASE_HTTP}/api/v1/models/select", json={"model_id": "hybrid_v2"}, headers=h_admin, timeout=10.0)
        httpx.delete(f"{BASE_HTTP}/api/v1/index", headers=h_admin, timeout=10.0)
        vid_bytes = SAMPLE_VIDEO.read_bytes()
        r_vcold = httpx.post(
            f"{BASE_HTTP}/api/v1/video/analyze?max_frames=171",
            files={"file": ("sample_video.mp4", vid_bytes, "video/mp4")},
            headers=h_admin,
            timeout=120.0,
        )
        r_vcold.raise_for_status()
        vc = r_vcold.json()
        report["sample_video_cold"] = {
            "frames_processed": vc["frames_processed"],
            "achieved_fps": vc["achieved_fps"],
            "avg_detected_cards": vc["avg_detected_cards"],
            "avg_recognized_cards": vc["avg_recognized_cards"],
            "detect_ms_avg": vc["detect_ms_avg"],
            "infer_ms_per_card_avg": vc["infer_ms_per_card_avg"],
            "total_ms_avg": vc["total_ms_avg"],
            "needs_keyframe": vc["last_frame"]["needs_keyframe"] if vc.get("last_frame") else False,
        }

        # 3. Populate VisualMemory via 1 high-res keyframe (simulating camera keyframe response), then run FULL sample_video.mp4 WARM
        r_kf = httpx.post(
            f"{BASE_HTTP}/api/v1/recognize?include_overlay_base64=false",
            files={"file": ("still.jpg", still_bytes, "image/jpeg")},
            headers=h_admin,
            timeout=60.0,
        )
        r_kf.raise_for_status()
        r_vwarm = httpx.post(
            f"{BASE_HTTP}/api/v1/video/analyze?max_frames=171",
            files={"file": ("sample_video.mp4", vid_bytes, "video/mp4")},
            headers=h_admin,
            timeout=120.0,
        )
        r_vwarm.raise_for_status()
        vw = r_vwarm.json()
        ov_v = httpx.get(f"{BASE_HTTP}/api/v1/latest/overlay.jpg", headers=h_admin, timeout=10.0)
        (OUT_DIR / "video_overlay.jpg").write_bytes(ov_v.content)
        report["sample_video_warm"] = {
            "frames_processed": vw["frames_processed"],
            "achieved_fps": vw["achieved_fps"],
            "avg_detected_cards": vw["avg_detected_cards"],
            "avg_recognized_cards": vw["avg_recognized_cards"],
            "detect_ms_avg": vw["detect_ms_avg"],
            "infer_ms_per_card_avg": vw["infer_ms_per_card_avg"],
            "total_ms_avg": vw["total_ms_avg"],
            "recognized_card_frequencies": vw["recognized_card_frequencies"],
        }

        # 4. Live WebSocket /ws/camera stream benchmark (30 real frames from sample_video.mp4 over network)
        cap = cv2.VideoCapture(str(SAMPLE_VIDEO))
        jpegs = []
        for _ in range(30):
            ok, fr = cap.read()
            if not ok:
                break
            _, jb = cv2.imencode(".jpg", fr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
            jpegs.append(jb.tobytes())
        cap.release()

        ws_url = f"ws://127.0.0.1:{HTTP_PORT}/ws/camera?token={cam_tok}"
        t_ws0 = time.perf_counter()
        acks = []
        with ws_sync.connect(ws_url) as ws:
            for jb in jpegs:
                ws.send(jb)
                ack = json.loads(ws.recv(timeout=5.0))
                acks.append(ack)
        ws_sec = max(1e-6, time.perf_counter() - t_ws0)
        report["ws_camera_live_30f"] = {
            "frames": len(acks),
            "e2e_ws_fps": round(len(acks) / ws_sec, 2),
            "avg_detected": round(sum(a["detected_count"] for a in acks) / max(1, len(acks)), 2),
            "avg_recognized": round(sum(a["recognized_count"] for a in acks) / max(1, len(acks)), 2),
            "last_cards": acks[-1]["cards"] if acks else [],
        }

        # 5. Fetch LLM Diagnostic Summary & Markdown Report
        diag_sum = httpx.get(f"{BASE_HTTP}/api/v1/diag/summary", headers=h_admin, timeout=10.0).json()
        diag_md = httpx.get(f"{BASE_HTTP}/api/v1/diag/report.md", headers=h_admin, timeout=10.0).text
        report["diag_summary_snapshot"] = {
            "performance": diag_sum["performance"],
            "server_health": diag_sum["server_health"],
            "llm_diagnostic_hints": diag_sum["llm_diagnostic_hints"],
        }
        (OUT_DIR / "benchmark_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        (OUT_DIR / "diag_report.md").write_text(diag_md, encoding="utf-8")
        print(json.dumps(report, indent=2, ensure_ascii=False))
    finally:
        # ALWAYS stop our test server cleanly!
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)


if __name__ == "__main__":
    main()
