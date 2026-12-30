# 🤖[AI 生成 (Claude)]
"""フレーム処理: 検出 -> 追跡 -> 照合 (同期) -> OCR / LLM (別スレッド)。

ライブ映像の処理は検出と照合だけにして遅延を抑え、時間のかかる読み取りは
1 本のワーカーに回して結果を後から追跡中のカードへ反映する。
"""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .cardno import normalize_manual
from .detector import CardDetector, Detection, quad_size
from .gallery import Gallery, descriptor, similarity
from .llm_engine import LlmEngine
from .ocr_engine import OCR_CARD_HEIGHT, OcrEngine, Reading
from .rectify import flip180, rectify

log = logging.getLogger("bsscouter")

ENGINES = ("hybrid", "match", "ocr", "llm")
CAMERA_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_CHAINS = {"hybrid": ("match", "ocr", "llm"), "match": ("match",), "ocr": ("ocr",), "llm": ("llm",)}
_OPEN = ("new", "unknown", "tentative")


@dataclass
class Config:
    engine: str = "hybrid"
    ocr_model: str = "small"
    llm_model: str | None = None
    llm_fallback: bool = True        # hybrid で OCR が不確かな時に LLM を使う
    accept_confidence: float = 0.6   # これ未満は「要確認」
    min_ocr_card_px: int = 600       # OCR を試すカード長辺の画素数
    auto_enroll: bool = True         # 確かな読み取りを照合用に登録する
    max_cameras: int = 4
    history_frames: int = 30


@dataclass
class Track:
    track_id: int
    quad: np.ndarray                 # 正規化座標
    card_no: str | None = None
    confidence: float = 0.0
    source: str = ""
    status: str = "new"
    hits: int = 1
    misses: int = 0
    attempts: int = 0
    hires_tries: int = 0
    pending: bool = False
    low_res: bool = False
    desc: tuple | None = None        # 識別時点の見た目 (差し替え検知用)
    seen_desc: tuple | None = None   # 直近の見た目
    thumb: np.ndarray | None = None  # 登録・確認表示用の 360x504

    def reset_identity(self) -> None:
        self.card_no, self.confidence, self.source, self.status = None, 0.0, "", "new"
        self.attempts = self.hires_tries = 0
        self.desc = None


@dataclass
class Camera:
    camera_id: str
    detector: CardDetector = field(default_factory=CardDetector)
    lock: threading.RLock = field(default_factory=threading.RLock)
    tracks: dict[int, Track] = field(default_factory=dict)
    order: list[int] = field(default_factory=list)
    next_id: int = 1
    seq: int = 0
    last_small: np.ndarray | None = None
    last_dets: list[Detection] = field(default_factory=list)
    last_change: float = 0.0
    last_seen: float = 0.0
    last_hires_request: float = 0.0
    image_size: tuple[int, int] = (0, 0)
    jpeg: bytes = b""
    result: dict = field(default_factory=dict)
    arrivals: deque = field(default_factory=lambda: deque(maxlen=60))
    timings: deque = field(default_factory=lambda: deque(maxlen=200))
    history: deque = field(default_factory=lambda: deque(maxlen=30))
    client: dict = field(default_factory=dict)
    # 確定できなかった読み取り: (見た目, 番号, 信頼度, 根拠)。同じ見た目のカードに候補として示す
    suggestions: deque = field(default_factory=lambda: deque(maxlen=16))


@dataclass
class Job:
    camera_id: str | None
    track_id: int | None
    card: np.ndarray  # OCR 用の縦向き高解像度画像
    desc: tuple
    chain: tuple


def _bbox(q: np.ndarray) -> tuple[float, float, float, float]:
    return float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())


def _iou(a, b) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    a = np.asarray(values, float)
    return {"n": len(a), "mean": round(float(a.mean()), 1), "p50": round(float(np.percentile(a, 50)), 1),
            "p95": round(float(np.percentile(a, 95)), 1), "max": round(float(a.max()), 1)}


