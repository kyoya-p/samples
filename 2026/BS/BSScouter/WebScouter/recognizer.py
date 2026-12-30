"""
PC-server Battle Spirits card detector, tracker, and fast card-number recognizer.
- OpenCV minAreaRect + perspective deskew (targeting 10+ FPS on PC CPU).
- RapidOCR (PaddleOCR ONNX Runtime) on upscaled bottom-right card number region (0°/180° + CLAHE).
- Optional OpenAI-compatible / Ollama local VLM fallback (e.g. Gemma 4).
"""
from __future__ import annotations

import base64
import json
import math
import re
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

MAX_CARDS = 6

# Battle Spirits card number parser & OCR-confusion normalizer
_SET_CODE = r"(?:\d{2}R(?:BS|SD|DB|CB)\d{2}|(?:BSC|CBX|BS|SD|CB|PB|PC)\d{2}|(?:RPX|RP|PX|P)\d{2})"
_SERIAL = r"(?:[A-NP-Z]{0,3}\d{2,3})(?![A-Z0-9])"
_CARD_NO_RE = re.compile(rf"(?<![A-Z0-9]){_SET_CODE}-{_SERIAL}")
_SPACE_HYPHEN_RE = re.compile(rf"(?<![A-Z0-9])({_SET_CODE})[ _—–‐\-:;\.]+(?={_SERIAL})")
_MISREAD_BS_RE = re.compile(r"(?<![A-Z0-9])(?:8S|85|86|B5|B6|B8|8\$|BS)(?=\d{2}[\- _:;])")
_SERIES_26R_RE = re.compile(r"(?:(?<![A-Z0-9])|(?<=[A-Z]))(\d{2})[RP48]([B8][S5]|[S5][D0O]|[D0O][B8]|C[B8])(?=\d{2}[\- _:;])")
_HYPHEN_SUFFIX_RE = re.compile(rf"({_SET_CODE})-([A-NP-Z]{{0,2}})([OQ0-9]{{1,3}})(?![A-Z0-9])")


