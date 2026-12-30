# 🤖 AI 作成 (Claude Fable 5.2): 認識サーバ (カメラ App からの動画受信・認識・確認 UI への中継・診断 API)
"""HTTP/HTTPS + WebSocket サーバ。

    カメラ App ──(WebSocket: JPEG フレーム)──▶ サーバ ──(認識結果 + 画像)──▶ 確認 UI (PC のブラウザ)
        ◀──(認識結果: 重ね描き用)──────────────┘

- フレームは「最新の 1 枚だけ」を処理する (処理が追いつかないときは古いものを捨て、遅れを溜めない)
- 認識は専用スレッド 1 本で行い、asyncio のループを止めない
- スチル: カメラ / PC のどちらのボタンでも静止画に切り替わり、両方の画面に結果を重ねる。ライブへ戻れる
- /api/diag/*: 開発補助の診断 API (集計・スナップショット・報告書)
"""
from __future__ import annotations

import asyncio
import collections
import concurrent.futures
import json
import os
import socket
import ssl
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from aiohttp import WSMsgType, web

from . import __version__, qr, security
from .catalog import Catalog
from .config import AppConfig
from .diag import Counters, EventLog, SnapshotStore, VerdictLog, build_report, now_iso
from .pipeline import Engine, EngineConfig, ModelRegistry, SpecError
from .sysload import LoadMeter

FRAME_LIVE = 0x46   # 'F'
FRAME_STILL = 0x53  # 'S'
HEADER = struct.Struct(">BIQ")   # 種別 1 バイト, 連番 uint32, 撮影時刻 (ms) uint64
MAX_CLIENTS = 8
TEXT_SPEC_LONG_SIDE = 1920       # 文字を読む仕様 (OCR / LLM) でライブに使う長辺
STATIC_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
                ".ico": "image/x-icon", ".webmanifest": "application/manifest+json"}


def process_rss_mb() -> float | None:
    """このプロセスの使用メモリ (MB)。取得できなければ None。"""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters_(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

            k32 = ctypes.WinDLL("kernel32")
            psapi = ctypes.WinDLL("psapi")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            info = Counters_()
            info.cb = ctypes.sizeof(info)
            if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(info), info.cb):
                return round(info.WorkingSetSize / 1e6, 1)
            return None
        import resource

        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:  # noqa: BLE001
        return None


def decode_image(data: bytes, max_long: int) -> np.ndarray | None:
    """JPEG などを BGR に展開する。max_long より大きいときは展開時に縮小する (速度とメモリの節約)。"""
    info = security.sniff_image_size(data)
    if info is None:
        return None
    kind, w, h = info
    flag = cv2.IMREAD_COLOR
    long_side = max(w, h)
    if kind == "jpeg" and max_long > 0:
        if long_side >= max_long * 4:
            flag = cv2.IMREAD_REDUCED_COLOR_4
        elif long_side >= max_long * 2:
            flag = cv2.IMREAD_REDUCED_COLOR_2
    bgr = cv2.imdecode(np.frombuffer(data, np.uint8), flag)
    if bgr is None:
        return None
    hh, ww = bgr.shape[:2]
    if max_long > 0 and max(hh, ww) > max_long * 1.05:
        s = max_long / float(max(hh, ww))
        bgr = cv2.resize(bgr, (max(1, round(ww * s)), max(1, round(hh * s))), interpolation=cv2.INTER_AREA)
    return bgr


def slim_card(card: dict) -> dict:
    """カメラ側の重ね描きに必要な項目だけにする (通信量を抑える)。"""
    out = {k: card.get(k) for k in ("id", "quad", "cardNo", "name", "state", "score", "pending")}
    if card.get("state") != "confirmed" and card.get("candidates"):
        out["guess"] = card["candidates"][0].get("cardNo")
    return out


@dataclass
class Client:
    id: int
    role: str
    ws: web.WebSocketResponse
    remote: str
    app: str = ""
    device: str = ""
    status: dict = field(default_factory=dict)
    connected_at: float = field(default_factory=time.time)
    ctrl: collections.deque = field(default_factory=lambda: collections.deque(maxlen=256))
    latest: object = None                 # 最新のフレーム系メッセージ (古いものは上書き = 間引き)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    frames_in: int = 0
    frames_out: int = 0
    skipped_out: int = 0
    task: asyncio.Task | None = None
    bucket: security.RateLimiter | None = None

    def push(self, message, replaceable: bool = False) -> None:
        if replaceable:
            if self.latest is not None:
                self.skipped_out += 1
            self.latest = message
        else:
            self.ctrl.append(message)
        self.wake.set()

    def describe(self) -> dict:
        return {"id": self.id, "role": self.role, "remote": self.remote, "app": self.app, "device": self.device,
                "connectedS": round(time.time() - self.connected_at, 1), "framesIn": self.frames_in,
                "framesOut": self.frames_out, "skippedOut": self.skipped_out, "status": self.status}