class Scout:
    def __init__(self, data_dir: Path | None, models_dir: Path, config: Config | None = None,
                 llm_url: str | None = None, llama_server: str | None = None) -> None:
        self.config = config or Config()
        self.data_dir = Path(data_dir) if data_dir else None
        self.models_dir = Path(models_dir)
        self.gallery = Gallery(self.data_dir / "gallery" if self.data_dir else None)
        self.ocr = OcrEngine(self.config.ocr_model, self.models_dir / "ocr")
        self.llm = LlmEngine(self.models_dir / "llm", self.config.llm_model, llama_server, llm_url,
                             log_dir=self.data_dir / "logs" if self.data_dir else None)
        self.cameras: dict[str, Camera] = {}
        self._cameras_lock = threading.Lock()
        self.events: deque = deque(maxlen=500)
        self.streams = 0  # 配信中のオーバーレイ映像の数
        self._event_id = 0
        self.started = time.time()
        self._jobs: queue.Queue[Job | None] = queue.Queue(maxsize=12)
        self._busy = 0
        self._worker = threading.Thread(target=self._work, name="reader", daemon=True)
        self._worker.start()

    # ---- 共通 -----------------------------------------------------------
    def event(self, kind: str, **detail) -> None:
        self._event_id += 1
        self.events.append({"id": self._event_id, "t": round(time.time(), 3), "type": kind, **detail})

    def camera(self, camera_id: str) -> Camera:
        if not CAMERA_ID.match(camera_id):
            raise ValueError("camera は英数字・_・- の 32 文字以内")
        with self._cameras_lock:
            cam = self.cameras.get(camera_id)
            if cam is None:
                if len(self.cameras) >= self.config.max_cameras:
                    oldest = min(self.cameras.values(), key=lambda c: c.last_seen)
                    del self.cameras[oldest.camera_id]
                cam = Camera(camera_id, history=deque(maxlen=self.config.history_frames))
                self.cameras[camera_id] = cam
                self.event("camera_added", camera=camera_id)
            cam.last_seen = time.time()
            return cam

    def chain(self) -> tuple:
        steps = _CHAINS[self.config.engine]
        if self.config.engine == "hybrid" and not (self.config.llm_fallback and self.llm.available()):
            steps = tuple(s for s in steps if s != "llm")
        return steps

    def configure(self, **changes) -> dict:
        cfg = self.config
        engine = changes.get("engine", cfg.engine)
        if engine not in ENGINES:
            raise ValueError(f"engine は {ENGINES} のいずれか")
        if "ocr_model" in changes and changes["ocr_model"] != cfg.ocr_model:
            candidate = OcrEngine(changes["ocr_model"], self.models_dir / "ocr")
            if changes["ocr_model"] not in ("small", "medium") or not candidate.available():
                raise ValueError("ocr_model が利用できません")
            self.ocr = candidate
            cfg.ocr_model = changes["ocr_model"]
        if changes.get("llm_model"):
            self.llm.switch(changes["llm_model"])
            cfg.llm_model = changes["llm_model"]
        if engine == "llm" and not self.llm.available():
            raise ValueError("LLM が利用できません (models/llm と llama-server を確認)")
        cfg.engine = engine
        for key in ("llm_fallback", "auto_enroll"):
            if key in changes:
                setattr(cfg, key, bool(changes[key]))
        if "accept_confidence" in changes:
            cfg.accept_confidence = float(np.clip(changes["accept_confidence"], 0.1, 0.99))
        if "min_ocr_card_px" in changes:
            cfg.min_ocr_card_px = int(np.clip(changes["min_ocr_card_px"], 100, 4000))
        self.reset_tracks()
        self.event("config", config=asdict(cfg))
        return self.engines()

    def engines(self) -> dict:
        ocr_models = [m for m in ("small", "medium")
                      if OcrEngine(m, self.models_dir / "ocr").available()]
        return {"config": asdict(self.config), "engines": list(ENGINES), "chain": list(self.chain()),
                "ocr_models": ocr_models, "llm_available": self.llm.available(),
                "llm_models": self.llm.models(), "llm_model": self.llm.current_model()}

    def reset_tracks(self) -> None:
        for cam in list(self.cameras.values()):
            with cam.lock:
                cam.tracks.clear()
                cam.order.clear()
                cam.suggestions.clear()
                cam.last_small = None
                cam.detector.reset()

    # ---- 追跡 ------------------------------------------------------------
    def _track(self, cam: Camera, dets: list[Detection], width: int, height: int) -> list[Track]:
        quads = [d.quad / (width, height) for d in dets]
        pairs = sorted(((_iou(_bbox(q), _bbox(t.quad)), i, tid)
                        for i, q in enumerate(quads) for tid, t in cam.tracks.items()), reverse=True)
        assigned: dict[int, int] = {}
        used: set[int] = set()
        for iou, i, tid in pairs:
            if iou < 0.3:
                break
            if i not in assigned and tid not in used:
                assigned[i] = tid
                used.add(tid)
        out: list[Track] = []
        for i, q in enumerate(quads):
            tid = assigned.get(i)
            if tid is None:
                track = Track(cam.next_id, q)
                cam.tracks[track.track_id] = track
                cam.next_id += 1
                used.add(track.track_id)
            else:
                track = cam.tracks[tid]
                track.quad = q
                track.hits += 1
                track.misses = 0
            out.append(track)
        for tid in [t for t in cam.tracks if t not in used]:
            cam.tracks[tid].misses += 1
            if cam.tracks[tid].misses > 8:
                del cam.tracks[tid]
        cam.order = [t.track_id for t in out]
        return out

    # ---- 識別 ------------------------------------------------------------
    def _identify_live(self, cam: Camera, image: np.ndarray, track: Track) -> None:
        chain = self.chain()
        settled = track.status in ("recognized", "confirmed")
        # 確定済みは 5 フレームに 1 回だけ確かめる (track ごとにずらして負荷を均す)
        if settled and (cam.seq + track.track_id) % 5:
            return
        h, w = image.shape[:2]
        quad = (track.quad * (w, h)).astype(np.float32)
        card = rectify(image, quad, 504)
        track.seen_desc = descriptor(card, 0.06)
        if track.desc is not None:
            same = max(similarity(track.desc, track.seen_desc),
                       similarity(track.desc, descriptor(flip180(card), 0.06)))
            if same < 0.4:  # 同じ場所に別のカードが置かれた
                self.event("card_changed", camera=cam.camera_id, track=track.track_id, was=track.card_no)
                track.reset_identity()
        if track.source == "user":
            return  # 利用者の確定は、カードが差し替わるまで自動の結果で上書きしない
        if "match" in chain:
            m = self.gallery.match(card)
            if m:
                upright = card if m.orientation == 0 else flip180(card)
                self._assign(cam, track, m.card_no, m.confidence, "gallery",
                             "confirmed" if m.confirmed else "recognized")
                track.desc = track.seen_desc
                track.thumb = cv2.resize(upright, (360, 504), interpolation=cv2.INTER_AREA)
                return
        if track.status in ("recognized", "confirmed"):
            return  # 一時的な照合失敗では結果を捨てない
        if not track.card_no and cam.suggestions:
            flipped = descriptor(flip180(card), 0.06)
            score, hint = max(((max(similarity(s[0], track.seen_desc), similarity(s[0], flipped)), s)
                               for s in cam.suggestions), key=lambda x: x[0])
            if score >= 0.75:
                self._assign(cam, track, hint[1], hint[2], hint[3], "tentative")
                track.desc = track.seen_desc
        if track.thumb is None:
            track.thumb = cv2.resize(card, (360, 504), interpolation=cv2.INTER_AREA)
        readers = tuple(s for s in chain if s != "match")
        track.low_res = max(quad_size(quad)) < self.config.min_ocr_card_px
        if readers and not track.low_res and not track.pending and track.attempts < 2 and track.hits >= 2:
            job = Job(cam.camera_id, track.track_id, rectify(image, quad, OCR_CARD_HEIGHT), track.seen_desc, readers)
            if self._submit(job):
                track.pending = True
                track.attempts += 1
                if not track.card_no:
                    track.status = "pending"

    def _assign(self, cam: Camera, track: Track, card_no: str, confidence: float, source: str, status: str) -> None:
        if track.card_no != card_no or track.status != status:
            self.event("identified", camera=cam.camera_id, track=track.track_id, card_no=card_no,
                       confidence=confidence, source=source, status=status)
        track.card_no, track.confidence, track.source, track.status = card_no, confidence, source, status

    def _submit(self, job: Job) -> bool:
        try:
            self._jobs.put_nowait(job)
            return True
        except queue.Full:
            return False

    def read_card(self, card: np.ndarray, chain: tuple) -> dict:
        """高解像度のカード画像を OCR / LLM で読み、両方の結果を統合する。"""
        readings: dict[str, Reading] = {}
        errors: dict[str, str] = {}
        if "ocr" in chain:
            try:
                readings["ocr"] = self.ocr.read(card)
            except Exception as exc:  # 読み取り失敗でサーバは止めない
                errors["ocr"] = repr(exc)
        first = readings.get("ocr")
        unsure = not first or not first.card_no or first.confidence < self.config.accept_confidence
        if "llm" in chain and unsure and self.llm.available():
            try:
                readings["llm"] = self.llm.read(card)
            except Exception as exc:
                errors["llm"] = repr(exc)

        found = {k: r for k, r in readings.items() if r.card_no}
        out = {"card_no": None, "confidence": 0.0, "source": "", "votes": 0, "orientation": 0,
               "ms": {k: round(r.ms, 1) for k, r in readings.items()},
               "raw": {k: r.texts[:6] for k, r in readings.items()}, "errors": errors}
        if not found:
            return out
        name, best = max(found.items(), key=lambda kv: kv[1].confidence)
        out.update(card_no=best.card_no, confidence=best.confidence, source=name, votes=best.votes,
                   orientation=best.orientation)
        if len(found) == 2:
            a, b = found.values()
            if a.card_no == b.card_no:
                out.update(confidence=round(min(0.99, best.confidence + 0.2), 3), source="ocr+llm",
                           votes=a.votes + b.votes)
            else:  # 食い違いは人の確認に回す
                out.update(confidence=round(min(best.confidence, self.config.accept_confidence - 0.01), 3))
        return out

    def _status_of(self, result: dict) -> str:
        if not result["card_no"]:
            return "unknown"
        sure = result["confidence"] >= self.config.accept_confidence and result["votes"] >= 2
        return "recognized" if sure else "tentative"

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            self._busy += 1
            try:
                self._apply(job, self.read_card(job.card, job.chain))
            except Exception:
                log.exception("読み取りに失敗しました")
                self.event("error", where="reader")
            finally:
                self._busy -= 1
                self._jobs.task_done()

    def _apply(self, job: Job, result: dict) -> None:
        status = self._status_of(result)
        upright = job.card if result["orientation"] == 0 else flip180(job.card)
        self.event("read", camera=job.camera_id, track=job.track_id, card_no=result["card_no"],
                   confidence=result["confidence"], source=result["source"], status=status,
                   ms=result["ms"], raw=result["raw"], errors=result["errors"])
        if status == "recognized" and self.config.auto_enroll:
            self.gallery.add(result["card_no"], upright, confirmed=False, source=result["source"])
        cam = self.cameras.get(job.camera_id) if job.camera_id else None
        if cam is None:
            return
        with cam.lock:
            if status == "tentative":
                cam.suggestions.append((job.desc, result["card_no"], result["confidence"], result["source"]))
            track = cam.tracks.get(job.track_id) if job.track_id is not None else None
            if job.track_id is None:  # 高解像度写真: 見た目が最も近い追跡中カードへ
                scored = [(max(similarity(job.desc, t.seen_desc),
                               similarity(descriptor(flip180(job.card), 0.06), t.seen_desc)), t)
                          for t in cam.tracks.values() if t.seen_desc is not None]
                if scored:
                    score, track = max(scored, key=lambda x: x[0])
                    if score < 0.7:
                        track = None
            if track is None:
                return
            track.pending = False
            if track.status == "confirmed":
                return
            if result["card_no"]:
                if track.status == "recognized" and status != "recognized":
                    return
                if status == "tentative" and track.confidence > result["confidence"]:
                    return
                self._assign(cam, track, result["card_no"], result["confidence"], result["source"], status)
                track.desc = track.seen_desc
                track.thumb = cv2.resize(upright, (360, 504), interpolation=cv2.INTER_AREA)
            elif not track.card_no:
                track.status = "unknown"

    def wait_idle(self, timeout: float = 120.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if self._jobs.unfinished_tasks == 0:
                return True
            time.sleep(0.05)
        return False

    # ---- フレーム ----------------------------------------------------------
    def process_frame(self, camera_id: str, image: np.ndarray, jpeg: bytes, decode_ms: float = 0.0) -> dict:
        cam = self.camera(camera_id)
        with cam.lock:
            t0 = time.perf_counter()
            h, w = image.shape[:2]
            cam.seq += 1
            cam.arrivals.append(time.time())
            small = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (96, 128), interpolation=cv2.INTER_AREA)
            moved = (cam.last_small is None or cam.image_size != (w, h)
                     or float(cv2.absdiff(small, cam.last_small).mean()) > 1.5)
            reused = not moved and cam.seq % 5 != 0 and bool(cam.last_dets)
            if not reused:
                if cam.image_size != (w, h):
                    cam.detector.reset()
                cam.last_dets = cam.detector.detect(image)
                cam.last_small = small
            if moved:
                cam.last_change = time.time()
            cam.image_size = (w, h)
            t1 = time.perf_counter()
            tracks = self._track(cam, cam.last_dets, w, h)
            for track in tracks:
                self._identify_live(cam, image, track)
            t2 = time.perf_counter()

            open_tracks = [t for t in tracks if t.status in _OPEN]
            need_hires = False
            wants = [t for t in open_tracks if t.low_res and t.hits >= 3 and t.hires_tries < 2 and not t.pending]
            if wants and self._jobs.unfinished_tasks == 0 and time.time() - cam.last_hires_request > 5:
                need_hires = True
                cam.last_hires_request = time.time()
                for t in wants:
                    t.hires_tries += 1
                self.event("need_hires", camera=camera_id, cards=len(wants))

            cam.jpeg = jpeg
            timing = {"decode_ms": round(decode_ms, 1), "detect_ms": round((t1 - t0) * 1000, 1),
                      "identify_ms": round((t2 - t1) * 1000, 1),
                      "total_ms": round(decode_ms + (time.perf_counter() - t0) * 1000, 1), "reused": reused}
            cam.timings.append(timing)
            busy = moved or bool(open_tracks) or time.time() - cam.last_change < 3
            cam.result = {"camera": camera_id, "seq": cam.seq, "width": w, "height": h,
                          "cards": self._cards(cam, tracks), "timing": timing, "need_hires": need_hires,
                          "reading": self._jobs.unfinished_tasks, "server_fps": self.fps(cam),
                          "suggested_interval_ms": 100 if busy else 200}
            cam.history.append((cam.seq, jpeg, cam.result))
            return cam.result

    def process_hires(self, camera_id: str, image: np.ndarray) -> dict:
        """番号が読める解像度の写真。結果は追跡中カードへ後から反映する。"""
        cam = self.camera(camera_id)
        t0 = time.perf_counter()
        dets = CardDetector().detect(image)
        chain = self.chain()
        matched = queued = low_res = dropped = 0
        for det in dets:
            card = rectify(image, det.quad, 504)
            m = self.gallery.match(card) if "match" in chain else None
            if m and m.confidence >= 0.85:
                matched += 1
                continue
            readers = tuple(s for s in chain if s != "match")
            if not readers:
                continue
            if max(quad_size(det.quad)) < self.config.min_ocr_card_px:
                low_res += 1  # 番号が読めない解像度の写真は読み取りに回さない
            elif self._submit(Job(camera_id, None, rectify(image, det.quad, OCR_CARD_HEIGHT),
                                  descriptor(card, 0.06), readers)):
                queued += 1
            else:
                dropped += 1
        counts = {"detected": len(dets), "matched": matched, "queued": queued, "low_res": low_res,
                  "dropped": dropped}
        self.event("hires", camera=cam.camera_id, **counts, width=image.shape[1], height=image.shape[0])
        return {"camera": camera_id, **counts, "ms": round((time.perf_counter() - t0) * 1000, 1)}

    def analyze_still(self, image: np.ndarray, engine: str | None = None, enroll: bool = True) -> dict:
        """1 枚を同期で解析する (追跡状態は変えない)。"""
        if engine is not None and engine not in ENGINES:
            raise ValueError(f"engine は {ENGINES} のいずれか")
        if engine == "llm" and not self.llm.available():
            raise ValueError("LLM が利用できません (models/llm と llama-server を確認)")
        chain = _CHAINS[engine] if engine else self.chain()
        h, w = image.shape[:2]
        t0 = time.perf_counter()
        dets = CardDetector().detect(image)
        t1 = time.perf_counter()
        cards = []
        for i, det in enumerate(dets):
            start = time.perf_counter()
            card = rectify(image, det.quad, 504)
            item = {"index": i + 1, "quad": (det.quad / (w, h)).round(5).tolist(),
                    "card_no": None, "confidence": 0.0, "status": "unknown", "source": ""}
            m = self.gallery.match(card) if "match" in chain else None
            if m:
                item.update(card_no=m.card_no, confidence=m.confidence, source="gallery",
                            status="confirmed" if m.confirmed else "recognized")
            else:
                readers = tuple(s for s in chain if s != "match")
                if readers:
                    hi = rectify(image, det.quad, OCR_CARD_HEIGHT)
                    r = self.read_card(hi, readers)
                    item.update(card_no=r["card_no"], confidence=r["confidence"], source=r["source"],
                                status=self._status_of(r), raw=r["raw"], errors=r["errors"])
                    if enroll and item["status"] == "recognized" and self.config.auto_enroll:
                        self.gallery.add(r["card_no"], hi if r["orientation"] == 0 else flip180(hi),
                                         confirmed=False, source=r["source"])
            item["ms"] = round((time.perf_counter() - start) * 1000, 1)
            cards.append(item)
        return {"width": w, "height": h, "cards": cards,
                "timing": {"detect_ms": round((t1 - t0) * 1000, 1),
                           "identify_ms": round((time.perf_counter() - t1) * 1000, 1)}}

    # ---- 参照・利用者操作 ---------------------------------------------------
    @staticmethod
    def _cards(cam: Camera, tracks: list[Track]) -> list[dict]:
        return [{"index": i + 1, "track_id": t.track_id, "quad": t.quad.round(5).tolist(), "card_no": t.card_no,
                 "confidence": t.confidence, "status": t.status, "source": t.source,
                 "needs_hires": t.low_res and t.status in _OPEN}
                for i, t in enumerate(tracks)]

    def state(self, camera_id: str) -> dict:
        cam = self.cameras.get(camera_id)
        if cam is None or not cam.result:
            return {"camera": camera_id, "cards": [], "seq": 0, "reading": self._jobs.unfinished_tasks}
        with cam.lock:
            tracks = [cam.tracks[i] for i in cam.order if i in cam.tracks]
            return {**cam.result, "cards": self._cards(cam, tracks), "reading": self._jobs.unfinished_tasks,
                    "server_fps": self.fps(cam), "age_s": round(time.time() - cam.last_seen, 1)}

    def confirm(self, camera_id: str, track_id: int, card_no: str) -> dict:
        value = normalize_manual(card_no)
        if value is None:
            raise ValueError("カード番号の書式が正しくありません (例: BSnn-nnn)")
        cam = self.cameras.get(camera_id)
        if cam is None:
            raise KeyError("camera がありません")
        with cam.lock:
            track = cam.tracks.get(track_id)
            if track is None:
                raise KeyError("track がありません")
            previous = track.card_no
            if track.seen_desc is not None:  # 確定したカードの古い候補は捨てる
                for s in [s for s in cam.suggestions if similarity(s[0], track.seen_desc) >= 0.75]:
                    cam.suggestions.remove(s)
            self._assign(cam, track, value, 1.0, "user", "confirmed")
            track.desc = track.seen_desc
            enrolled = False
            if track.thumb is not None:
                enrolled = self.gallery.add(value, track.thumb, confirmed=True, source="user")
            self.event("confirmed", camera=camera_id, track=track_id, card_no=value, previous=previous)
            return {"card_no": value, "enrolled": enrolled}

    def fps(self, cam: Camera) -> float:
        now = time.time()
        recent = [t for t in cam.arrivals if now - t < 3]
        return round((len(recent) - 1) / (recent[-1] - recent[0]), 1) if len(recent) > 1 else 0.0

    def record_verdict(self, passed: bool, comment: str) -> dict:
        entry = {"t": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "pass": passed, "comment": comment[:2000],
                 "config": asdict(self.config),
                 "cards": {c: [x["card_no"] for x in self.state(c)["cards"]] for c in list(self.cameras)}}
        if self.data_dir:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with open(self.data_dir / "verdicts.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.event("verdict", passed=passed, comment=entry["comment"])
        return entry

    def verdicts(self) -> list[dict]:
        path = self.data_dir / "verdicts.jsonl" if self.data_dir else None
        if not path or not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def timing_stats(self, cam: Camera) -> dict:
        items = list(cam.timings)
        return {k: _stats([t[k] for t in items]) for k in ("decode_ms", "detect_ms", "identify_ms", "total_ms")}

    def close(self) -> None:
        try:
            while True:
                self._jobs.get_nowait()
                self._jobs.task_done()
        except queue.Empty:
            pass
        self._jobs.put(None)
        self._worker.join(timeout=30)
        self.llm.close()