def parse_card_no(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    chars = []
    for c in raw:
        o = ord(c)
        if 0xFF01 <= o <= 0xFF5E:
            c = chr(o - 0xFEE0)
        elif c in "‐‑‒–—―−ー－~":
            c = "-"
        elif c in "\n\r\t":
            c = " "
        chars.append(c.upper())
    norm = "".join(chars)

    m = _CARD_NO_RE.search(norm)
    if m:
        return m.group(0)

    fixed = _MISREAD_BS_RE.sub("BS", norm)

    def _fix_26r(match: re.Match[str]) -> str:
        code = (
            match.group(2)
            .replace("8", "B")
            .replace("5", "S")
            .replace("0", "D")
            .replace("O", "D")
        )
        return f"{match.group(1)}R{code}"

    fixed = _SERIES_26R_RE.sub(_fix_26r, fixed)
    fixed = _SPACE_HYPHEN_RE.sub(r"\1-", fixed)

    m = _CARD_NO_RE.search(fixed)
    if m:
        return m.group(0)

    def _fix_suffix(match: re.Match[str]) -> str:
        digits = match.group(3).replace("O", "0").replace("Q", "0")
        return f"{match.group(1)}-{match.group(2)}{digits}"

    fixed = _HYPHEN_SUFFIX_RE.sub(_fix_suffix, fixed)
    m = _CARD_NO_RE.search(fixed)
    return m.group(0) if m else None


@dataclass
class DetectedQuad:
    points: list[tuple[float, float]]  # 4 normalized (x, y) corners

    @property
    def center(self) -> tuple[float, float]:
        return (
            sum(p[0] for p in self.points) / 4.0,
            sum(p[1] for p in self.points) / 4.0,
        )

    @property
    def min_x(self) -> float:
        return min(p[0] for p in self.points)

    @property
    def min_y(self) -> float:
        return min(p[1] for p in self.points)

    @property
    def max_y(self) -> float:
        return max(p[1] for p in self.points)


@dataclass
class TrackedSlot:
    track_id: int
    quad: DetectedQuad
    card_no: str | None = None
    method: str = ""
    inference_ms: float = 0.0
    raw_text: str = ""
    status: str = "pending"  # pending | identifying | identified | unknown
    missed_frames: int = 0
    last_read_ts: float = 0.0
    thumb_b64: str = ""


class CardDetector:
    DETECT_MAX_EDGE_LIVE = 720.0
    DETECT_MAX_EDGE_STILL = 960.0
    MIN_AREA_RATIO = 0.012
    MAX_AREA_RATIO = 0.50
    RATIO_MIN = 0.60
    RATIO_MAX = 0.84
    MIN_SOLIDITY = 0.84
    MIN_TEXTURE_STDDEV = 16.0

    @classmethod
    def detect(cls, bgr: np.ndarray, is_live: bool = True) -> tuple[list[DetectedQuad], float]:
        t0 = time.perf_counter()
        h_orig, w_orig = bgr.shape[:2]
        target = cls.DETECT_MAX_EDGE_LIVE if is_live else cls.DETECT_MAX_EDGE_STILL
        max_dim = float(max(w_orig, h_orig))
        scale = target / max_dim if max_dim > target else 1.0

        if scale < 0.999:
            small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        else:
            small = bgr

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 150)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        h, w = gray.shape[:2]
        total_area = float(w * h)

        candidates: list[tuple[float, np.ndarray]] = []
        for cnt in contours:
            if len(cnt) < 4:
                continue
            hull = cv2.convexHull(cnt)
            rect = cv2.minAreaRect(hull)
            rw, rh = rect[1]
            rect_area = rw * rh
            if rect_area < total_area * cls.MIN_AREA_RATIO or rect_area > total_area * cls.MAX_AREA_RATIO:
                continue
            max_side = max(rw, rh)
            if max_side <= 1.0:
                continue
            ratio = min(rw, rh) / max_side
            if not (cls.RATIO_MIN <= ratio <= cls.RATIO_MAX):
                continue
            hull_area = cv2.contourArea(hull)
            if hull_area / rect_area < cls.MIN_SOLIDITY:
                continue

            box = cv2.boxPoints(rect)
            xs = np.clip(box[:, 0], 0, w - 1)
            ys = np.clip(box[:, 1], 0, h - 1)
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            if x1 - x0 < 12 or y1 - y0 < 12:
                continue
            roi = gray[y0:y1, x0:x1]
            if float(roi.std()) < cls.MIN_TEXTURE_STDDEV:
                continue

            candidates.append((rect_area, box))

        candidates.sort(key=lambda x: x[0], reverse=True)
        kept: list[np.ndarray] = []
        for _, box in candidates:
            cx, cy = float(box[:, 0].mean()), float(box[:, 1].mean())
            if all(cv2.pointPolygonTest(k.astype(np.float32), (cx, cy), False) < 0 for k in kept):
                kept.append(box)
            if len(kept) == MAX_CARDS:
                break

        quads = [
            DetectedQuad(
                points=[
                    (float(np.clip(p[0] / w, 0.0, 1.0)), float(np.clip(p[1] / h, 0.0, 1.0)))
                    for p in box
                ]
            )
            for box in kept
        ]
        sorted_quads = cls.sort_reading_order(quads)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return sorted_quads, round(elapsed_ms, 1)

    @staticmethod
    def sort_reading_order(quads: list[DetectedQuad]) -> list[DetectedQuad]:
        if len(quads) <= 1:
            return quads
        avg_h = max(0.08, sum(q.max_y - q.min_y for q in quads) / len(quads))
        band = avg_h * 0.55
        rows: list[list[DetectedQuad]] = []
        for q in sorted(quads, key=lambda item: item.center[1]):
            placed = False
            for row in rows:
                if abs(row[0].center[1] - q.center[1]) <= band:
                    row.append(q)
                    placed = True
                    break
            if not placed:
                rows.append([q])
        out: list[DetectedQuad] = []
        for row in rows:
            out.extend(sorted(row, key=lambda item: item.center[0]))
        return out

    @staticmethod
    def crop_upright(bgr: np.ndarray, quad: DetectedQuad) -> np.ndarray:
        h, w = bgr.shape[:2]
        pts = [(p[0] * w, p[1] * h) for p in quad.points]
        signed_area = sum(
            pts[i][0] * pts[(i + 1) % 4][1] - pts[(i + 1) % 4][0] * pts[i][1]
            for i in range(4)
        )
        if signed_area < 0:
            pts = list(reversed(pts))

        def edge_len(i: int) -> float:
            return math.hypot(pts[(i + 1) % 4][0] - pts[i][0], pts[(i + 1) % 4][1] - pts[i][1])

        if edge_len(0) > edge_len(1):
            pts = pts[1:] + pts[:1]

        out_w = max(32, int(round(edge_len(0))))
        out_h = max(48, int(round(edge_len(1))))
        src = np.array(pts, dtype=np.float32)
        dst = np.array([[0, 0], [out_w, 0], [out_w, out_h], [0, out_h]], dtype=np.float32)
        mat = cv2.getPerspectiveTransform(src, dst)
        return cv2.warpPerspective(bgr, mat, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    @staticmethod
    def crop_number_roi(
        upright: np.ndarray,
        rotate_180: bool = False,
        left_frac: float = 0.52,
        top_frac: float = 0.81,
        max_w: int = 560,
        enhance: bool = False,
        invert_if_dark: bool = False,
    ) -> np.ndarray:
        img = cv2.rotate(upright, cv2.ROTATE_180) if rotate_180 else upright
        h, w = img.shape[:2]
        x0 = max(0, min(w - 2, int(w * left_frac)))
        y0 = max(0, min(h - 2, int(h * top_frac)))
        roi = img[y0:h, x0:w]
        rw = roi.shape[1]
        if rw > 0 and rw != max_w:
            scale = min(3.0, max_w / float(rw))
            tw = max(32, int(round(rw * scale)))
            th = max(24, int(round(roi.shape[0] * scale)))
            interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
            roi = cv2.resize(roi, (tw, th), interpolation=interp)
        if enhance:
            lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB)
            l_ch, a_ch, b_ch = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
            l_ch = clahe.apply(l_ch)
            merged = cv2.cvtColor(cv2.merge([l_ch, a_ch, b_ch]), cv2.COLOR_LAB2BGR)
            blur = cv2.GaussianBlur(merged, (0, 0), 1.2)
            roi = cv2.addWeighted(merged, 1.5, blur, -0.5, 0)
            if invert_if_dark and float(l_ch.mean()) < 130.0:
                roi = cv2.bitwise_not(roi)
        return roi