class FrameWorker(threading.Thread):
    """認識を行うスレッド。ライブは最新の 1 枚だけ保持し、スチルと任意の仕事を優先する。"""

    def __init__(self, hub: "Hub"):
        super().__init__(name="bscs-worker", daemon=True)
        self.hub = hub
        self._cond = threading.Condition()
        self._live: tuple | None = None
        self._jobs: collections.deque = collections.deque()
        self._stop = False

    def submit_live(self, item: tuple) -> bool:
        """ライブのフレームを渡す。処理待ちの古いフレームを置き換えたら False (= 1 枚間引いた)。"""
        with self._cond:
            fresh = self._live is None
            self._live = item
            self._cond.notify()
            return fresh

    def submit_job(self, fn) -> concurrent.futures.Future:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        with self._cond:
            self._jobs.append((fn, fut))
            self._cond.notify()
        return fut

    def stop(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify()

    def run(self) -> None:
        while True:
            with self._cond:
                while not self._stop and self._live is None and not self._jobs:
                    self._cond.wait(timeout=1.0)
                if self._stop:
                    for _fn, fut in self._jobs:
                        fut.cancel()
                    return
                job = self._jobs.popleft() if self._jobs else None
                live = None
                if job is None:
                    live, self._live = self._live, None
            if job is not None:
                fn, fut = job
                if fut.set_running_or_notify_cancel():
                    try:
                        fut.set_result(fn())
                    except BaseException as exc:  # noqa: BLE001
                        fut.set_exception(exc)
            elif live is not None:
                try:
                    self.hub.process_live_frame(*live)
                except Exception as exc:  # noqa: BLE001 - 1 枚の失敗でスレッドを止めない
                    self.hub.report_error("live", exc)


class Hub:
    """サーバの状態と処理の中心。"""

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        self.events = EventLog(cfg.data_dir / "events.jsonl")
        self.snapshots = SnapshotStore(cfg.data_dir / "snapshots", cfg.snapshot_max, cfg.snapshot_max_mb, cfg.save_images)
        self.verdicts = VerdictLog(cfg.data_dir / "verdicts.jsonl")
        self.counters = Counters()
        self.load = LoadMeter()                 # PC の混み具合 (遅いときの原因の切り分け用)
        self.token = security.load_or_create_token(cfg.data_dir)
        self.tls = security.ensure_certificate(cfg.data_dir / "certs")
        self.allowed_hosts = security.allowed_hosts()
        self.limiter = security.RateLimiter(cfg.rate_limit_per_s)
        self.guard = security.AuthGuard(max_failures=cfg.auth_max_failures, lock_s=cfg.auth_lock_s)
        self.registry = ModelRegistry(cfg.config_dir / "models.json")
        self.catalog = Catalog(cfg.catalog_path).load()
        engine_cfg = EngineConfig(threads=cfg.threads)
        for key, value in (cfg.engine or {}).items():
            if hasattr(engine_cfg, key):
                setattr(engine_cfg, key, value)
        self.engine = Engine(self.catalog, self.registry, cfg.models_dir, engine_cfg, on_event=self._engine_event,
                             log_dir=cfg.data_dir / "logs")
        self.mode = "live"
        self.clients: dict[int, Client] = {}
        self.active_camera: int | None = None
        self._next_client = 1
        self.loop: asyncio.AbstractEventLoop | None = None
        self.worker = FrameWorker(self)
        self.io = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="bscs-io")
        self._io_pending = 0
        self.last_live: tuple[bytes, dict] | None = None
        self.still: dict | None = None
        self._still_seq = 0
        self._still_wait: asyncio.TimerHandle | None = None
        self._unk_runs: dict[int, int] = {}
        self._unk_captured: set[int] = set()
        self._last_auto = {"unk-live": 0.0, "no-cards": 0.0, "error": 0.0}
        self._empty_run = 0
        self.spec_note = ""
        self.shutdown_event: asyncio.Event | None = None
        self.started_at = time.time()

    # ------------------------------------------------------------------ 起動と終了

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.shutdown_event = asyncio.Event()
        wanted = self.cfg.spec or self.registry.default
        order = [wanted] + [k for k in ("hybrid", "classic") if k != wanted]
        for key in order:
            try:
                info = self.engine.set_spec(key)
                if key != wanted:
                    self.spec_note = f"仕様 {wanted} を読み込めないため {key} で起動"
                self.events.log("start", version=__version__, spec=key, loadMs=info["loadMs"], note=self.spec_note,
                                pid=os.getpid())
                break
            except SpecError as exc:
                self.events.log("error", where="spec", spec=key, error=str(exc))
        else:
            raise SpecError("使えるモデル仕様がありません (python -m bscs index で索引を作成してください)")
        self.worker.start()
        self.load.start()

    def close(self) -> None:
        self.load.stop()
        self.worker.stop()
        self.io.shutdown(wait=True, cancel_futures=False)
        self.engine.close()
        self.events.log("stop")

    # ------------------------------------------------------------------ 出来事

    def _engine_event(self, kind: str, data: dict) -> None:
        self.events.log(kind, **data)
        if kind == "slowError":
            self.counters.errors += 1

    def report_error(self, where: str, exc: BaseException) -> None:
        self.counters.errors += 1
        self.events.log("error", where=where, error=f"{type(exc).__name__}: {exc}")

    # ------------------------------------------------------------------ 設定と状態

    def camera_config(self) -> dict:
        """カメラ App へ伝える送信条件。文字を読む仕様では解像度を上げ、フレームレートを下げる。"""
        spec = self.engine.spec
        text_live = spec.ocr == "always" or spec.llm == "always"
        return {
            "longSide": TEXT_SPEC_LONG_SIDE if text_live else self.cfg.live_long_side,
            "fps": min(self.cfg.target_fps, 5.0) if text_live else self.cfg.target_fps,
            "idleFps": self.cfg.idle_fps,
            "jpegQuality": 0.8 if text_live else 0.72,
            "stillLongSide": self.engine.cfg.max_still_side,
            "maxInFlight": 2,
        }

    def live_long_side(self) -> int:
        return int(self.camera_config()["longSide"])

    def state(self) -> dict:
        cams = [c for c in self.clients.values() if c.role == "camera"]
        still = None
        if self.still is not None:
            still = {"id": self.still["id"], "source": self.still["source"], "done": self.still["done"],
                     "ts": self.still["ts"]}
        return {
            "type": "state", "version": __version__, "mode": self.mode, "spec": self.engine.spec.key,
            "specs": self.engine.available_specs(), "specNote": self.spec_note,
            "cameras": len(cams), "viewers": len(self.clients) - len(cams), "activeCamera": self.active_camera,
            "camera": self.camera_config(), "still": still, "saveImages": self.snapshots.save_images,
            "targets": {"fps": self.cfg.target_fps, "inferenceMs": 100},
        }

    def summary(self) -> dict:
        s = self.state()
        s.pop("type", None)
        s.update({
            "time": now_iso(), "engine": self.engine.describe(), "stats": self.engine.stats(),
            "counters": self.counters.to_dict(), "snapshots": self.snapshots.stats(),
            "verdicts": self.verdicts.stats(), "clients": [c.describe() for c in self.clients.values()],
            "recentErrors": self.events.recent(kinds={"error", "slowError", "clientError"}, limit=10),
            "system": {"pid": os.getpid(), "cpuCount": os.cpu_count(), "rssMb": process_rss_mb(),
                       "threads": self.cfg.threads, "python": sys.version.split()[0], "load": self.load.read()},
        })
        return s

    def broadcast(self, message: dict, roles: tuple[str, ...] = ("camera", "viewer")) -> None:
        text = json.dumps(message, ensure_ascii=False)
        for c in self.clients.values():
            if c.role in roles:
                c.push(text)

    def broadcast_state(self) -> None:
        self.broadcast(self.state())

    async def set_spec(self, key: str) -> dict:
        loop = asyncio.get_running_loop()
        info = await loop.run_in_executor(None, self.engine.set_spec, key)
        self.spec_note = ""
        self._unk_runs.clear()
        self._unk_captured.clear()
        self.broadcast_state()
        return info

    def set_mode(self, mode: str, by: str = "") -> None:
        if mode not in ("live", "still") or mode == self.mode:
            return
        self.mode = mode
        if mode == "live":
            self.still = None
            self.engine.reset_tracks()
            self._unk_runs.clear()
            self._unk_captured.clear()
        self.events.log("mode", mode=mode, by=by)
        self.broadcast_state()

    # ------------------------------------------------------------------ ライブ (認識スレッドで実行)

    def process_live_frame(self, client_id: int, seq: int, client_ts: int, jpeg: bytes, received: float) -> None:
        if self.mode != "live":
            return
        t0 = time.perf_counter()
        bgr = decode_image(jpeg, self.live_long_side())
        if bgr is None:
            self.counters.frames_rejected += 1
            return
        decode_ms = (time.perf_counter() - t0) * 1000
        result = self.engine.process_live(bgr, with_breakdown=True)
        result["seq"] = seq
        result["clientTs"] = client_ts
        result["timing"]["decodeMs"] = round(decode_ms, 2)
        result["timing"]["queueMs"] = round((t0 - received) * 1000, 2)
        self.counters.record_result(result)
        self._auto_capture_live(jpeg, result)
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._publish_live, client_id, jpeg, result)

    def _auto_capture_live(self, jpeg: bytes, result: dict) -> None:
        """未識別が続くカード・カードが見つからない状態を自動で採取する (頻度は抑える)。"""
        now = time.time()
        seen = set()
        trigger = None
        for card in result["cards"]:
            ident = card["id"]
            seen.add(ident)
            if card["state"] == "unknown" and not card.get("coasting"):
                run = self._unk_runs.get(ident, 0) + 1
                self._unk_runs[ident] = run
                if run >= self.cfg.unk_snapshot_frames and ident not in self._unk_captured:
                    trigger = ident
            else:
                self._unk_runs.pop(ident, None)
        for ident in [k for k in self._unk_runs if k not in seen]:
            self._unk_runs.pop(ident, None)
        self._unk_captured &= seen
        if trigger is not None and now - self._last_auto["unk-live"] >= 5.0:
            self._last_auto["unk-live"] = now
            self._unk_captured.update(c["id"] for c in result["cards"] if c["state"] == "unknown")
            self.save_snapshot("unk-live", jpeg, result, note=f"追跡 {trigger} が {self.cfg.unk_snapshot_frames} フレーム連続で未識別")
        self._empty_run = self._empty_run + 1 if not result["cards"] else 0
        if self._empty_run >= 30 and now - self._last_auto["no-cards"] >= 120.0:
            self._last_auto["no-cards"] = now
            self.save_snapshot("no-cards", jpeg, result, note="30 フレーム連続でカードを検出できない")

    def save_snapshot(self, reason: str, jpeg: bytes | None, result: dict | None, note: str = "",
                      verdict: dict | None = None, force: bool = False) -> concurrent.futures.Future | None:
        """スナップショットを書き込みスレッドへ渡す。自動採取は書き込みが溜まっていたら見送る。"""
        if not force and self._io_pending >= 8:
            return None
        self._io_pending += 1
        extra = {"engine": self.engine.describe(), "stats": self.engine.stats(),
                 "clients": [c.describe() for c in list(self.clients.values())]}

        def work() -> str:
            try:
                snap_id = self.snapshots.add(reason, jpeg, result, note=note, extra=extra, verdict=verdict)
                self.events.log("snapshot", snapshot=snap_id, reason=reason, note=note)
                return snap_id
            finally:
                self._io_pending -= 1

        return self.io.submit(work)

    def _publish_live(self, client_id: int, jpeg: bytes, result: dict) -> None:
        """(イベントループ) 結果を確認 UI とカメラへ配る。"""
        self.last_live = (jpeg, result)
        stats = self.engine.stats()
        head = {"type": "frame", "mode": "live", "seq": result["seq"], "spec": result["spec"],
                "width": result["width"], "height": result["height"], "cards": result["cards"],
                "detected": result["detected"], "timing": result["timing"],
                "fps": stats.get("fps"), "totalMs": stats.get("totalMs"), "serverTs": int(time.time() * 1000)}
        blob = None
        slim = None
        for c in self.clients.values():
            if c.role == "viewer":
                if blob is None:
                    body = json.dumps(head, ensure_ascii=False).encode("utf-8")
                    blob = struct.pack(">I", len(body)) + body + jpeg
                c.push(blob, replaceable=True)
            elif c.id == client_id:
                if slim is None:
                    slim = json.dumps({"type": "result", "mode": "live", "seq": result["seq"],
                                       "cards": [slim_card(x) for x in result["cards"]],
                                       "totalMs": result["timing"]["totalMs"], "fps": stats.get("fps"),
                                       "clientTs": result["clientTs"]}, ensure_ascii=False)
                c.push(slim, replaceable=True)

    # ------------------------------------------------------------------ スチル

    async def request_still(self, by: str) -> dict:
        """スチルを始める。カメラがつながっていれば高解像度の 1 枚を頼み、なければ最後のライブ画像を使う。"""
        cam = self.clients.get(self.active_camera) if self.active_camera else None
        if cam is not None:
            cam.push(json.dumps({"type": "command", "action": "still", "by": by}))
            if self._still_wait is not None:
                self._still_wait.cancel()
            self._still_wait = asyncio.get_running_loop().call_later(3.0, self._still_fallback, by)
            return {"ok": True, "source": "camera", "waiting": True}
        return self._still_from_last(by)

    def _still_fallback(self, by: str) -> None:
        self._still_wait = None
        if self.mode != "still":
            self.events.log("stillFallback", by=by, note="カメラから 3 秒以内に静止画が届かないため最後のライブ画像を使用")
            self._still_from_last(by)

    def _still_from_last(self, by: str) -> dict:
        if self.last_live is None:
            return {"ok": False, "error": "カメラが未接続で、使える画像がありません"}
        self.submit_still(self.last_live[0], source="lastLive", by=by)
        return {"ok": True, "source": "lastLive", "waiting": False}

    def submit_still(self, jpeg: bytes, source: str, by: str) -> concurrent.futures.Future:
        """静止画を認識スレッドへ渡す (イベントループから呼ぶ)。"""
        if self._still_wait is not None:
            self._still_wait.cancel()
            self._still_wait = None
        self._still_seq += 1
        still_id = f"s{int(time.time())}-{self._still_seq}"
        self.mode = "still"
        self.still = {"id": still_id, "source": source, "by": by, "ts": now_iso(), "jpeg": jpeg, "view": None,
                      "result": None, "done": False}
        self.events.log("still", stillId=still_id, source=source, by=by, bytes=len(jpeg))
        self.broadcast_state()
        return self.worker.submit_job(lambda: self._process_still(still_id, jpeg))

    def _process_still(self, still_id: str, jpeg: bytes) -> dict | None:
        """(認識スレッド) 静止画を処理する。速い判定を先に配り、重い認識は届き次第配る。"""
        t0 = time.perf_counter()
        bgr = decode_image(jpeg, self.engine.cfg.max_still_side)
        if bgr is None:
            self.counters.frames_rejected += 1
            self._to_loop(self._still_failed, still_id, "画像を展開できません")
            return None
        decode_ms = (time.perf_counter() - t0) * 1000
        # 確認 UI へ送る画像は長辺 1920 までに抑える (元が大きい静止画でも通信量とメモリを抑える)
        view = jpeg
        if max(bgr.shape[:2]) > 1920 or len(jpeg) > 1_500_000:
            s = min(1.0, 1920.0 / max(bgr.shape[:2]))
            small = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1.0 else bgr
            ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok:
                view = buf.tobytes()

        def on_update(index: int, card: dict) -> None:
            self._to_loop(self._still_update, still_id, index, card)

        def on_done() -> None:
            self._to_loop(self._still_done, still_id)

        result = self.engine.process_still(bgr, on_update=on_update, on_done=on_done, with_breakdown=True)
        result["stillId"] = still_id
        result["timing"]["decodeMs"] = round(decode_ms, 2)
        self.counters.record_result(result)
        self._to_loop(self._publish_still, still_id, view, result)
        return result

    def _to_loop(self, fn, *args) -> None:
        if self.loop is not None:
            self.loop.call_soon_threadsafe(fn, *args)

    def _still_failed(self, still_id: str, error: str) -> None:
        if self.still is None or self.still["id"] != still_id:
            return
        self.events.log("error", where="still", error=error)
        self.broadcast({"type": "notice", "level": "error", "message": f"スチルに失敗: {error}"})
        self.set_mode("live", by="error")

    def _publish_still(self, still_id: str, view: bytes, result: dict) -> None:
        if self.still is None or self.still["id"] != still_id:
            return
        self.still["result"] = result
        self.still["view"] = view
        head = {"type": "still", "mode": "still", "stillId": still_id, "spec": result["spec"],
                "width": result["width"], "height": result["height"], "cards": result["cards"],
                "detected": result["detected"], "timing": result["timing"], "pending": result["pending"],
                "source": self.still["source"]}
        body = json.dumps(head, ensure_ascii=False).encode("utf-8")
        blob = struct.pack(">I", len(body)) + body + view
        slim = json.dumps({"type": "result", "mode": "still", "stillId": still_id,
                           "cards": [slim_card(x) for x in result["cards"]], "pending": result["pending"],
                           "totalMs": result["timing"]["totalMs"]}, ensure_ascii=False)
        for c in self.clients.values():
            c.push(blob if c.role == "viewer" else slim)
        if not result["pending"]:
            self._still_done(still_id)

    def _still_update(self, still_id: str, index: int, card: dict) -> None:
        if self.still is None or self.still["id"] != still_id or self.still["result"] is None:
            # 速い判定の配信より先に届いた更新は、配信後に反映されるよう少し待って再試行する
            if self.still is not None and self.still["id"] == still_id and self.loop is not None:
                self.loop.call_later(0.05, self._still_update, still_id, index, card)
            return
        cards = self.still["result"]["cards"]
        if 0 <= index < len(cards):
            cards[index] = card
        self.broadcast({"type": "stillUpdate", "stillId": still_id, "index": index, "card": card}, roles=("viewer",))
        self.broadcast({"type": "stillUpdate", "stillId": still_id, "index": index, "card": slim_card(card)},
                       roles=("camera",))

    def _still_done(self, still_id: str) -> None:
        if self.still is None or self.still["id"] != still_id:
            return
        if self.still["result"] is None and self.loop is not None:
            self.loop.call_later(0.05, self._still_done, still_id)
            return
        if self.still["done"]:
            return
        self.still["done"] = True
        result = self.still["result"]
        for c in result["cards"]:
            c["pending"] = []
        result["pending"] = []
        self.broadcast({"type": "stillDone", "stillId": still_id, "slow": self.engine.stats().get("slow", {})})
        unknown = [c for c in result["cards"] if c["state"] != "confirmed"]
        if unknown or not result["cards"]:
            note = f"スチルで未識別 {len(unknown)} 枚" if result["cards"] else "スチルでカードを検出できない"
            self.save_snapshot("unk-still", self.still["jpeg"], result, note=note)

    # ------------------------------------------------------------------ 合否判定

    async def record_verdict(self, verdict: str, comment: str, wrong: list[int]) -> dict:
        if self.mode == "still" and self.still is not None and self.still.get("result") is not None:
            jpeg, result, target = self.still["jpeg"], self.still["result"], "still"
        elif self.last_live is not None:
            jpeg, result = self.last_live
            target = "live"
        else:
            raise web.HTTPConflict(text=json.dumps({"error": "判定の対象になる認識結果がまだありません"}, ensure_ascii=False),
                                   content_type="application/json")
        info = {"verdict": verdict, "comment": comment, "wrongCards": wrong, "target": target}
        fut = self.save_snapshot(f"verdict-{verdict}", jpeg, result, note=comment[:200], verdict=info, force=True)
        snap_id = await asyncio.wrap_future(fut)
        cards = [{"cardNo": c.get("cardNo"), "name": c.get("name"), "state": c.get("state")} for c in result.get("cards", [])]
        item = self.verdicts.add(verdict, comment, snapshot=snap_id, target=target, spec=result.get("spec"),
                                 cards=cards, wrongCards=wrong)
        self.events.log("verdict", verdictId=item["id"], verdict=verdict, snapshot=snap_id, comment=comment[:200])
        self.broadcast({"type": "verdict", "item": item, "stats": self.verdicts.stats()}, roles=("viewer",))
        return item


