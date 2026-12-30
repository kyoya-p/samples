# 🤖 AI生成 (Claude Opus 5.6): 認識エンジン (検出 -> 追跡 -> 非同期識別 -> 結果統合)
from __future__ import annotations

import io
import json
import threading
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import psutil
from PIL import Image

from . import __version__, diag, occlude, overlay
from .catalog import (CARD_H, CARD_W, THUMB_H, THUMB_W, Catalog, card_corners, identify_by_title_readings, similarity)
from .detect import DEFAULTS, Detector, crop_quad, order_quad, quad_dims, quad_iou
from .llm import LlmReader
# 🤖 AI 修正 (2026-12-29): UNK を追加
from .tracker import (CONFIRMED, IDENTIFIED, PENDING, TENTATIVE, UNK, UNKNOWN, VERIFIED, Track, Tracker, look_of, reading_order)

TARGETS = {"fps": 10.0, "infer_ms": 100.0}
MAX_PIXELS = 60_000_000
PARAMS = {
    "min_hits": 2, "keep_s": 1.2, "occluded_keep_s": 12.0, "swap_corr": 0.45, "swap_frames": 3,
    "min_inliers": 12, "min_sim": 0.64, "sure_sim": 0.75,
    "retry_s": [0.4, 0.8, 1.5, 3, 6, 10], "still_interval_s": 4.0, "still_max": 8,
    "auto_learn": True, "learn_conf": 0.55, "ocr_sure": 0.8,
    "title_min_px": 240, "still_sim": 0.55,        # 🤖 AI 追記 (2026-12-28): 題名 OCR の下限カード高さ / 静止画と映像の同一カード判定
    "target_fps": 12.0, "match_px": 360, "low_mem_mb": 400, "llm_idle_s": 300,
    "queue_ms": 80,                                # 🤖 AI 追記 (2026-12-29): 処理中に届いたフレームを待たせる上限
    "shot_wait_s": 15.0,                           # 🤖 AI 追記 (2026-12-29): PC のスチル撮影で端末の静止画を待つ上限。超えたら押下時の映像フレームで代用
}


class Stale(Exception):
    """訂正画面を開いた後に、対象のカードが無くなった・差し替わった。"""


class BadImage(ValueError):
    pass


def _blank() -> dict:
    return {"no": None, "name": "", "conf": 0.0, "status": UNKNOWN, "sources": [], "stages": [], "ms": 0.0}


# 🤖 AI 修正 (2026-12-30): Fable server.py 参考 — max_long 指定時は JPEG 展開段階で IMREAD_REDUCED_COLOR_2/4 縮小し CPU/メモリを節約
def decode(data: bytes, max_long: int = 0) -> np.ndarray:
    try:
        with Image.open(io.BytesIO(data)) as im:           # ヘッダだけ読んで巨大画像を拒否
            if im.format not in ("JPEG", "PNG", "WEBP"):
                raise BadImage("JPEG/PNG/WebP のみ対応")
            if im.width * im.height > MAX_PIXELS or min(im.size) < 32:
                raise BadImage(f"画像サイズ {im.width}x{im.height} は対象外")
            fmt, long_s = im.format, max(im.width, im.height)
    except BadImage:
        raise
    except Exception as e:  # noqa: BLE001
        raise BadImage("画像として読めない") from e
    flag = cv2.IMREAD_COLOR
    if fmt == "JPEG" and max_long > 0:
        if long_s >= max_long * 4:
            flag = cv2.IMREAD_REDUCED_COLOR_4
        elif long_s >= max_long * 2:
            flag = cv2.IMREAD_REDUCED_COLOR_2
    img = cv2.imdecode(np.frombuffer(data, np.uint8), flag)
    if img is None:
        raise BadImage("デコード失敗")
    if max_long > 0 and max(img.shape[:2]) > max_long * 1.05:
        s = max_long / float(max(img.shape[:2]))
        img = cv2.resize(img, (max(1, round(img.shape[1] * s)), max(1, round(img.shape[0] * s))), interpolation=cv2.INTER_AREA)
    return img


# 🤖 AI 追記 (2026-12-29)
class Shot:
    """PC 画面の「スチル撮影」1回分。端末の静止画と、届かない時の代用 (押下時の映像フレーム) のうち、先に確保した方だけを結果にする。"""

    def __init__(self, sid: int, frame: np.ndarray):
        self.id, self.frame, self.at = sid, frame, time.time()
        self.lock = threading.Lock()
        self.sent = False                         # 端末へ撮影を指示済み
        self.source = ""                          # still: 端末の静止画 / frame: 押下時の映像フレーム
        self.claimed, self.done = threading.Event(), threading.Event()
        self.res: dict | None = None
        self.jpg = b""

    def claim(self, source: str) -> bool:
        with self.lock:
            if self.source:
                return False
            self.source = source
            self.claimed.set()
            return True


class Camera:
    def __init__(self, cid: str, eng: "Engine"):
        self.id = cid
        self.lock = threading.Lock()              # フレーム処理は1台につき1枚ずつ (溜めずに捨てる)
        self.det = Detector(eng.det_params)
        self.trk = Tracker(eng.params)
        self.frame: np.ndarray | None = None
        self.frame_id = 0
        self.cards: list[dict] = []
        self.ts = 0.0
        self.arrivals: list[float] = []
        self.done: list[float] = []
        self.telemetry: dict = {}
        self.command: dict = {}
        self.last_still = 0.0
        self.still_ok = False
        self.still_for: frozenset = frozenset()
        self.still_n = 0
        # 🤖 AI 追記 (2026-12-28): 不合格・未解決時の診断情報採取用に最新12MP静止画と解析結果を保持
        self.still_img: np.ndarray | None = None
        self.still_res: dict | None = None
        self.still_ts = 0.0
        self.last_auto_snap = 0.0
        self.cond = threading.Condition()
        self.decisions: dict[int, dict] = {}      # track id -> 直近の識別の内訳
        # 🤖 AI 追記 (2026-12-29): 直近のスチル撮影。映像の結果とは別に保持し、ライブで上書きしない
        self.shot: Shot | None = None
        self.shot_lock = threading.Lock()
        self.shot_seq = 0
        self.waiter = threading.Lock()            # 🤖 AI 追記 (2026-12-29): 処理待ちのフレームは1枚まで
        # 🤖 AI 追記 (2026-12-30): Fable server.py 参考 — スチル優先フラグ・ライブ連続 UNK カウンタ・P2 遮蔽再探索状態
        self.still_busy = False
        self.unk_run = 0
        self.layout_sig = None
        self.last_occ_search = 0.0
        self.occ_inflight = False

    @staticmethod
    def _fps(ts: list[float], now: float) -> float:
        ts[:] = [t for t in ts if now - t < 5.0]
        return round((len(ts) - 1) / (ts[-1] - ts[0]), 1) if len(ts) > 2 and ts[-1] > ts[0] else 0.0


