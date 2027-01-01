# 🤖 AI生成 (Claude Opus 5.6): Local LLM (llama.cpp の llama-server) による No 読み取り
"""モデルは必要になった時だけ起動し、使われない時・メモリ不足時は終了する。
通信は 127.0.0.1 のみ。設定の base_url を書けば、起動済みの OpenAI 互換サーバも使える。"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import weakref
from pathlib import Path

import cv2
import numpy as np
import psutil

from .ocr import number_strip, parse_numbers

GRAMMAR = r'''root ::= "NONE" | set "-" num
set ::= "26R" [BSCD] [SDB] d d | "BS" d d | "BSC" d d | "SD" d d | "CB" d d | "PB" d d | "PC" d d
num ::= d d d | [A-Z] d d | [A-Z] [A-Z] d d | "RV" d d d
d ::= [0-9]'''


class LlmUnavailable(RuntimeError):
    pass


def find_llama_server(hint: str | None) -> str | None:
    """設定 > 環境変数 > mise の実体 > PATH の順。mise の shim は版未設定だと起動しないため除く。"""
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "mise" / "installs" / "github-ggml-org-llama-cpp"
    which = shutil.which("llama-server")
    mise = sorted(base.glob("b*/llama-server.exe"), reverse=True) if base.exists() else []
    for c in (hint, os.environ.get("LLAMA_SERVER"), *mise, which if which and "shims" not in which else None):
        if c and Path(c).exists():
            return str(c)
    return None


# 🤖 AI 追記 (2026-12-31): 認識App が強制終了すると、llama-server だけが残ってメモリを使い続けた
def tie(proc: subprocess.Popen):
    """子プロセスを、このプロセスが終わる時に一緒に終わらせる (Windows のジョブ)。戻り値を閉じると、子プロセスも終わる。"""
    if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
        return None
    k = ctypes.WinDLL("kernel32", use_last_error=True); H = ctypes.c_void_p
    k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = H, [H, ctypes.c_wchar_p]
    k.SetInformationJobObject.argtypes, k.AssignProcessToJobObject.argtypes, k.CloseHandle.argtypes = [H, ctypes.c_int, H, ctypes.c_uint32], [H, H], [H]
    job = k.CreateJobObjectW(None, None)
    info = (ctypes.c_uint64 * 18)()                  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (144 バイト)
    info[2] = 0x2000                                 # LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = job and k.SetInformationJobObject(job, 9, info, ctypes.sizeof(info)) and k.AssignProcessToJobObject(job, int(proc._handle))
    return weakref.finalize(proc, k.CloseHandle, job) if ok else None


class LlmReader:
    def __init__(self, root: Path, cfg: dict, log):
        self.root, self.cfg, self.log = root, cfg, log
        self.lock = threading.Lock()              # 推論は1件ずつ (CPU とメモリの保護)
        self.proc: subprocess.Popen | None = None
        self.url = cfg.get("base_url")
        self.key = secrets.token_urlsafe(16)
        self.last_used = 0.0
        self.load_s = None

    # ---- 起動・終了 ----
    def _paths(self):
        return [self.root / self.cfg["model"], self.root / self.cfg["mmproj"]]

    def available(self) -> tuple[bool, str]:
        if self.cfg.get("base_url"):
            return True, "external"
        miss = [p.name for p in self._paths() if not p.exists()]
        if miss:
            return False, "モデル未取得: " + ", ".join(miss)
        if not find_llama_server(self.cfg.get("server_exe")):
            return False, "llama-server が見つからない"
        return True, "ok"

    def ensure(self):
        if self.cfg.get("base_url") or (self.proc and self.proc.poll() is None):
            return
        ok, why = self.available()
        if not ok:
            raise LlmUnavailable(why)
        need = sum(p.stat().st_size for p in self._paths()) * 1.15 + 500e6
        free = psutil.virtual_memory().available
        if free < need:
            raise LlmUnavailable(f"空きメモリ不足 (必要 {need/1e9:.1f}GB / 空き {free/1e9:.1f}GB)")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
        m, mm = self._paths()
        cmd = [find_llama_server(self.cfg.get("server_exe")), "-m", str(m), "--mmproj", str(mm), "--host", "127.0.0.1",
               "--port", str(port), "-c", str(self.cfg.get("ctx", 2048)), "-t", str(self.cfg.get("threads", 3)),
               "-np", "1", "-cram", "0", "--no-webui", *self.cfg.get("args", [])]
        t0 = time.time()
        logf = open(self.root / "data" / "llama-server.log", "ab")
        self.proc = subprocess.Popen(cmd, stdout=logf, stderr=logf, env={**os.environ, "LLAMA_API_KEY": self.key},
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                     | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))   # 映像処理を優先
        if not tie(self.proc):
            self.log("warn", "llm_not_tied")
        self.url = f"http://127.0.0.1:{port}"
        while time.time() - t0 < self.cfg.get("load_timeout_s", 120):
            if self.proc.poll() is not None:
                raise LlmUnavailable("llama-server が起動直後に終了 (data/llama-server.log 参照)")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                    if r.status == 200:
                        self.load_s = round(time.time() - t0, 1)
                        self.log("info", "llm_loaded", model=m.name, seconds=self.load_s)
                        return
            except (urllib.error.URLError, OSError):
                time.sleep(0.4)
        self.stop()
        raise LlmUnavailable("モデル読込が時間切れ")

    def stop(self, reason: str = ""):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
            self.log("info", "llm_unloaded", reason=reason)

    def idle_check(self, idle_s: float):
        if self.proc and self.last_used and time.time() - self.last_used > idle_s and self.lock.acquire(blocking=False):
            try:
                self.stop("idle")
            finally:
                self.lock.release()

    def rss_mb(self) -> int:
        try:
            return round(psutil.Process(self.proc.pid).memory_info().rss / 1e6) if self.proc else 0
        except psutil.Error:
            return 0

    # ---- 推論 ----
    def ask(self, strip: np.ndarray) -> tuple[str, dict]:
        ok, buf = cv2.imencode(".png", strip)
        body = {"temperature": 0, "max_tokens": self.cfg.get("max_tokens", 24), "cache_prompt": False,
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(buf).decode()}},
                    {"type": "text", "text": self.cfg["prompt"]}]}], **self.cfg.get("request", {})}
        if self.cfg.get("grammar", False):
            body["grammar"] = GRAMMAR
        req = urllib.request.Request(self.url.rstrip("/") + "/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
        with urllib.request.urlopen(req, timeout=self.cfg.get("timeout_s", 60)) as r:
            j = json.load(r)
        return j["choices"][0]["message"].get("content") or "", j.get("timings", {})

    def read_card(self, img: np.ndarray, quad: np.ndarray, precise: bool, set_codes) -> dict:
        """precise=True: quad はカードの正確な四隅。False: 外形のみ (上下2方向を試す)。"""
        out = {"no": None, "conf": 0.0, "texts": [], "ms": 0.0}
        with self.lock:
            try:
                self.ensure()
                t0 = time.perf_counter()
                st = number_strip(img, quad, precise)
                if not precise:                 # 上下が不明なので両方向の下端を縦に並べ、1回で読ませる
                    st = np.vstack([st, np.full((12, st.shape[1], 3), 255, np.uint8), number_strip(img, np.roll(quad, 2, 0), False)])
                txt, tm = self.ask(st)
                out["texts"].append([txt.strip()[:300], None])
                out["tokens"] = tm.get("prompt_n")
                r = parse_numbers(txt, set_codes)
                if r:
                    out.update(no=r[0][0], conf=round(0.75 * r[0][1], 3))
                out["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
            except (LlmUnavailable, urllib.error.URLError, OSError, KeyError, ValueError) as e:
                out["reason"] = f"{type(e).__name__}: {e}"
                self.log("warn", "llm_error", error=out["reason"])
            finally:
                self.last_used = time.time()
        return out
