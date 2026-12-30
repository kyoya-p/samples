# 🤖[AI 生成 (Claude)]
"""計測・E2E 試験で使う共通処理: サーバの起動と停止、サンプルの読み込み。"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import cv2
import httpx

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = Path(os.environ.get("BSSCOUTER_SAMPLES", ROOT.parent / "Gemini_Herium" / "samples"))
WORK = ROOT / "_work"
HTTP_PORT, HTTPS_PORT = 8101, 8501
BASE = f"http://127.0.0.1:{HTTP_PORT}"

# 読み順の正解。拡大画像の目視で読んだ値で、人の確認が必要。
TRUTH = ["26RBS01-116", "BS72-063", "26RBS01-039", "BS72-CX03", "26RSD03-002", "BS72-084"]


@contextmanager
def server(name: str, *extra: str):
    """空のデータで認識サーバを起動し、抜ける時に必ず停止する。"""
    try:
        httpx.get(f"{BASE}/api/v1/health", timeout=1)
        raise SystemExit(f"ポート {HTTP_PORT} は使用中です。先に停止してください")
    except httpx.HTTPError:
        pass
    data = WORK / name
    shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True)
    log = open(data / "server.log", "wb")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "server"), "PYTHONUTF8": "1"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "bsscouter", "--host", "127.0.0.1", "--http-port", str(HTTP_PORT),
         "--https-port", str(HTTPS_PORT), "--data", str(data), "--certs", str(WORK / "certs"), *extra],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise SystemExit(f"サーバが起動できません: {data / 'server.log'}")
            try:
                httpx.get(f"{BASE}/api/v1/health", timeout=1).raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        yield data
    finally:
        # /T で llama-server などの子プロセスもまとめて止める
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            proc.terminate()
        proc.wait(30)
        log.close()


def jpeg(image, quality: int = 80) -> bytes:
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def still_bytes() -> bytes:
    return (SAMPLES / "sample_still.jpg").read_bytes()


def video_frames() -> tuple[list, float]:
    cap = cv2.VideoCapture(str(SAMPLES / "sample_video.mp4"))
    fps = cap.get(cv2.CAP_PROP_FPS)
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if not frames:
        raise SystemExit(f"サンプル動画がありません: {SAMPLES}")
    return frames, fps


def wait_readers(client: httpx.Client, camera: str, timeout: float = 600) -> float:
    """OCR / LLM の待ち行列が空になるまで待ち、秒数を返す。"""
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        if client.get(f"/api/v1/cameras/{camera}/state").json().get("reading", 0) == 0:
            break
        time.sleep(0.2)
    return time.perf_counter() - start


class CpuMeter:
    """計測中の PC 全体の CPU 使用率 (他プロセス込み)。"""

    def __init__(self) -> None:
        self.start = self._times()

    @staticmethod
    def _times():
        if sys.platform != "win32":
            return None
        values = [ctypes.c_ulonglong() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(v) for v in values])
        return [v.value for v in values]

    def percent(self) -> float | None:
        now = self._times()
        if not now or not self.start:
            return None
        idle, kernel, user = (b - a for a, b in zip(self.start, now))
        total = kernel + user
        return round(100 * (total - idle) / total, 1) if total else None