class Engine:
    def __init__(self, root: Path, catalog: Catalog | None = None, persist=True):
        import os
        cv2.setNumThreads(min(4, max(2, (os.cpu_count() or 4) - 2)))
        self.root = root
        self.persist = persist
        self.cfg = json.loads((root / "config" / "models.json").read_text("utf-8"))
        self.params = dict(PARAMS)
        self.det_params = dict(DEFAULTS)
        self.metrics = diag.Metrics()
        self.log = diag.EventLog(root / "data" / "logs" / "events.jsonl")
        self.catalog = catalog or Catalog(root / "data" / "catalog").load()
        # 🤖 AI 追記 (2026-12-28): 名称が空・誤読のまま学習済みのカードを公式名で直してから使う
        fixed = self.catalog.repair_names(persist)
        self.catalog.warmup()
        self.cams: dict[str, Camera] = {}
        self.cams_lock = threading.Lock()
        # 物理コアが少ないPCでは並列化すると1枚あたりが遅くなるため、識別は1枚ずつ。LLM は別枠で待たせる
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="identify")
        self.llm_pool = ThreadPoolExecutor(1, thread_name_prefix="llm")
        self.gate = threading.Lock()
        self._ocr = None
        self._ocr_lock = threading.Lock()
        self._llm: LlmReader | None = None
        self._llm_name = None
        self._llm_lock = threading.Lock()
        self.profile = self._profile(self.cfg["default"])
        self.stopping = threading.Event()
        self.started = time.time()
        self.low_memory = False
        threading.Thread(target=self._guard, daemon=True, name="guard").start()
        self.log("info", "engine_start", version=__version__, catalog=len(self.catalog), profile=self.profile["id"], names_fixed=fixed)

    # ---- モデル構成 ----
    def _profile(self, pid: str) -> dict:
        for p in self.cfg["profiles"]:
            if p["id"] == pid:
                return p
        raise KeyError(pid)

    def set_profile(self, pid: str):
        p = self._profile(pid)
        old, self.profile = self.profile, p
        if p.get("llm") != old.get("llm"):
            with self._llm_lock:
                if self._llm:
                    self._llm.stop("profile_change")
                self._llm = None
        for c in list(self.cams.values()):         # 新しいモデルで識別し直す
            with c.lock:
                for t in c.trk.tracks:
                    if t.status != CONFIRMED:
                        t.status, t.no, t.name, t.conf, t.sources, t.look = PENDING, None, "", 0.0, [], None
                        t.attempts, t.next_try, t.gen, t.inflight = 0, 0.0, t.gen + 1, False
        self.log("info", "profile", id=pid)

    def models(self) -> dict:
        out = []
        for p in self.cfg["profiles"]:
            ok, why = True, "ok"
            if "llm" in p["stages"]:
                ok, why = LlmReader(self.root, self.cfg["llm"][p["llm"]], self.log).available()
            out.append({**p, "available": ok, "note": why, "active": p["id"] == self.profile["id"]})
        return {"active": self.profile["id"], "profiles": out}

    def ocr(self):
        with self._ocr_lock:
            if self._ocr is None:
                from .ocr import OcrReader
                t = time.time()
                self._ocr = OcrReader(self.cfg["ocr"])
                self._ocr._run(np.zeros((48, 320, 3), np.uint8), False)
                self.log("info", "ocr_loaded", seconds=round(time.time() - t, 1))
            return self._ocr

    def llm(self, name: str) -> LlmReader:
        with self._llm_lock:
            if self._llm is None or self._llm_name != name:
                if self._llm:
                    self._llm.stop("switch")
                self._llm, self._llm_name = LlmReader(self.root, self.cfg["llm"][name], self.log), name
            return self._llm

    # 🤖 AI 追記 (2026-12-28): どの段で No が決まっても、カード名の決定と保存は必ずここを通す
    def _name(self, no: str, img: np.ndarray, quads: list) -> str:
        """公式名 -> 学習済みの名称 -> 題名の OCR の順。OCR で得た名称は次回以降のため保存する。quads: 向きの候補"""
        name = self.catalog.name_of(no)
        if name or quad_dims(quads[0])[1] < self.params["title_min_px"]:
            return name
        try:
            name = max(self.ocr().read_title_scored(img, np.float32(q)) for q in quads)[2]
        except Exception as e:  # noqa: BLE001
            self.log("warn", "title_error", no=no, error=f"{type(e).__name__}: {e}")
        if name and self.catalog.set_name(no, name, self.persist):
            self.log("info", "named", no=no, name=name, by="ocr")
        return name

    def _sync_names(self, cam: Camera):
        """識別後に判明した名称を、表示中のカードへ反映する (cam.lock 内で呼ぶ)。"""
        for t in cam.trk.tracks:
            if t.no and not t.name:
                t.name = self.catalog.name_of(t.no)

    def _name_later(self, cam: Camera, no: str, img, quad):
        """訂正の応答を待たせないよう、名称の OCR は識別用スレッドで行う。"""
        with self.gate:
            self._name(no, img, [quad, np.roll(quad, 2, 0)])
        with cam.lock:
            self._sync_names(cam)
            cam.cards = [t.public() for t in cam.trk.visible()]

    # ---- 1枚のカードの識別 ----
    def identify(self, img: np.ndarray, quad: np.ndarray, profile: dict, stages: list | None = None) -> dict:
        """戻り値: no/name/conf/status/sources/stages(各段の内訳)。"""
        stages = profile["stages"] if stages is None else stages
        fast = [s for s in stages if s != "llm"]
        with self.gate:
            res, exact, match = self._fast(img, quad, fast) if fast else (_blank(), None, None)
        if "llm" in stages and not res["no"]:
            t = time.perf_counter()
            r = self.llm(profile["llm"]).read_card(img, quad, False, self.catalog.set_codes)
            res["stages"].append({"stage": "llm", "model": profile["llm"], **r})
            if r["no"]:
                # 🤖 AI 修正 (2026-12-28): カード名は _name で決定・保存 (LLM は上下の向きを返さないため両方向を比べる)
                res.update(no=r["no"], name=self._name(r["no"], img, [quad, np.roll(quad, 2, 0)]), conf=r["conf"], status=TENTATIVE, sources=["llm"])
            self.metrics.add("llm", (time.perf_counter() - t) * 1e3)
            res["ms"] = round(res["ms"] + (time.perf_counter() - t) * 1e3, 1)
        if fast:
            self.metrics.add("identify", res["ms"])
        if exact is not None and match:
            res["exact"] = [[round(float(x), 1), round(float(y), 1)] for x, y in exact]
        return res

    def _fast(self, img, quad, stages):
        t0 = time.perf_counter()
        res = _blank()
        sc = self.catalog.set_codes
        exact = None                                 # カードの正確な四隅 (特徴照合で得られる)
        match = None
        for st in stages:
            t = time.perf_counter()
            if st == "visual":
                qw, qh = quad_dims(quad)
                h = int(self.params["match_px"])
                crop, M = crop_quad(img, quad, max(int(h * qw / max(qh, 1)), 120), h, 0.03)
                match, info = self.catalog.match(crop, min_inliers=self.params["min_inliers"], min_sim=self.params["min_sim"], full_img=img, crop_M=M)
                if match:
                    exact = cv2.perspectiveTransform(card_corners(match.H).reshape(-1, 1, 2).astype(np.float64),
                                                     np.linalg.inv(M)).reshape(4, 2).astype(np.float32)
                    # 🤖 AI 修正 (2026-12-28): 名称が空のまま学習されたカードは、照合で当たった時に名称を補完する
                    res.update(no=match.no, name=match.name or self._name(match.no, img, [exact, np.roll(exact, 2, 0)]),
                               conf=match.score, status=IDENTIFIED, sources=["visual"])
                    if match.similarity < self.params["sure_sim"]:
                        res["weak"] = True
                res["stages"].append({"stage": "visual", **info, "no": match.no if match else None,
                                      "ms": round((time.perf_counter() - t) * 1e3, 1)})
            elif st == "ocr":
                if match is not None and match.similarity >= self.params["sure_sim"] and match.inliers >= 20:
                    continue
                o = self.ocr()
                r = o.read_region(img, exact, sc, expect=match.no if match else None) if exact is not None else o.read_card(img, quad, sc)
                # 🤖 AI 追記 (2026-12-29): 公式辞書に存在する収録弾の未定義番号(例: チラシ誤読 SD37-897)を除外
                if r.get("no") and not match and self.catalog.official:
                    pref = r["no"].split("-", 1)[0]
                    if pref in self.catalog.official_sets and r["no"] not in self.catalog.official:
                        r["rejected_no"] = r["no"]
                        r["no"], r["conf"] = None, 0.0
                res["stages"].append({"stage": "ocr", **r})
                if r["no"]:
                    if match and r["no"] == match.no:
                        res["status"] = VERIFIED; res["sources"] = ["visual", "ocr"]
                        res["conf"] = min(1.0, max(res["conf"], r["conf"]) + 0.05)
                    elif match:
                        res["ocr_mismatch"] = r["no"]          # 絵柄を優先し、食い違いを診断に残す
                    else:
                        exact = np.roll(quad, 2, 0) if r.get("flip") else quad
                        res.update(no=r["no"], name=self._name(r["no"], img, [exact]), conf=r["conf"],
                                   status=IDENTIFIED if r["conf"] >= self.params["ocr_sure"] else TENTATIVE, sources=["ocr"])
                # 🤖 AI 追記 (2026-12-30): Fable 参考 — 特徴照合・番号OCRともに未解決ならカード名OCRで公式14,691件辞書と照合
                elif not match and self.catalog.official and quad_dims(quad)[1] >= self.params["title_min_px"]:
                    tn = time.perf_counter()
                    try:
                        cands = o.read_title_candidates(img, quad) if hasattr(o, "read_title_candidates") else []
                    except Exception:  # noqa: BLE001
                        cands = []
                    hit = identify_by_title_readings(self.catalog, cands) if cands else None
                    nms = round((time.perf_counter() - tn) * 1e3, 1)
                    res["stages"].append({"stage": "ocr_name", "no": hit["no"] if hit else None,
                                          "conf": hit["conf"] if hit else 0.0,
                                          "text": hit["text"] if hit else "", "cands": len(cands), "ms": nms})
                    if hit:
                        exact = np.roll(quad, 2, 0) if hit["flip"] else quad
                        res.update(no=hit["no"], name=hit["name"], conf=hit["conf"],
                                   status=IDENTIFIED if hit["conf"] >= 0.80 else TENTATIVE, sources=["ocr_name"])
            self.metrics.add(st, (time.perf_counter() - t) * 1e3)
        res["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
        return res, exact, match

    # ---- 静止画 (同期) ----
    # 🤖 AI 修正 (2026-12-29): shot (PC 画面のスチル要求) + チラシ・複雑背景向けタイルSIFT補完を追加
    def recognize(self, img: np.ndarray, profile_id: str | None = None, camera: str | None = None, shot: Shot | None = None) -> dict:
        prof = self._profile(profile_id) if profile_id else self.profile
        t0 = time.perf_counter()
        det = Detector(self.det_params)
        dets = reading_order(det.detect(img), lambda d: d.quad)
        t1 = time.perf_counter()
        rs = [self._safe_identify(img, d.quad, prof) for d in dets]
        for d, r in zip(dets, rs):
            if r.get("exact") is not None and quad_iou(d.quad, np.float32(r["exact"])) < 0.85:
                d.quad = order_quad(np.float32(r["exact"]))
        # 🤖 AI 修正 (2026-12-30): P0+P1 重なり・複雑背景補完 (locate_in_scene + 局所近傍再探索 + OCR検算 + 未説明帯UNK)
        dets, rs, loc_diag = occlude.rescue_still(self, img, dets, rs, prof, det.last)
        t2 = time.perf_counter()
        cards = []
        for i, (d, r) in enumerate(zip(dets, rs), 1):
            # 🤖 AI 修正 (2026-12-29/30): cardNo・occluded を追加
            cards.append({"slot": i, "cardNo": r["no"] or UNK, "no": r["no"], "name": r["name"], "status": r["status"], "conf": round(r["conf"], 3),
                          "sources": r["sources"], "ms": r["ms"], "card_px": round(quad_dims(d.quad)[1]), "clipped": d.clipped,
                          "quad": [[round(float(x), 1), round(float(y), 1)] for x, y in d.quad],
                          **({"occluded": True} if r.get("occluded") else {}),
                          **({"ocr_mismatch": r["ocr_mismatch"]} if "ocr_mismatch" in r else {}), "stages": r["stages"]})
        self.metrics.add("still_detect", (t1 - t0) * 1e3)
        self.metrics.add("still_total", (t2 - t0) * 1e3)
        out = {"profile": prof["id"], "size": [img.shape[1], img.shape[0]], "count": len(cards), "cards": cards,
               **({"locate_diag": loc_diag} if loc_diag else {}),
               "ms": {"detect": round((t1 - t0) * 1e3, 1), "identify_wall": round((t2 - t1) * 1e3, 1),
                      "identify_per_card": round(float(np.mean([r["ms"] for r in rs])), 1) if rs else 0.0,
                      "total": round((t2 - t0) * 1e3, 1)}}
        if shot:                                      # 🤖 AI 追記 (2026-12-29): 待っている PC 画面へ先に渡す (後続の診断保存を待たせない)
            shot.res, shot.jpg = out, cv2.imencode(".jpg", overlay.draw(img, cards, 1920), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
            shot.done.set()
        if camera:
            self._after_still(camera, img, dets, rs, out)
        return out

    # 🤖 AI 追記 (2026-12-29): PC 画面のスチル撮影
    def shoot(self, cid: str) -> Shot:
        """端末に高解像度静止画を撮らせ、認識が終わるまで待って返す。端末が応じない時は押下時の映像フレームを使う。"""
        cam = self.cams.get(cid)
        if not cam or cam.frame is None:
            raise KeyError("カメラ映像")
        with cam.shot_lock:                          # 連打・複数画面からの要求は、撮影中の1回にまとめる
            s, mine = cam.shot, False
            if s is None or s.done.is_set():
                cam.shot_seq += 1
                s, mine = Shot(cam.shot_seq, cam.frame), True
                cam.shot = s
        if mine:
            if cam.still_ok and time.time() - cam.ts < 5:
                s.claimed.wait(self.params["shot_wait_s"])
            if s.claim("frame"):
                try:
                    self.recognize(s.frame, shot=s)
                finally:
                    s.done.set()
        s.done.wait(180)                             # LLM 構成では1枚に数十秒かかる
        if s.res is None:
            raise RuntimeError("スチルの認識に失敗")
        if mine:
            s.frame = None
            self.log("info", "shot", camera=cid, id=s.id, source=s.source, cards=s.res["count"], wait_ms=round((time.time() - s.at) * 1e3))
        return s

    def claim_shot(self, cid: str, sid: str | None) -> Shot | None:
        """届いた静止画が、PC 画面の要求したものなら Shot を返す。sid: 端末が付けた番号 (自動・端末側の撮影は "0"、旧版の端末は無し)"""
        s = self.cam(cid).shot
        if s is None or s.done.is_set() or not (sid == str(s.id) or (sid is None and s.sent)):
            return None
        return s if s.claim("still") else None

    # 🤖 AI 追記 (2026-12-29): スマホ側の「スチル」ボタン押下時にも最新 Shot を生成して PC Web 画面へ連動表示する
    def new_manual_shot(self, cid: str, img: np.ndarray) -> Shot:
        cam = self.cam(cid)
        with cam.shot_lock:
            cam.shot_seq += 1
            s = Shot(cam.shot_seq, img)
            s.claim("phone_still")
            cam.shot = s
        return s

    def _safe_identify(self, img, quad, prof, stages=None):
        try:
            return self.identify(img, quad, prof, stages)
        except Exception as e:  # noqa: BLE001
            self.log("error", "identify_error", error=f"{type(e).__name__}: {e}")
            return {**_blank(), "stages": [{"stage": "error", "reason": str(e)}]}

    def _after_still(self, cid: str, img, dets, rs, still_res: dict | None = None):
        """高解像度静止画の結果を映像側の追跡へ反映する。"""
        cam = self.cam(cid)
        now = time.time()
        cam.last_still = now
        # 🤖 AI 追記 (2026-12-28): 最新の高解像度静止画と解析内訳を保持し、未検出/未認識時は自動で診断スナップショットを採取
        with cam.lock:
            cam.still_img = img.copy()
            cam.still_res = still_res
            cam.still_ts = now
        # 🤖 AI 修正 (2026-12-28): 0枚検出時は静止画リトライ回数を消費しない
        if not dets:
            cam.still_n = max(0, cam.still_n - 1)
            if self.persist and now - cam.last_auto_snap >= 10.0:
                cam.last_auto_snap = now
                try:
                    self.snapshot(cid, "auto_still_zero_det")
                except Exception:  # noqa: BLE001
                    pass
            return
        for d, r in zip(dets, rs):
            # 🤖 AI 修正 (2026-12-29/30): 公式収録弾の未定義番号除外 + P0.4 縦横比 1.40 付近かつ非遮蔽枠のみ自動学習
            pref = r["no"].split("-", 1)[0] if r["no"] and "-" in r["no"] else ""
            in_official = (pref not in self.catalog.official_sets) or (r["no"] in self.catalog.official)
            qw, qh = quad_dims(d.quad)
            asp_ok = 1.22 <= (qh / max(qw, 1.0)) <= 1.62
            if r["no"] and in_official and asp_ok and not r.get("occluded") and "visual" not in r["sources"] and r["conf"] >= self.params["learn_conf"] and self.params["auto_learn"]:
                flip = next((s.get("flip") for s in r["stages"] if s.get("no") == r["no"]), False)
                self._learn(r["no"], r["name"], img, np.roll(d.quad, 2, 0) if flip else d.quad, "auto")
        # 🤖 AI 修正 (2026-12-28/30): 見た目対応付け + P2.3 静止画だけで見つかった下側カードをライブ追跡へ追加
        with cam.lock:
            paired = self._pair_still(cam, img, dets)
            for i, t in paired:
                r = rs[i]
                if r["no"] and t.status in (PENDING, UNKNOWN, TENTATIVE):
                    t.no, t.name, t.status, t.sources = r["no"], r["name"], r["status"], list(r["sources"])
                    t.conf = max(t.conf, r["conf"])
                    s = min(1.0, 320 / max(cam.frame.shape[:2]))      # 差し替えを検知できるよう、今の見た目を控える
                    t.look, t.look_bad = look_of(cv2.resize(cam.frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), t.quad * s), 0
            occlude.inject_still_occluded_tracks(cam, img, dets, rs, {i for i, _ in paired}, self.params["min_hits"])
            seen = {r["no"]: r for r in rs if r["status"] == VERIFIED}
            for t in cam.trk.tracks:
                if t.no in seen and t.status in (TENTATIVE, IDENTIFIED):
                    t.status, t.sources, t.conf = VERIFIED, ["visual", "ocr"], max(t.conf, seen[t.no]["conf"])
                if t.status == UNKNOWN:
                    t.next_try = 0.0
            self._sync_names(cam)
            cam.cards = [t.public() for t in cam.trk.visible()]
        with cam.cond:
            cam.cond.notify_all()
        # 🤖 AI 追記 (2026-12-28): 静止画で未認識カードが残った場合も自動で診断スナップショットを採取(10秒間隔上限)
        if self.persist and any(not r["no"] for r in rs) and now - cam.last_auto_snap >= 10.0:
            cam.last_auto_snap = now
            try:
                self.snapshot(cid, "auto_still_unresolved")
            except Exception:  # noqa: BLE001
                pass

    # 🤖 AI 追記 (2026-12-28)
    def _pair_still(self, cam: Camera, img, dets) -> list:
        """静止画の検出番号と映像の追跡カードを、縮小絵柄の類似度で1対1に対応付ける (cam.lock 内で呼ぶ)。"""
        if cam.frame is None:
            return []

        def thumb(im, quad):
            return cv2.resize(crop_quad(im, order_quad(quad), THUMB_W * 5, THUMB_H * 5)[0], (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
        live = [(t, thumb(cam.frame, t.quad)) for t in cam.trk.visible()]
        cand = []
        for i, d in enumerate(dets):
            a = thumb(img, d.quad); b = cv2.rotate(a, cv2.ROTATE_180)
            cand += [(max(similarity(a, x), similarity(b, x)), i, k) for k, (_, x) in enumerate(live)]
        out, used_i, used_k = [], set(), set()
        for v, i, k in sorted(cand, reverse=True):
            if v >= self.params["still_sim"] and i not in used_i and k not in used_k:
                used_i.add(i); used_k.add(k); out.append((i, live[k][0]))
        return out

    def _learn(self, no, name, img, quad, by):
        crop, _ = crop_quad(img, quad, CARD_W * 2, CARD_H * 2)
        n = self.catalog.learn(no, name, crop, persist=self.persist, human=by == "human")
        self.catalog.warmup()
        self.log("info", "learned", no=no, features=n, by=by)
        return n

    # ---- 映像 ----
    def cam(self, cid: str) -> Camera:
        with self.cams_lock:
            if cid not in self.cams:
                if len(self.cams) >= 8:            # 古い端末から外してメモリ増加を防ぐ
                    self.cams.pop(min(self.cams, key=lambda k: self.cams[k].ts))
                self.cams[cid] = Camera(cid, self)
                self.log("info", "camera_connected", camera=cid)
            return self.cams[cid]

    def submit_frame(self, cid: str, data: bytes) -> dict:
        now = time.time()
        cam = self.cam(cid)
        cam.arrivals.append(now)
        # 🤖 AI 追記 (2026-12-30): Fable FrameWorker 参考 — スチル処理中はライブを即間引きしてスチル完了を優先
        if cam.still_busy:
            self.metrics.inc("frames_dropped")
            return {**self._reply(cam), "dropped": True}
        # 🤖 AI 修正 (2026-12-29): 端末の並行送信で続けて届いた1枚だけは、処理中のフレームが終わるのを短時間待つ (2枚目以降は従来どおり破棄)
        got = cam.lock.acquire(blocking=False)
        if not got and cam.waiter.acquire(blocking=False):
            try:
                got = cam.lock.acquire(timeout=self.params["queue_ms"] / 1000)
            finally:
                cam.waiter.release()
        if not got:
            self.metrics.inc("frames_dropped")
            return {**self._reply(cam), "dropped": True}
        t0 = time.perf_counter()
        try:
            # 🤖 AI 修正 (2026-12-30): ライブ映像は展開時に長辺 1280px へ縮小して低遅延・省メモリ化
            img = decode(data, max_long=1280)
            t1 = time.perf_counter(); self.metrics.add("decode", (t1 - t0) * 1e3)
            dets = cam.det.detect(img)
            t2 = time.perf_counter(); self.metrics.add("detect", (t2 - t1) * 1e3)
            s = min(1.0, 320 / max(img.shape[:2]))
            small = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img
            tracks = cam.trk.update(dets, small, s, now, lambda t, c: self.log("info", "card_swapped", camera=cid, slot=t.slot, was=t.no, corr=round(c, 2)))
            cam.frame, cam.ts = img, now
            cam.frame_id += 1
            for t in tracks:
                if t.status in (PENDING, UNKNOWN) and not t.inflight and now >= t.next_try:
                    t.inflight = True
                    prof = self.profile
                    fast = [x for x in prof["stages"] if x != "llm"]
                    (self.pool if fast else self.llm_pool).submit(
                        self._identify_track, cam, t, t.gen, img, t.quad.copy(), small, s, prof, fast or ["llm"])
            # 🤖 AI 追記 (2026-12-30): P2.2 全枠の初回識別が落ち着いた配置変化時のみ識別スレッドで局所近傍再探索を非同期実行
            id_tracks = [t for t in tracks if t.no]
            lsig = (len(dets), tuple((t.id, t.no, round(float(t.quad[:, 0].mean()) / 24), round(float(t.quad[:, 1].mean()) / 24)) for t in id_tracks))
            if ("visual" in self.profile["stages"] and id_tracks and not any(t.status == PENDING for t in tracks)
                    and lsig != cam.layout_sig and not cam.occ_inflight and now - cam.last_occ_search >= 1.5):
                cam.layout_sig, cam.last_occ_search, cam.occ_inflight = lsig, now, True
                snap_conf = [(t.quad.copy(), t.no or "") for t in tracks]
                self.pool.submit(self._live_occlude_search, cam, img, small, s, snap_conf)
            self._sync_names(cam)                      # 🤖 AI 追記 (2026-12-28): 後から判明した名称を毎フレーム反映
            cam.cards = [t.public() for t in tracks]
            # 🤖 AI 追記 (2026-12-30): Fable Hub 参考 — ライブで連続 UNK が続いた場合も自動スナップショット採取(60秒間隔上限)
            if any(t.status == UNKNOWN for t in tracks):
                cam.unk_run += 1
            else:
                cam.unk_run = 0
            want_live_snap = self.persist and cam.unk_run >= 20 and now - cam.last_auto_snap >= 60.0
            if want_live_snap:
                cam.last_auto_snap = now
                cam.unk_run = 0
            self.metrics.add("track", (time.perf_counter() - t2) * 1e3)
            self.metrics.add("frame_total", (time.perf_counter() - t0) * 1e3)
            cam.done.append(now)
        except BadImage as e:
            self.log("warn", "bad_frame", camera=cid, error=str(e))
            raise
        finally:
            cam.lock.release()
        if want_live_snap:
            try:
                self.snapshot(cid, "auto_live_unk")
            except Exception:  # noqa: BLE001
                pass
        with cam.cond:
            cam.cond.notify_all()
        return self._reply(cam)

    def _identify_track(self, cam: Camera, t: Track, gen: int, img, quad, small, s, prof, stages):
        if t.gen != gen or self.stopping.is_set():
            return
        r = self._safe_identify(img, quad, prof, stages)
        with cam.lock:
            if t.gen != gen:                         # 識別中にカードが差し替わった / モデルが変わった
                return
            if not r["no"] and "llm" in prof["stages"] and stages != ["llm"]:
                t.status = UNKNOWN                    # 速い段で決まらない分だけ LLM の待ち行列へ
                cam.decisions[t.id] = {"at": time.time(), "attempt": t.attempts, "queued": "llm", **r}
                self.llm_pool.submit(self._identify_track, cam, t, gen, img, quad, small, s, prof, ["llm"])
                return
            t.inflight = False
            t.attempts += 1
            cam.decisions[t.id] = {"at": time.time(), "attempt": t.attempts, "card_px": round(quad_dims(quad)[1]), **r}
            for k in list(cam.decisions)[:-24]:
                cam.decisions.pop(k)
            if t.no and not r["no"]:                 # 🤖 AI 追記 (2026-12-28): 識別中に静止画で決まった No・名称を「不明」で消さない
                return
            if r["no"]:
                t.history.append(r["no"])
                top, n = Counter(t.history).most_common(1)[0]
                if r.get("weak") and n < 2:          # 確度が低い時は2回一致するまで保留
                    t.next_try = time.time() + 0.2
                    return
                if top == r["no"]:
                    t.no, t.name, t.conf, t.status, t.sources = r["no"], r["name"], r["conf"], r["status"], r["sources"]
                    t.look, t.look_bad = look_of(small, quad * s), 0
                    self.log("info", "identified", camera=cam.id, slot=t.slot, no=t.no, name=t.name, conf=round(t.conf, 2), sources=t.sources, ms=r["ms"])
                    return
            t.status = UNKNOWN
            back = self.params["retry_s"]
            t.next_try = time.time() + back[min(t.attempts - 1, len(back) - 1)]

    def _live_occlude_search(self, cam: Camera, img: np.ndarray, small: np.ndarray, s: float, confirmed: list):
        """🤖 AI 追記 (2026-12-30): P2.2 ライブ映像の配置変化時に非同期で上側カード周辺の下側カードを探索。"""
        try:
            if self.stopping.is_set():
                return
            with self.gate:
                hits, _ = occlude.search_neighbors(self.catalog, img, confirmed, max_rounds=1, n_patch=900, min_sim=self.params["min_sim"])
            if not hits:
                return
            now = time.time()
            with cam.lock:
                added = 0
                for q, m, _meta in hits:
                    if any(quad_iou(t.quad, q) >= 0.45 for t in cam.trk.tracks):
                        continue
                    if not any(t.no and 0.05 <= quad_iou(t.quad, q) < 0.72 for t in cam.trk.tracks):
                        continue
                    cam.trk.seq += 1
                    cam.trk.tracks.append(Track(
                        cam.trk.seq, q.astype(np.float32), now, now, hits=self.params["min_hits"],
                        status=TENTATIVE, no=m.no, name=m.name or self.catalog.name_of(m.no), conf=m.score,
                        sources=["visual"], look=look_of(small, q * s), occluded=True, occluded_since=now,
                    ))
                    added += 1
                if added:
                    cam.trk._slots()
                    cam.cards = [t.public() for t in cam.trk.visible()]
            if added:
                with cam.cond:
                    cam.cond.notify_all()
        except Exception as e:  # noqa: BLE001
            self.log("warn", "live_occlude_error", camera=cam.id, error=f"{type(e).__name__}: {e}")
        finally:
            cam.occ_inflight = False

    def _reply(self, cam: Camera) -> dict:
        """カメラ端末への応答。結果に加えて送信間隔と静止画要求を伝える。"""
        now = time.time()
        fps = self.params["target_fps"]
        t = cam.telemetry
        why = None
        if (t.get("thermal") or 0) >= 3:
            fps, why = min(fps, 3.0), "thermal"
        elif t.get("battery") is not None and t["battery"] <= 15 and not t.get("charging"):
            fps, why = min(fps, 5.0), "battery"
        elif self.low_memory:
            fps, why = min(fps, 5.0), "low_memory"
        # 🤖 AI 修正 (2026-12-28): No は決まったが名称が無いカードも、題名を読むため静止画を要求する
        nameless = any(c["no"] and not c["name"] for c in cam.cards)
        need = frozenset(c["track"] for c in cam.cards if c["status"] in (UNKNOWN, TENTATIVE, IDENTIFIED) or (c["no"] and not c["name"]))
        if need - cam.still_for:                      # 新しいカードが加わったら数え直す
            cam.still_for, cam.still_n = need, 0
        # 🤖 AI 修正 (2026-12-28): ocr または llm 段を含む構成で UNKNOWN 時に高解像度静止画を自動要求
        can_still = nameless or ("ocr" in self.profile["stages"]) or ("llm" in self.profile["stages"])
        # 🤖 AI 修正 (2026-12-29): PC 画面のスチル要求を1度だけ伝える (shot = 番号)。その間は自動撮影を重ねない
        shot = cam.shot if cam.shot and not cam.shot.claimed.is_set() else None
        ask = shot.id if shot and not shot.sent else None
        if ask:
            shot.sent, cam.last_still = True, now
        still = bool(need and not shot and cam.still_ok and can_still and cam.still_n < self.params["still_max"]
                     and now - cam.last_still > self.params["still_interval_s"])
        if still:                                     # 読めない印字のために撮り続けない (電池と発熱)
            cam.last_still, cam.still_n = now, cam.still_n + 1
        cmd, cam.command = cam.command, {}
        return {"frame": cam.frame_id, "cards": cam.cards, "interval_ms": round(1000 / fps), "throttle": why,
                "size": [cam.frame.shape[1], cam.frame.shape[0]] if cam.frame is not None else None,
                "want_still": still or bool(ask) or bool(cmd.pop("still", False)), "shot": ask, "command": cmd}      # 🤖 AI 修正 (2026-12-29): shot を追加

    def overlay_jpeg(self, cid: str, quality=80, max_side=1280) -> bytes | None:
        cam = self.cams.get(cid)
        if not cam or cam.frame is None:
            return None
        t = time.perf_counter()
        img = overlay.draw(cam.frame, cam.cards, max_side)
        ok, b = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        self.metrics.add("overlay", (time.perf_counter() - t) * 1e3)
        return b.tobytes()

    # ---- 利用者の訂正 ----
    def correct(self, cid: str, track: int, gen: int, no: str, name: str = "") -> dict:
        """画像番号 (slot) は入力中に振り直されるため、追跡ID と世代で対象を固定する。
        🤖 AI 追記 (2026-12-28): 名称は 公式名 -> 入力値 -> 学習済み -> 題名の OCR の順。入力値は保存する。"""
        cam = self.cams.get(cid)
        if not cam or cam.frame is None:
            raise KeyError("camera")
        with cam.lock:
            t = next((t for t in cam.trk.visible() if t.id == track and t.gen == gen), None)
            if t is None:
                raise Stale("カードが動いたか差し替わったため未反映。もう一度選択")
            img, quad = cam.frame, t.quad.copy()
            was = t.no
            self.catalog.set_name(no, name, self.persist, human=True)
            t.no, t.name = no, self.catalog.name_of(no)
            for x in cam.trk.tracks:                  # 同じ No の別カードにも、入力された名称を反映
                if x.no == no:
                    x.name = t.name
            t.conf, t.status, t.sources, t.gen, t.inflight = 1.0, CONFIRMED, ["human"], t.gen + 1, False
            s = min(1.0, 320 / max(img.shape[:2]))
            t.look = look_of(cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), quad * s)
            cam.cards = [x.public() for x in cam.trk.visible()]
        n = 0
        if was != no or no not in self.catalog.numbers():      # 上下向きは不明なので両方登録 (照合側は回転に強い)
            n = self._learn(no, name, img, quad, "human")
        if not t.name:
            self.pool.submit(self._name_later, cam, no, img, quad)
        self.log("info", "corrected", camera=cid, slot=t.slot, track=track, was=was, no=no)
        return {"was": was, "no": no, "name": t.name, "features": n}

    # ---- 状態 ----
    def state(self) -> dict:
        now = time.time()
        cams = {}
        for cid, c in list(self.cams.items()):
            # 🤖 AI 追記 (2026-12-29): 完了済みの最新スチル撮影(PC/スマホ両方)を /api/state へ含めて Web 画面と同期
            sh = c.shot
            shot_info = (
                {"id": sh.id, "at": sh.at, "source": sh.source, "image": f"/api/shot.jpg?cam={cid}&id={sh.id}",
                 "profile": sh.res["profile"], "size": sh.res["size"], "count": sh.res["count"],
                 "ms": sh.res["ms"], "cards": sh.res["cards"]}
                if sh is not None and sh.done.is_set() and sh.res is not None
                else None
            )
            cams[cid] = {"age_s": round(now - c.ts, 1) if c.ts else 1e9, "frame": c.frame_id,
                         "size": [c.frame.shape[1], c.frame.shape[0]] if c.frame is not None else None,
                         "fps_in": c._fps(c.arrivals, now), "fps_processed": c._fps(c.done, now),
                         "cards": c.cards, "shot": shot_info, "telemetry": c.telemetry, "detector": {k: v for k, v in c.det.last.items() if k != "mask"}}
        return {"version": __version__, "uptime_s": round(now - self.started), "profile": self.profile["id"], "targets": TARGETS,
                "cameras": cams, "metrics": self.metrics.summary(), "resources": diag.resources(),
                "llm": {"name": self._llm_name, "loaded": bool(self._llm and self._llm.proc), "rss_mb": self._llm.rss_mb() if self._llm else 0},
                "catalog": {"cards": len(self.catalog), "numbers": len(self.catalog.numbers()),
                            "learned": self.catalog.sources.count("learned")}, "low_memory": self.low_memory}

    def diagnosis(self) -> dict:
        st = self.state()
        st["findings"] = diag.findings(st)
        return st

    def snapshot(self, cid: str, note: str = "") -> Path:
        """再現用の一式 (原画像・重ね画像・マスク・最新静止画・両向き番号ROI・判断内訳) を zip に保存。"""
        from .ocr import number_strip
        cam = self.cams[cid]
        with cam.lock:
            img = cam.frame.copy() if cam.frame is not None else None
            cards = list(cam.cards)
            dec = json.loads(json.dumps(cam.decisions, default=str))
            s_img = cam.still_img.copy() if cam.still_img is not None else None
            s_res = json.loads(json.dumps(cam.still_res, default=str)) if cam.still_res is not None else None
            s_ts = cam.still_ts
        if img is None and s_img is None:
            raise ValueError("スナップショット対象の画像が未受信")
        out = self.root / "data" / "snapshots"
        out.mkdir(parents=True, exist_ok=True)
        # 🤖 AI 修正 (2026-12-28): 複数カメラ同時採取時のファイル名衝突防止のため cid を含める
        p = out / (time.strftime("%Y%m%d-%H%M%S") + f"-{cid}-{cam.frame_id}.zip")
        enc = lambda x, e: cv2.imencode(e, x)[1].tobytes()  # noqa: E731
        with zipfile.ZipFile(p, "w", zipfile.ZIP_STORED) as z:
            if img is not None:
                d = Detector(self.det_params); d.detect(img, debug=True)
                z.writestr("frame.jpg", enc(img, ".jpg"))
                z.writestr("overlay.jpg", enc(overlay.draw(img, cards), ".jpg"))
                if d.last.get("mask") is not None:
                    z.writestr("mask.png", enc(d.last["mask"], ".png"))
                # 🤖 AI 追記 (2026-12-28): ライブ枠の両向きカード切出・番号ROIを自動保存
                for c in cards[:6]:
                    q0 = order_quad(np.float32(c["quad"]))
                    q180 = np.roll(q0, 2, 0)
                    sl = c.get("slot", 0)
                    z.writestr(f"cards/live_s{sl}_0.jpg", enc(crop_quad(img, q0, 400, 560)[0], ".jpg"))
                    z.writestr(f"cards/live_s{sl}_180.jpg", enc(crop_quad(img, q180, 400, 560)[0], ".jpg"))
                    z.writestr(f"cards/live_s{sl}_num0.jpg", enc(number_strip(img, q0, False), ".jpg"))
                    z.writestr(f"cards/live_s{sl}_num180.jpg", enc(number_strip(img, q180, False), ".jpg"))
            if s_img is not None:
                # 🤖 AI 追記 (2026-12-28): 最新12MP静止画の原画像・マスク・重ね画像・番号ROIを自動保存
                ds = Detector(self.det_params); ds.detect(s_img, debug=True)
                z.writestr("still.jpg", enc(s_img, ".jpg"))
                if ds.last.get("mask") is not None:
                    z.writestr("still_mask.png", enc(ds.last["mask"], ".png"))
                s_cards = (s_res or {}).get("cards") or []
                z.writestr("still_overlay.jpg", enc(overlay.draw(s_img, s_cards, 1600), ".jpg"))
                for c in s_cards[:6]:
                    q0 = order_quad(np.float32(c["quad"]))
                    q180 = np.roll(q0, 2, 0)
                    sl = c.get("slot", 0)
                    z.writestr(f"cards/still_s{sl}_num0.jpg", enc(number_strip(s_img, q0, False), ".jpg"))
                    z.writestr(f"cards/still_s{sl}_num180.jpg", enc(number_strip(s_img, q180, False), ".jpg"))
            z.writestr("state.json", json.dumps({
                "note": note, "cards": cards, "decisions": dec,
                "still_ts": s_ts, "still_result": s_res,
                "recent_events": self.log.query(limit=60),
                "diagnosis": self.diagnosis(), "params": self.params, "det_params": self.det_params,
            }, ensure_ascii=False, indent=1, default=str))
        for old in sorted(out.glob("*.zip"))[:-20]:
            old.unlink()
        self.log("info", "snapshot", file=p.name, note=note)
        return p

    def card_image(self, cid: str, slot: int, view="crop") -> np.ndarray | None:
        cam = self.cams.get(cid)
        if not cam or cam.frame is None:
            return None
        c = next((c for c in cam.cards if c["slot"] == slot), None)
        if not c:
            return None
        q = np.float32(c["quad"])
        ex = (cam.decisions.get(c["track"]) or {}).get("exact")
        if view == "number":
            from .ocr import number_strip
            return number_strip(cam.frame, np.float32(ex) if ex else order_quad(q), bool(ex))
        return crop_quad(cam.frame, order_quad(q), 400, 560)[0]

    # ---- 監視 ----
    def _guard(self):
        while not self.stopping.wait(2.0):
            free = psutil.virtual_memory().available / 1e6
            low = free < self.params["low_mem_mb"]
            if low != self.low_memory:
                self.log("warn" if low else "info", "memory", low=low, free_mb=round(free))
                self.low_memory = low
            if self._llm:
                if low:
                    self._llm.stop("low_memory")
                else:
                    self._llm.idle_check(self.params["llm_idle_s"])
            now = time.time()
            for cid, c in list(self.cams.items()):    # 切断した端末の画像を保持し続けない
                if c.ts and now - c.ts > 600:
                    with self.cams_lock:
                        self.cams.pop(cid, None)
                    self.log("info", "camera_expired", camera=cid)

    def close(self):
        self.stopping.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.llm_pool.shutdown(wait=False, cancel_futures=True)
        if self._llm:
            self._llm.stop("shutdown")
        self.log("info", "engine_stop")
