# 🤖[AI 生成 (Claude)]
"""ローカル視覚 LLM (llama.cpp の llama-server) でカード番号を読む。

モデルは models/llm/<名前>/ に GGUF 本体と mmproj を 1 組置くと切り替え候補になる。
外部サービスは使わない。llama-server はループバックの空きポートで起動し、
認識サーバの終了と同時に止める。
"""

from __future__ import annotations

import atexit
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .cardno import parse
from .ocr_engine import Reading, strip_of
from .rectify import flip180

# 実在の番号を例示すると、その番号を答える誤りが起きるため書式だけを伝える
PROMPT = (
    "This image is the bottom part of a trading card. A small card number is printed there. "
    "Its format is: optional year code (two digits and R), a set code (BS or SD followed by two digits), "
    "a hyphen, then three digits (or letters followed by two digits). "
    "Copy the card number exactly as printed. Reply with the card number only. "
    "If you cannot read it, reply UNKNOWN."
)
_ROIS = ((0.86, 0.99, 0.42, 1.00), (0.82, 0.96, 0.42, 1.00))


def find_llama_server(configured: str | None = None) -> str | None:
    for cand in (configured, os.environ.get("BSSCOUTER_LLAMA_SERVER")):
        if cand and Path(cand).is_file():
            return str(cand)
    base = Path.home() / "AppData/Local/mise/installs/github-ggml-org-llama-cpp"
    if base.is_dir():
        hits = sorted(base.glob("*/llama-server.exe"))
        if hits:
            return str(hits[-1])
    return shutil.which("llama-server")


def list_models(root: Path) -> dict[str, tuple[Path, Path]]:
    found: dict[str, tuple[Path, Path]] = {}
    if not root.is_dir():
        return found
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        ggufs = sorted(folder.glob("*.gguf"))
        proj = [p for p in ggufs if p.name.lower().startswith("mmproj")]
        main = [p for p in ggufs if p not in proj]
        if proj and main:
            found[folder.name] = (main[0], proj[0])
    return found


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _kill_with_parent(proc: subprocess.Popen):
    """親が強制終了されても子が残らないよう、Windows のジョブに入れる。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER), ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Io(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in "abcdef"]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", Io), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k32.CreateJobObjectW(None, None)
    info = Extended()
    info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    k32.AssignProcessToJobObject(job, int(proc._handle))
    return job


class LlmEngine:
    name = "llm"

    def __init__(self, models_dir: Path, model: str | None = None, server_bin: str | None = None,
                 url: str | None = None, threads: int = 0, log_dir: Path | None = None) -> None:
        self.models_dir = Path(models_dir)
        self.url = url
        self.server_bin = find_llama_server(server_bin)
        self.threads = threads or max(1, (os.cpu_count() or 4) // 3)
        self.log_dir = Path(log_dir) if log_dir else None
        self.model = model
        self._proc: subprocess.Popen | None = None
        self._job = None
        self._base: str | None = url
        self._lock = threading.Lock()
        atexit.register(self.close)

    def models(self) -> list[str]:
        return list(list_models(self.models_dir))

    def available(self) -> bool:
        if self.url:
            return True
        names = self.models()
        return bool(self.server_bin and names and (self.model is None or self.model in names))

    def current_model(self) -> str | None:
        names = self.models()
        return self.model if self.model in names else (names[0] if names else None)

    def _start(self) -> str:
        if self.url:
            return self.url
        if self._proc and self._proc.poll() is None and self._base:
            return self._base
        name = self.current_model()
        if not (self.server_bin and name):
            raise RuntimeError("LLM モデルまたは llama-server がありません")
        main, proj = list_models(self.models_dir)[name]
        port = _free_port()
        log = subprocess.DEVNULL
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            log = open(self.log_dir / "llama-server.log", "ab")
        self._proc = subprocess.Popen(
            [self.server_bin, "-m", str(main), "--mmproj", str(proj), "--host", "127.0.0.1", "--port", str(port),
             "-c", "4096", "-t", str(self.threads), "--offline", "--jinja", "--reasoning", "off"],
            stdout=log, stderr=subprocess.STDOUT,
        )
        self._job = _kill_with_parent(self._proc)
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 180
        while time.time() < deadline:
            if self._proc.poll() is not None:
                raise RuntimeError(f"llama-server が終了しました (code {self._proc.returncode})")
            try:
                with urllib.request.urlopen(base + "/health", timeout=2) as r:
                    if r.status == 200:
                        self._base = base
                        return base
            except (urllib.error.URLError, OSError):
                time.sleep(0.5)
        self.close()
        raise RuntimeError("llama-server の起動が時間切れです")

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if not self.url:
            self._base = None

    def switch(self, model: str) -> None:
        if model not in self.models():
            raise ValueError(f"未知のモデル: {model}")
        with self._lock:
            if model != self.model:
                self.close()
                self.model = model

    def _ask(self, base: str, image: np.ndarray, timeout: float) -> str:
        ok, buf = cv2.imencode(".png", image)
        if not ok:
            raise RuntimeError("画像の符号化に失敗")
        body = {
            "messages": [{"role": "user", "content": [
                {"type": "image_url",
                 "image_url": {"url": "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()}},
                {"type": "text", "text": PROMPT},
            ]}],
            "temperature": 0,
            "max_tokens": 32,
        }
        req = urllib.request.Request(base + "/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
        return data["choices"][0]["message"]["content"].strip()

    def read(self, card: np.ndarray, max_ms: float = 30_000) -> Reading:
        t0 = time.perf_counter()
        texts: list[str] = []
        passes = 0
        with self._lock:
            base = self._start()
            for roi in _ROIS:
                for angle, face in ((0, card), (180, flip180(card))):
                    if passes and (time.perf_counter() - t0) * 1000 > max_ms:
                        break
                    text = self._ask(base, strip_of(face, roi, 896), timeout=120)
                    passes += 1
                    texts.append(text[:60])
                    found = parse(text)
                    if found:
                        # 小型モデルは読み違いが多いため、単独では OCR より低く扱う
                        conf = max(0.05, 0.45 - found.penalty())
                        return Reading(found.value, round(conf, 3), angle, 1,
                                       (time.perf_counter() - t0) * 1000, passes, texts)
        return Reading(None, 0.0, 0, 0, (time.perf_counter() - t0) * 1000, passes, texts)
