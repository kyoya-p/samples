# 🤖 AI 作成 (Claude Fable 5.2): Local LLM (llama.cpp の llama-server + 視覚言語モデル) によるカード文字の読み取り
"""ローカルの視覚言語モデルにカード画像を渡し、カード名とカード番号を読ませる。

- llama-server を子プロセスとして 127.0.0.1 の空きポートで起動する (外部へは通信しない)
- 読み取り結果は OCR と同じ行の形式で返し、辞書照合 (textmatch) へ渡す
- 仕様を切り替えて不要になったら子プロセスを止め、メモリを解放する
"""
from __future__ import annotations

import base64
import glob
import json
import os
import re
import secrets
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

# 番号の具体例は書かない: 読めないときにモデルが例をそのまま答えてしまうため
PROMPT = (
    "トレーディングカード「バトルスピリッツ」のカード画像です。"
    "1 枚目はカード全体、2 枚目はカード右下の拡大です。"
    "カード名 (絵の下の帯に大きく書かれた日本語) と、カード番号 (右下の小さな英数字とハイフン) を"
    "画像に書かれているとおりに読み取ってください。読めない項目は空文字にします。"
    '次の形だけで答えてください: {"name":"カード名","number":"カード番号"}'
)
PROMPT_UNKNOWN_ORIENTATION = "画像は上下が逆の場合があります。3 枚目は反対側の端の拡大です。"

REPLY_SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "number": {"type": "string"}},
    "required": ["name", "number"],
}