# ============================================================================ HTTP

def _json(data, status: int = 200) -> web.Response:
    return web.json_response(data, status=status, dumps=lambda d: json.dumps(d, ensure_ascii=False))


def _error(status: int, message: str) -> web.Response:
    return _json({"error": message}, status=status)


def _query_int(request: web.Request, name: str, default: int, low: int, high: int) -> int:
    """数値の問い合わせ項目を読む。数値でなければ既定値、範囲外なら範囲内へ丸める。"""
    try:
        value = int(request.query.get(name, "") or default)
    except ValueError:
        value = default
    return min(max(value, low), high)


def _request_token(request: web.Request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.query.get("token")


def _same_origin(request: web.Request) -> bool:
    """別サイトのページからの要求を拒否する (CSRF・WebSocket の乗っ取り対策)。"""
    site = request.headers.get("Sec-Fetch-Site")
    if site and site not in ("same-origin", "none"):
        return False
    origin = request.headers.get("Origin")
    if origin is None:
        return True
    host_port = security.origin_host_port(origin)
    if host_port is None:
        return False
    host = request.host.lower()
    if ":" not in host.rsplit("]", 1)[-1]:
        host = f"{host}:{443 if request.secure else 80}"
    return host_port == host


def _csp(request: web.Request) -> str:
    host = request.host
    return ("default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
            f"connect-src 'self' ws://{host} wss://{host}; style-src 'self'; script-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")


def build_app(hub: Hub) -> web.Application:
    cfg = hub.cfg

    @web.middleware
    async def guard(request: web.Request, handler):
        remote = request.remote or ""
        host = security.host_only(request.host)
        if host not in hub.allowed_hosts:
            return _error(421, "この Host ではアクセスできません")
        path = request.path
        public = path in ("/", "/cam", "/healthz", "/favicon.ico") or path.startswith("/static/")
        if not public:
            if not _same_origin(request):
                hub.events.log("denied", why="origin", remote=remote, path=path,
                               origin=request.headers.get("Origin", "")[:120])
                return _error(403, "別サイトからの要求は受け付けません")
            if hub.guard.locked(remote):
                return _error(429, "認証の失敗が続いたため一時的に受け付けません")
            if not (cfg.trust_loopback and security.is_loopback(remote)):
                if not security.token_matches(hub.token, _request_token(request)):
                    hub.guard.failure(remote)
                    hub.events.log("denied", why="token", remote=remote, path=path)
                    return _error(401, "接続トークンが必要です")
                hub.guard.success(remote)
            if not hub.limiter.allow(remote):
                return _error(429, "要求が多すぎます")
        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            resp = exc
        if isinstance(resp, web.WebSocketResponse):
            return resp
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        resp.headers.setdefault("Content-Security-Policy", _csp(request))
        if path in ("/", "/cam"):
            resp.headers["Cache-Control"] = "no-store"          # ページ本体は保存させない (static_file の no-cache より優先)
        elif not public:
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    app = web.Application(middlewares=[guard], client_max_size=cfg.max_frame_bytes + 65536)
    routes = web.RouteTableDef()

    # ---------------------------------------------------------------- 静的ファイル

    def static_file(name: str) -> web.Response:
        path = (cfg.web_dir / name)
        if path.suffix not in STATIC_TYPES or not path.is_file() or path.parent != cfg.web_dir:
            raise web.HTTPNotFound()
        resp = web.Response(body=path.read_bytes(), content_type=STATIC_TYPES[path.suffix].split(";")[0],
                            charset="utf-8" if "charset" in STATIC_TYPES[path.suffix] else None)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @routes.get("/")
    async def index(_request):
        return static_file("index.html")

    @routes.get("/cam")
    async def cam(_request):
        return static_file("cam.html")

    @routes.get("/static/{name}")
    async def static(request):
        name = request.match_info["name"]
        if "/" in name or "\\" in name or name.startswith("."):
            raise web.HTTPNotFound()
        return static_file(name)

    @routes.get("/favicon.ico")
    async def favicon(_request):
        return web.Response(status=204)

    @routes.get("/healthz")
    async def healthz(_request):
        return _json({"ok": True, "version": __version__})

    # ---------------------------------------------------------------- 状態と操作

    @routes.get("/api/state")
    async def api_state(_request):
        s = hub.state()
        s["stats"] = hub.engine.stats()
        s["verdicts"] = hub.verdicts.stats()
        return _json(s)

    @routes.post("/api/config")
    async def api_config(request):
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return _error(400, "JSON を読めません")
        if not isinstance(body, dict):
            return _error(400, "JSON のオブジェクトで指定してください")
        out: dict = {}
        if "saveImages" in body:
            hub.snapshots.save_images = bool(body["saveImages"])
            hub.events.log("config", saveImages=hub.snapshots.save_images)
            out["saveImages"] = hub.snapshots.save_images
        if "targetFps" in body:
            try:
                cfg.target_fps = float(min(max(float(body["targetFps"]), 1.0), 30.0))
            except (TypeError, ValueError):
                return _error(400, "targetFps は数値で指定してください")
            out["targetFps"] = cfg.target_fps
        if "spec" in body:
            key = str(body["spec"])
            if key not in hub.registry.specs:
                return _error(400, f"未定義のモデル仕様: {key}")
            try:
                out.update(await hub.set_spec(key))
            except SpecError as exc:
                hub.events.log("error", where="spec", spec=key, error=str(exc))
                return _error(409, str(exc))
        hub.broadcast_state()
        out["state"] = hub.state()
        return _json(out)

    def _check_image(data: bytes) -> str | None:
        if not data:
            return "画像が空です"
        if len(data) > cfg.max_frame_bytes:
            return "画像が大きすぎます"
        info = security.sniff_image_size(data)
        if info is None:
            return "JPEG / PNG / WebP 以外の画像は扱えません"
        if info[1] * info[2] > cfg.max_frame_pixels:
            return "画素数が多すぎます"
        return None

    @routes.post("/api/still")
    async def api_still(request):
        data = await request.read()
        if data:
            problem = _check_image(data)
            if problem:
                return _error(400, problem)
            hub.submit_still(data, source="upload", by="pc")
            return _json({"ok": True, "source": "upload"})
        out = await hub.request_still(by="pc")
        return _json(out, status=200 if out.get("ok") else 409)

    @routes.post("/api/live")
    async def api_live(_request):
        hub.set_mode("live", by="pc")
        return _json({"ok": True, "mode": hub.mode})

    @routes.post("/api/frame")
    async def api_frame(request):
        """HTTP で 1 枚送って結果を受け取る (WebSocket を使えないクライアントと自動テスト用)。"""
        data = await request.read()
        problem = _check_image(data)
        if problem:
            return _error(400, problem)
        mode = request.query.get("mode", "live")
        hub.counters.frames_received += 1
        if mode == "still":
            fut = hub.submit_still(data, source="api", by="api")
            result = await asyncio.wrap_future(fut)
            if result is None:
                return _error(400, "画像を展開できません")
            if request.query.get("wait", "1") != "0":
                deadline = time.time() + _query_int(request, "timeout", 600, 1, 3600)
                while hub.still is not None and hub.still["id"] == result["stillId"] and not hub.still["done"]:
                    if time.time() > deadline:
                        break
                    await asyncio.sleep(0.05)
                if hub.still is not None and hub.still["id"] == result["stillId"] and hub.still["result"] is not None:
                    result = hub.still["result"]
            return _json(result)
        if hub.mode != "live":
            return _error(409, "スチル表示中です (POST /api/live でライブへ戻してください)")
        seq = _query_int(request, "seq", 0, 0, 2**31 - 1)

        def job():
            hub.process_live_frame(0, seq, int(time.time() * 1000), data, time.perf_counter())
            return True

        await asyncio.wrap_future(hub.worker.submit_job(job))
        await asyncio.sleep(0)   # 配信 (call_soon_threadsafe) を先に走らせる
        if hub.last_live is None:
            return _error(400, "画像を展開できません")
        return _json(hub.last_live[1])

    @routes.post("/api/verdict")
    async def api_verdict(request):
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return _error(400, "JSON を読めません")
        verdict = body.get("verdict") if isinstance(body, dict) else None
        if verdict not in ("pass", "fail"):
            return _error(400, "verdict は pass (合格) か fail (不合格) を指定してください")
        comment = str(body.get("comment") or "")[:2000]
        wrong_raw = body.get("wrongCards") or []
        if not isinstance(wrong_raw, list) or len(wrong_raw) > 32 or not all(isinstance(x, int) for x in wrong_raw):
            return _error(400, "wrongCards はカード番号 (0 始まりの並び順) の配列で指定してください")
        item = await hub.record_verdict(verdict, comment, [int(x) for x in wrong_raw])
        return _json({"ok": True, "item": item, "stats": hub.verdicts.stats()})

    @routes.get("/api/verdicts")
    async def api_verdicts(request):
        limit = _query_int(request, "limit", 50, 1, 500)
        return _json({"items": hub.verdicts.list(limit), "stats": hub.verdicts.stats()})

    # ---------------------------------------------------------------- 接続情報と QR

    def _connect_info() -> dict:
        addrs = security.local_addresses()
        return {
            "httpsPort": cfg.https_port, "httpPort": cfg.http_port, "addresses": addrs, "token": hub.token,
            "spkiPin": hub.tls.spki_sha256, "certSha256": hub.tls.cert_sha256_hex, "certNotAfter": hub.tls.not_after,
            "urls": [{"address": a, "url": qr.connect_url(a, cfg.https_port, hub.token, hub.tls.spki_sha256)}
                     for a in addrs],
            "httpsReachable": cfg.https_host not in ("127.0.0.1", "localhost", "::1"),
        }

    @routes.get("/api/connect")
    async def api_connect(_request):
        return _json(_connect_info())

    @routes.get("/api/qr.svg")
    async def api_qr(request):
        info = _connect_info()
        address = request.query.get("address") or (info["addresses"][0] if info["addresses"] else "")
        if address not in info["addresses"]:
            return _error(404, "この PC のアドレスではありません")
        svg = qr.qr_svg(qr.connect_url(address, cfg.https_port, hub.token, hub.tls.spki_sha256))
        return web.Response(text=svg, content_type="image/svg+xml")

    # ---------------------------------------------------------------- 診断 API

    @routes.get("/api/diag/summary")
    async def diag_summary(_request):
        return _json(hub.summary())

    @routes.get("/api/diag/events")
    async def diag_events(request):
        since = _query_int(request, "since", 0, 0, 2**62)
        limit = _query_int(request, "limit", 200, 1, 2000)
        return _json({"events": hub.events.recent(since, limit), "counts": dict(hub.events.counts)})

    @routes.get("/api/diag/snapshots")
    async def diag_snapshots(request):
        limit = _query_int(request, "limit", 100, 1, 1000)
        return _json({"snapshots": hub.snapshots.list(limit, request.query.get("reason")),
                      "stats": hub.snapshots.stats()})

    @routes.post("/api/diag/snapshot")
    async def diag_snapshot_now(request):
        note = ""
        if request.can_read_body:
            try:
                note = str((await request.json()).get("note") or "")[:500]
            except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
                note = ""
        if hub.mode == "still" and hub.still is not None and hub.still.get("result") is not None:
            jpeg, result = hub.still["jpeg"], hub.still["result"]
        elif hub.last_live is not None:
            jpeg, result = hub.last_live
        else:
            return _error(409, "保存できる認識結果がまだありません")
        snap_id = await asyncio.wrap_future(hub.save_snapshot("manual", jpeg, result, note=note, force=True))
        return _json({"ok": True, "id": snap_id})

    @routes.get("/api/diag/snapshots/{snap_id}")
    async def diag_snapshot(request):
        meta = hub.snapshots.get(request.match_info["snap_id"])
        if meta is None:
            return _error(404, "スナップショットがありません")
        return _json(meta)

    @routes.get("/api/diag/snapshots/{snap_id}/{name}")
    async def diag_snapshot_file(request):
        path = hub.snapshots.file_path(request.match_info["snap_id"], request.match_info["name"])
        if path is None:
            return _error(404, "ファイルがありません")
        return web.Response(body=path.read_bytes(), content_type="image/jpeg")

    @routes.delete("/api/diag/snapshots/{snap_id}")
    async def diag_snapshot_delete(request):
        ok = hub.snapshots.delete(request.match_info["snap_id"])
        if ok:
            hub.events.log("snapshotDeleted", snapshot=request.match_info["snap_id"])
        return _json({"ok": ok}, status=200 if ok else 404)

    @routes.get("/api/diag/report.md")
    async def diag_report(request):
        snaps = hub.snapshots.list(200)
        # 不合格・未識別を優先して詳しく載せる
        order = sorted(snaps, key=lambda b: (b["verdict"] != "fail", b["unknown"] == 0, -b["epoch"]))
        details = [m for m in (hub.snapshots.get(b["id"]) for b in order[:12]) if m]
        base = f"{request.scheme}://{request.host}"
        text = build_report(hub.summary(), snaps, details, hub.verdicts.list(50), hub.events.recent(limit=80), base)
        return web.Response(text=text, content_type="text/markdown", charset="utf-8")

    @routes.post("/api/diag/client-log")
    async def diag_client_log(request):
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return _error(400, "JSON を読めません")
        if not isinstance(body, dict):
            return _error(400, "JSON のオブジェクトで指定してください")
        level = str(body.get("level") or "info")[:16]
        kind = "clientError" if level == "error" else "clientLog"
        if kind == "clientError":
            hub.counters.errors += 1
        hub.events.log(kind, remote=request.remote, source=str(body.get("source") or "")[:40],
                       message=str(body.get("message") or "")[:1000], detail=str(body.get("detail") or "")[:2000])
        return _json({"ok": True})

    @routes.post("/api/shutdown")
    async def api_shutdown(request):
        if not security.is_loopback(request.remote):
            return _error(403, "PC 本体からのみ停止できます")
        hub.events.log("shutdownRequested")
        if hub.shutdown_event is not None:
            hub.shutdown_event.set()
        return _json({"ok": True})

    # ---------------------------------------------------------------- WebSocket

    async def sender(client: Client) -> None:
        ws = client.ws

        async def send(message) -> None:
            if isinstance(message, (bytes, bytearray)):
                await ws.send_bytes(message)
            else:
                await ws.send_str(message)

        try:
            while not ws.closed:
                await client.wake.wait()
                client.wake.clear()
                while client.ctrl:
                    await send(client.ctrl.popleft())
                latest, client.latest = client.latest, None
                if latest is not None:
                    await send(latest)
                    client.frames_out += 1
        except (ConnectionError, asyncio.CancelledError, RuntimeError):
            pass

    @routes.get("/ws")
    async def websocket(request):
        role = request.query.get("role", "viewer")
        if role not in ("camera", "viewer"):
            return _error(400, "role は camera か viewer")
        if len(hub.clients) >= MAX_CLIENTS:
            return _error(503, "接続数の上限です")
        ws = web.WebSocketResponse(max_msg_size=cfg.max_frame_bytes + 64, heartbeat=20.0, compress=False)
        await ws.prepare(request)
        client = Client(id=hub._next_client, role=role, ws=ws, remote=request.remote or "",
                        app=request.query.get("app", "")[:24], device=request.query.get("device", "")[:60],
                        bucket=security.RateLimiter(30.0, burst=45.0))
        hub._next_client += 1
        hub.clients[client.id] = client
        if role == "camera":
            previous = hub.clients.get(hub.active_camera) if hub.active_camera else None
            hub.active_camera = client.id
            if previous is not None and previous.id != client.id:
                previous.push(json.dumps({"type": "control", "active": False,
                                          "message": "別のカメラが接続されたため、このカメラは待機します"}))
        client.task = asyncio.create_task(sender(client))
        hub.events.log("connect", client=client.id, role=role, remote=client.remote, app=client.app, device=client.device)
        welcome = hub.state()
        welcome["type"] = "welcome"
        welcome["clientId"] = client.id
        client.push(json.dumps(welcome, ensure_ascii=False))
        hub.broadcast_state()
        if role == "viewer":
            # 途中参加の確認 UI へ、表示中のスチルを送る
            still = hub.still
            if hub.mode == "still" and still is not None and still.get("result") is not None and still.get("view"):
                r = still["result"]
                head = {"type": "still", "mode": "still", "stillId": still["id"], "spec": r["spec"], "width": r["width"],
                        "height": r["height"], "cards": r["cards"], "detected": r["detected"], "timing": r["timing"],
                        "pending": r["pending"], "source": still["source"]}
                body = json.dumps(head, ensure_ascii=False).encode("utf-8")
                client.push(struct.pack(">I", len(body)) + body + still["view"])
                if still["done"]:
                    client.push(json.dumps({"type": "stillDone", "stillId": still["id"]}))
        try:
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    await on_binary(client, msg.data)
                elif msg.type == WSMsgType.TEXT:
                    await on_text(client, msg.data)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            hub.clients.pop(client.id, None)
            if hub.active_camera == client.id:
                others = [c.id for c in hub.clients.values() if c.role == "camera"]
                hub.active_camera = others[-1] if others else None
                if hub.active_camera is not None:
                    hub.clients[hub.active_camera].push(json.dumps({"type": "control", "active": True}))
            if client.task is not None:
                client.task.cancel()
            hub.events.log("disconnect", client=client.id, role=role, framesIn=client.frames_in,
                           framesOut=client.frames_out)
            hub.broadcast_state()
        return ws

    async def on_binary(client: Client, data: bytes) -> None:
        if client.role != "camera" or len(data) <= HEADER.size:
            hub.counters.frames_rejected += 1
            return
        kind, seq, client_ts = HEADER.unpack_from(data, 0)
        jpeg = bytes(data[HEADER.size:])
        hub.counters.frames_received += 1
        client.frames_in += 1
        if client.bucket is not None and not client.bucket.allow("f"):
            hub.counters.frames_rejected += 1
            return
        problem = _check_image(jpeg)
        if problem:
            hub.counters.frames_rejected += 1
            client.push(json.dumps({"type": "notice", "level": "warn", "message": problem, "seq": seq},
                                   ensure_ascii=False))
            return
        if kind == FRAME_STILL:
            hub.submit_still(jpeg, source="camera", by=client.app or "camera")
        elif kind == FRAME_LIVE:
            if client.id != hub.active_camera or hub.mode != "live":
                return
            if not hub.worker.submit_live((client.id, seq, client_ts, jpeg, time.perf_counter())):
                hub.counters.frames_dropped += 1
        else:
            hub.counters.frames_rejected += 1

    async def on_text(client: Client, text: str) -> None:
        if len(text) > 16384:
            return
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            return
        if not isinstance(msg, dict):
            return
        kind = msg.get("type")
        if kind == "hello":
            client.app = str(msg.get("app") or client.app)[:24]
            client.device = str(msg.get("device") or client.device)[:120]
            hub.events.log("hello", client=client.id, app=client.app, device=client.device,
                           version=str(msg.get("version") or "")[:24])
            hub.broadcast_state()
        elif kind == "status":
            status = {k: v for k, v in msg.items() if k != "type" and isinstance(v, (int, float, str, bool, type(None)))}
            client.status = dict(list(status.items())[:24])
            client.status["at"] = now_iso()
        elif kind == "mode":
            if msg.get("mode") == "live":
                hub.set_mode("live", by=client.role)
            elif msg.get("mode") == "still":
                out = await hub.request_still(by=client.role) if client.role == "viewer" else hub._still_from_last(client.role)
                if not out.get("ok"):
                    client.push(json.dumps({"type": "notice", "level": "warn", "message": out.get("error", "")},
                                           ensure_ascii=False))
        elif kind == "ping":
            client.push(json.dumps({"type": "pong", "t": msg.get("t"), "serverTs": int(time.time() * 1000)}))
        elif kind == "log":
            level = str(msg.get("level") or "info")[:16]
            if level == "error":
                hub.counters.errors += 1
            hub.events.log("clientError" if level == "error" else "clientLog", client=client.id, role=client.role,
                           message=str(msg.get("message") or "")[:1000])

    app.add_routes(routes)
    return app


# ============================================================================ 起動

def _ssl_context(tls: security.TlsMaterial) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(tls.cert_path), str(tls.key_path))
    return ctx