class CardNumberRecognizer:
    """Fast PC-side card number recognizer using RapidOCR (ONNX) + optional local VLM fallback."""

    def __init__(self) -> None:
        self._ocr = RapidOCR(use_cls=False)
        self._lock = threading.Lock()
        self.vlm_url: str = ""  # Optional e.g. http://127.0.0.1:11434/v1/chat/completions
        self.vlm_model: str = "gemma4"

    def recognize(self, upright_card: np.ndarray) -> dict[str, Any]:
        t0 = time.perf_counter()
        last_raw = ""

        # Pass 1: Compact raw crop (0° then 180°)
        for rot180 in (False, True):
            roi = CardDetector.crop_number_roi(upright_card, rotate_180=rot180, max_w=520, enhance=False)
            text = self._run_ocr(roi)
            if text:
                last_raw = text
            parsed = parse_card_no(text)
            if parsed:
                return {
                    "cardNo": parsed,
                    "method": "RapidOCR",
                    "inferenceMs": round((time.perf_counter() - t0) * 1000.0, 1),
                    "rawText": text[:120],
                }

        # Pass 2: CLAHE + dark-inversion pass (0° then 180°) for dark/foil cards
        for rot180 in (False, True):
            roi = CardDetector.crop_number_roi(
                upright_card, rotate_180=rot180, max_w=640, enhance=True, invert_if_dark=True
            )
            text = self._run_ocr(roi)
            if text:
                last_raw = text
            parsed = parse_card_no(text)
            if parsed:
                return {
                    "cardNo": parsed,
                    "method": "RapidOCR+CLAHE",
                    "inferenceMs": round((time.perf_counter() - t0) * 1000.0, 1),
                    "rawText": text[:120],
                }

        # Pass 3: Optional Local VLM fallback (Ollama / llama.cpp OpenAI-compatible API)
        if self.vlm_url:
            vlm_res = self._run_vlm_fallback(upright_card)
            if vlm_res:
                parsed = parse_card_no(vlm_res)
                if parsed:
                    return {
                        "cardNo": parsed,
                        "method": f"VLM({self.vlm_model})",
                        "inferenceMs": round((time.perf_counter() - t0) * 1000.0, 1),
                        "rawText": vlm_res[:120],
                    }
                last_raw = vlm_res

        return {
            "cardNo": None,
            "method": "RapidOCR",
            "inferenceMs": round((time.perf_counter() - t0) * 1000.0, 1),
            "rawText": last_raw[:120],
        }

    def _run_ocr(self, bgr: np.ndarray) -> str:
        with self._lock:
            result, _ = self._ocr(bgr)
        if not result:
            return ""
        texts = [str(item[1]) for item in result if len(item) >= 2 and item[1]]
        return " ".join(texts)

    def _run_vlm_fallback(self, upright_card: np.ndarray) -> str:
        try:
            roi = CardDetector.crop_number_roi(upright_card, rotate_180=False, left_frac=0.55, top_frac=0.83, max_w=960)
            ok, buf = cv2.imencode(".jpg", roi, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            if not ok:
                return ""
            b64 = base64.b64encode(buf.tobytes()).decode("ascii")
            payload = {
                "model": self.vlm_model,
                "temperature": 0,
                "max_tokens": 32,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Read the Battle Spirits card number printed at the bottom right (like BS##-### or ##RBS##-###). Answer with the card number only, or NONE.",
                            },
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                        ],
                    }
                ],
            }
            req = urllib.request.Request(
                self.vlm_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return str(data["choices"][0]["message"]["content"]).strip()
        except Exception:
            return ""


class LiveCardTracker:
    MATCH_DIST = 0.14
    MAX_MISSED = 6

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._slots: list[TrackedSlot] = []
        self._next_id = 1

    def reset(self) -> None:
        with self._lock:
            self._slots.clear()
            self._next_id = 1

    def update(self, quads: list[DetectedQuad]) -> list[dict[str, Any]]:
        with self._lock:
            for s in self._slots:
                s.missed_frames += 1

            used: set[int] = set()
            for q in quads:
                qc = q.center
                best: TrackedSlot | None = None
                best_d = self.MATCH_DIST
                for s in self._slots:
                    if s.track_id in used:
                        continue
                    sc = s.quad.center
                    d = math.hypot(sc[0] - qc[0], sc[1] - qc[1])
                    if d < best_d:
                        best_d = d
                        best = s
                if best is not None:
                    best.quad = q
                    best.missed_frames = 0
                    used.add(best.track_id)
                elif len(self._slots) < MAX_CARDS:
                    slot = TrackedSlot(track_id=self._next_id, quad=q)
                    self._next_id += 1
                    self._slots.append(slot)
                    used.add(slot.track_id)

            self._slots = [s for s in self._slots if s.missed_frames <= self.MAX_MISSED]
            return self._serialize_locked()

    def pick_next(self) -> tuple[int, DetectedQuad] | None:
        with self._lock:
            visible = [s for s in self._slots if s.missed_frames == 0]
            for s in visible:
                if s.status == "pending":
                    s.status = "identifying"
                    return s.track_id, s.quad
            now = time.time()
            retryable = [
                s for s in visible if s.status == "unknown" and (now - s.last_read_ts) >= 1.5
            ]
            if retryable:
                target = min(retryable, key=lambda x: x.last_read_ts)
                target.status = "identifying"
                return target.track_id, target.quad
            return None

    def apply_result(self, track_id: int, res: dict[str, Any], thumb_b64: str) -> list[dict[str, Any]]:
        with self._lock:
            for s in self._slots:
                if s.track_id == track_id:
                    s.last_read_ts = time.time()
                    if thumb_b64:
                        s.thumb_b64 = thumb_b64
                    if res.get("cardNo"):
                        s.card_no = res["cardNo"]
                        s.method = res.get("method", "")
                        s.inference_ms = float(res.get("inferenceMs", 0.0))
                        s.raw_text = res.get("rawText", "")
                        s.status = "identified"
                    else:
                        if not s.card_no:
                            s.method = res.get("method", "")
                            s.inference_ms = float(res.get("inferenceMs", 0.0))
                            s.raw_text = res.get("rawText", "")
                            s.status = "unknown"
                        else:
                            s.status = "identified"
                    break
            return self._serialize_locked()

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._serialize_locked()

    def _serialize_locked(self) -> list[dict[str, Any]]:
        ordered_quads = CardDetector.sort_reading_order([s.quad for s in self._slots])
        ordered: list[TrackedSlot] = []
        for q in ordered_quads:
            for s in self._slots:
                if s.quad is q and s not in ordered:
                    ordered.append(s)
                    break
        return [
            {
                "trackId": s.track_id,
                "index": i + 1,
                "points": [[round(p[0], 4), round(p[1], 4)] for p in s.quad.points],
                "cardNo": s.card_no,
                "method": s.method,
                "inferenceMs": s.inference_ms,
                "rawText": s.raw_text,
                "status": s.status,
                "thumb": s.thumb_b64,
            }
            for i, s in enumerate(ordered[:MAX_CARDS])
        ]


def encode_thumb_b64(bgr: np.ndarray, max_h: int = 220) -> str:
    h, w = bgr.shape[:2]
    if h > max_h:
        scale = max_h / float(h)
        bgr = cv2.resize(bgr, (max(1, int(w * scale)), max_h), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if not ok:
        return ""
    return base64.b64encode(buf.tobytes()).decode("ascii")