def find_llama_server(explicit: str | None = None) -> Path | None:
    """llama-server の実行ファイルを探す (環境変数 → 設定 → mise の導入先 → PATH)。"""
    candidates: list[str] = []
    env = os.environ.get("BSCS_LLAMA_SERVER")
    if env:
        candidates.append(env)
    if explicit:
        candidates.append(explicit)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        found = glob.glob(os.path.join(local, "mise", "installs", "github-ggml-org-llama-cpp", "*", "llama-server.exe"))
        candidates.extend(sorted(found, reverse=True))
    which = shutil.which("llama-server")
    if which:
        candidates.append(which)
    for cand in candidates:
        path = Path(cand)
        if path.is_file():
            return path
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _kill_with_parent(proc: subprocess.Popen):
    """Windows: 親プロセスが異常終了しても子プロセスが残らないよう、ジョブへ入れる。戻り値はジョブのハンドル。"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class BasicLimit(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IoCounters(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount",
                                                        "OtherOperationCount", "ReadTransferCount",
                                                        "WriteTransferCount", "OtherTransferCount")]

        class ExtendedLimit(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BasicLimit), ("IoInfo", IoCounters),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            return None
        if not k32.AssignProcessToJobObject(job, int(proc._handle)):  # noqa: SLF001
            return None
        return job
    except Exception:  # noqa: BLE001 - 失敗しても stop() での終了は行う
        return None


def parse_reply(text: str) -> tuple[str, str]:
    """モデルの返答からカード名と番号を取り出す (JSON でない返答にも対応)。"""
    text = (text or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            doc = json.loads(m.group(0))
            if isinstance(doc, dict):
                return str(doc.get("name") or "").strip(), str(doc.get("number") or "").strip()
        except json.JSONDecodeError:
            pass
    name = re.search(r'"?name"?\s*[:：]\s*"?([^"\n,}]+)', text)
    number = re.search(r'"?number"?\s*[:：]\s*"?([^"\n,}]+)', text)
    return (name.group(1).strip() if name else ""), (number.group(1).strip() if number else "")


class LlmReader:
    """llama-server を管理し、カード画像からカード名・番号を読む。"""

    def __init__(self, server_exe: Path, model: Path, mmproj: Path, key: str = "", threads: int = 4, ctx: int = 4096,
                 card_size: tuple[int, int] = (336, 468), strip_scale: float = 1.5, strip_x0: float = 0.4,
                 image_max_tokens: int | None = None, max_tokens: int = 48, json_schema: bool = False,
                 request_timeout: float = 300.0, start_timeout: float = 240.0, log_path: Path | None = None):
        self.server_exe = Path(server_exe)
        self.model = Path(model)
        self.mmproj = Path(mmproj)
        self.key = key
        self.threads = threads
        self.ctx = ctx
        self.card_size = card_size
        self.strip_scale = strip_scale
        self.strip_x0 = strip_x0
        self.json_schema = json_schema
        self.image_max_tokens = image_max_tokens
        self.max_tokens = max_tokens
        self.request_timeout = request_timeout
        self.start_timeout = start_timeout
        self.log_path = log_path
        self.port = 0
        self.load_ms = 0.0
        self.last_usage: dict = {}
        self._proc: subprocess.Popen | None = None
        self._job = None
        self._log = None
        self._api_key = secrets.token_urlsafe(24)
        self._lock = threading.Lock()

    @classmethod
    def from_registry(cls, registry, models_dir: Path, threads: int = 4, log_path: Path | None = None,
                      key: str | None = None) -> "LlmReader":
        key = key or registry.llm_default or next(iter(registry.llm_models), None)
        if not key or key not in registry.llm_models:
            raise FileNotFoundError("Local LLM のモデル定義がありません (config/models.json の llmModels)")
        raw = registry.llm_models[key]
        models_dir = Path(models_dir)
        model, mmproj = models_dir / raw["model"], models_dir / raw["mmproj"]
        for path in (model, mmproj):
            if not path.exists():
                raise FileNotFoundError(f"Local LLM のモデルがありません: {path} (python tools/fetch_models.py --llm で取得)")
        exe = find_llama_server(raw.get("server"))
        if exe is None:
            raise FileNotFoundError("llama-server が見つかりません (llama.cpp を導入するか環境変数 BSCS_LLAMA_SERVER で指定)")
        size = raw.get("cardSize", [336, 468])
        return cls(exe, model, mmproj, key=key, threads=int(raw.get("threads", threads)), ctx=int(raw.get("ctx", 4096)),
                   card_size=(int(size[0]), int(size[1])), strip_scale=float(raw.get("stripScale", 1.5)),
                   strip_x0=float(raw.get("stripX0", 0.4)), image_max_tokens=raw.get("imageMaxTokens"),
                   max_tokens=int(raw.get("maxTokens", 48)), json_schema=bool(raw.get("jsonSchema", False)),
                   log_path=log_path)

    # ------------------------------------------------------------------ プロセス管理

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            t0 = time.perf_counter()
            self.port = _free_port()
            cmd = [str(self.server_exe), "-m", str(self.model), "--mmproj", str(self.mmproj),
                   "--host", "127.0.0.1", "--port", str(self.port), "-t", str(self.threads), "-c", str(self.ctx),
                   "-np", "1", "--no-webui", "--offline", "--api-key", self._api_key]
            if self.image_max_tokens:
                cmd += ["--image-max-tokens", str(int(self.image_max_tokens))]
            out = subprocess.DEVNULL
            if self.log_path is not None:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                self._log = open(self.log_path, "ab")  # noqa: SIM115 - プロセスの寿命と同じ
                out = self._log
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            self._proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                          creationflags=flags)
            self._job = _kill_with_parent(self._proc)
            deadline = time.time() + self.start_timeout
            while time.time() < deadline:
                if self._proc.poll() is not None:
                    code = self._proc.returncode
                    self._cleanup()
                    raise RuntimeError(f"llama-server が起動直後に終了しました (終了コード {code})")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as resp:
                        if resp.status == 200:
                            self.load_ms = (time.perf_counter() - t0) * 1000
                            return
                except (urllib.error.URLError, OSError):
                    pass
                time.sleep(0.5)
            self._terminate()
            raise RuntimeError(f"llama-server の起動が {self.start_timeout:.0f} 秒以内に完了しません")

    def _terminate(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        self._cleanup()

    def _cleanup(self) -> None:
        self._proc = None
        if self._job is not None:
            try:
                import ctypes

                ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(self._job))
            except Exception:  # noqa: BLE001
                pass
            self._job = None
        if self._log is not None:
            self._log.close()
            self._log = None

    def stop(self) -> None:
        with self._lock:
            self._terminate()

    def describe(self) -> dict:
        return {"key": self.key, "model": self.model.name, "mmproj": self.mmproj.name, "running": self.running,
                "pid": self.pid, "port": self.port if self.running else None, "loadMs": round(self.load_ms, 1),
                "threads": self.threads, "lastUsage": self.last_usage}

    # ------------------------------------------------------------------ 読み取り

    def _views(self, card_bgr: np.ndarray, upright: bool) -> list[np.ndarray]:
        """モデルへ渡す画像: カード全体 (縮小) と、番号がある右下の拡大。

        画像のトークン数が処理時間をほぼ決めるので、カード名が読める最小限の大きさにしている。
        """
        h, w = card_bgr.shape[:2]
        whole = cv2.resize(card_bgr, self.card_size, interpolation=cv2.INTER_AREA)
        views = [whole]
        strips = [card_bgr[int(h * 0.925):, int(w * self.strip_x0):]]
        if not upright:
            strips.append(cv2.rotate(card_bgr[: int(h * 0.075), : int(w * (1.0 - self.strip_x0))], cv2.ROTATE_180))
        for strip in strips:
            if self.strip_scale != 1.0:
                strip = cv2.resize(strip, None, fx=self.strip_scale, fy=self.strip_scale, interpolation=cv2.INTER_CUBIC)
            views.append(strip)
        return views

    def ask(self, images: list[np.ndarray], prompt: str, max_tokens: int | None = None,
            json_reply: bool | None = None) -> tuple[str, dict]:
        """画像と指示を送り、(返答の文字列, 使用量) を返す。"""
        if not self.running:
            raise RuntimeError("llama-server が動いていません")
        content: list[dict] = []
        for im in images:
            ok, buf = cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 92])
            if not ok:
                raise RuntimeError("画像を符号化できません")
            content.append({"type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")}})
        content.append({"type": "text", "text": prompt})
        body: dict = {"messages": [{"role": "user", "content": content}], "temperature": 0,
                      "max_tokens": max_tokens or self.max_tokens, "cache_prompt": False}
        if self.json_schema if json_reply is None else json_reply:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "card", "strict": True, "schema": REPLY_SCHEMA}}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                     data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json",
                                              "Authorization": f"Bearer {self._api_key}"})
        with self._lock_request():
            with urllib.request.urlopen(req, timeout=self.request_timeout) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
        text = doc["choices"][0]["message"].get("content") or ""
        usage = dict(doc.get("usage") or {})
        timings = doc.get("timings") or {}
        for src, dst in (("prompt_ms", "promptMs"), ("predicted_ms", "predictedMs")):
            if src in timings:
                usage[dst] = round(float(timings[src]), 1)
        self.last_usage = usage
        return text, usage

    def _lock_request(self):
        if not hasattr(self, "_req_lock"):
            self._req_lock = threading.Lock()
        return self._req_lock

    def read_card(self, card_bgr: np.ndarray, upright: bool = True) -> tuple[list[dict], float]:
        """カード画像 (正面化済み) を読み、OCR と同じ行の形式で返す。"""
        t0 = time.perf_counter()
        prompt = PROMPT if upright else PROMPT + PROMPT_UNKNOWN_ORIENTATION
        text, _usage = self.ask(self._views(card_bgr, upright), prompt)
        name, number = parse_reply(text)
        h = card_bgr.shape[0]
        lines: list[dict] = []
        if name:
            lines.append({"text": name, "score": 1.0, "h": 0, "y": round(h * 0.6), "role": "name"})
        if number:
            lines.append({"text": number, "score": 1.0, "h": 0, "y": h, "role": "number"})
        if not lines and text:
            lines.append({"text": text[:80], "score": 0.5, "h": 0, "y": 0, "role": "raw"})
        return lines, (time.perf_counter() - t0) * 1000