async def serve(cfg: AppConfig, ready: asyncio.Event | None = None, hub_out: list | None = None) -> int:
    """サーバを起動し、停止の合図 (Ctrl+C か POST /api/shutdown) まで動かす。"""
    loop = asyncio.get_running_loop()
    hub = Hub(cfg)
    hub.start(loop)
    if hub_out is not None:
        hub_out.append(hub)
    app = build_app(hub)
    runner = web.AppRunner(app, access_log=None, handle_signals=False)
    await runner.setup()
    sites = []
    try:
        if cfg.http_port:
            site = web.TCPSite(runner, cfg.http_host, cfg.http_port)
            await site.start()
            sites.append(site)
        if cfg.https_port:
            site = web.TCPSite(runner, cfg.https_host, cfg.https_port, ssl_context=_ssl_context(hub.tls))
            await site.start()
            sites.append(site)
    except OSError as exc:
        print(f"ポートを開けません: {exc}", file=sys.stderr)
        await runner.cleanup()
        hub.close()
        return 2
    info = {"pid": os.getpid(), "http": f"http://{cfg.http_host}:{cfg.http_port}" if cfg.http_port else None,
            "https": f"https://{cfg.https_host}:{cfg.https_port}" if cfg.https_port else None,
            "startedAt": now_iso(), "host": socket.gethostname()}
    (cfg.data_dir / "server.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"BSCardScouter {__version__} (PID {os.getpid()}) モデル仕様: {hub.engine.spec.key}", flush=True)
    if cfg.http_port:
        print(f"  確認 UI (この PC): http://127.0.0.1:{cfg.http_port}/", flush=True)
    if cfg.https_port:
        for addr in security.local_addresses()[:3]:
            print(f"  カメラ用 (LAN)   : https://{addr}:{cfg.https_port}/cam  ※接続 QR は確認 UI に表示", flush=True)
    if ready is not None:
        ready.set()
    try:
        await hub.shutdown_event.wait()
    except asyncio.CancelledError:
        pass
    finally:
        for c in list(hub.clients.values()):
            await c.ws.close(code=1001, message=b"server shutdown")
        await runner.cleanup()
        hub.close()
        try:
            (cfg.data_dir / "server.json").unlink()
        except OSError:
            pass
    return 0


def run_server(cfg: AppConfig, open_browser: bool = False) -> int:
    if open_browser and cfg.http_port:
        import webbrowser

        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{cfg.http_port}/")).start()
    try:
        return asyncio.run(serve(cfg))
    except KeyboardInterrupt:
        return 0
    except SpecError as exc:
        print(str(exc), file=sys.stderr)
        return 2
