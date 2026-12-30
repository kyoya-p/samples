from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .base import BaseRecognizer, RecognitionResult, UNKNOWN_CARD_NO  # 🤖 UNK定数を参照


def _compute_dhash(gray: np.ndarray, hash_size: int = 8) -> np.ndarray:
    small = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    return (small[:, 1:] > small[:, :-1]).flatten()


def _compute_ahash(gray: np.ndarray, hash_size: int = 8) -> np.ndarray:
    small = cv2.resize(gray, (hash_size, hash_size), interpolation=cv2.INTER_AREA)
    return (small > float(np.mean(small))).flatten()


def _compute_color_layout(bgr: np.ndarray) -> np.ndarray:
    """Compact 4x4 grid HSV + Lab mean vector normalized for illumination tolerance."""
    # Focus on inner card area (avoid sleeve border variance)
    h, w = bgr.shape[:2]
    inner = bgr[int(h * 0.06) : int(h * 0.94), int(w * 0.06) : int(w * 0.94)]
    if inner.size == 0:
        inner = bgr
    small = cv2.resize(inner, (64, 96), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)

    # 3 spatial bands x 2 columns histogram + downsampled thumbnail descriptor
    feats: List[np.ndarray] = []
    # Hue-Sat 2D hist in upper artwork region (highly distinctive per BS card!)
    art = hsv[:56, :]
    hist_hs = cv2.calcHist([art], [0, 1], None, [12, 6], [0, 180, 0, 256]).flatten()
    hist_hs /= float(np.linalg.norm(hist_hs) + 1e-6)
    feats.append(hist_hs)

    # Compact color layout (Lab 4x6 grid, zero-mean unit-norm per channel)
    lab = cv2.cvtColor(cv2.resize(inner, (4, 6), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(np.float32)
    lab_vec = lab.flatten()
    lab_vec -= float(np.mean(lab_vec))
    lab_vec /= float(np.linalg.norm(lab_vec) + 1e-6)
    feats.append(lab_vec)

    # Grayscale structural vector (12x18) normalized for contrast invariance
    g = cv2.cvtColor(cv2.resize(inner, (12, 18), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    g = g.flatten()
    g -= float(np.mean(g))
    g /= float(np.linalg.norm(g) + 1e-6)
    feats.append(g)

    return np.concatenate(feats).astype(np.float32)


def _crop_inner_card(bgr: np.ndarray) -> np.ndarray:
    """Trim uniform black sleeve border heuristically so descriptors focus on card print."""
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    row_mean = gray.mean(axis=1)
    col_mean = gray.mean(axis=0)
    # Only trim very dark outer strips (mean brightness < 34) up to 12% per side
    y0, y1 = 0, h
    x0, x1 = 0, w
    max_y = int(h * 0.12)
    max_x = int(w * 0.12)
    while y0 < max_y and row_mean[y0] < 36:
        y0 += 1
    while y1 > h - max_y and row_mean[y1 - 1] < 36:
        y1 -= 1
    while x0 < max_x and col_mean[x0] < 36:
        x0 += 1
    while x1 > w - max_x and col_mean[x1 - 1] < 36:
        x1 -= 1
    if (y1 - y0) > h * 0.65 and (x1 - x0) > w * 0.65:
        return bgr[y0:y1, x0:x1]
    return bgr


@dataclass
class _CardSignature:
    card_no: str
    card_name: str
    dhash: np.ndarray
    ahash: np.ndarray
    layout_vec: np.ndarray
    art_vec: np.ndarray  # normalized inner 24x24 grayscale of artwork (very fast NCC)
    source: str
    confidence: float
    updated_at: float
    hits: int = 0


class FastFeatureRecognizer(BaseRecognizer):
    """
    Ultra-fast (< 2–5 ms/card) visual feature matcher using dHash/aHash + HSV/Lab spatial layout
    + normalized artwork cross-correlation.
    Designed to enroll recognized cards from high-res stills or OCR passes and re-identify them
    in low-res video streams at 10–30+ fps even when tiny card numbers are unreadable.
    """

    name = "fast_feature"
    display_name = "Fast Feature (dHash+HSV+Layout)"
    description = "高速特徴量マッチング（<5ms/枚）。登録済みカード・OCR学習済みカードを動画10fps+で再識別。"

    def __init__(self, match_threshold: float = 0.64, max_entries: int = 128) -> None:
        self.match_threshold = match_threshold
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._entries: "OrderedDict[str, _CardSignature]" = OrderedDict()
        self._evictions = 0

    def _extract(self, crop_bgr: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        trimmed = _crop_inner_card(crop_bgr)
        gray = cv2.cvtColor(trimmed, cv2.COLOR_BGR2GRAY)
        dhash = _compute_dhash(gray)
        ahash = _compute_ahash(gray)
        layout = _compute_color_layout(trimmed)

        th, tw = gray.shape[:2]
        art = gray[int(th * 0.08) : int(th * 0.56), int(tw * 0.08) : int(tw * 0.92)]
        if art.size == 0:
            art = gray
        art_small = cv2.resize(art, (24, 24), interpolation=cv2.INTER_AREA).astype(np.float32).flatten()
        art_small -= float(np.mean(art_small))
        art_small /= float(np.linalg.norm(art_small) + 1e-6)
        return dhash, ahash, layout, art_small

    def enroll(
        self,
        card_no: str,
        crop_bgr: np.ndarray,
        card_name: str = "",
        source: str = "ocr",
        confidence: float = 0.85,
        rotation_variant: bool = True,
    ) -> None:
        if not card_no or card_no in (UNKNOWN_CARD_NO, "UNKNOWN") or crop_bgr is None or crop_bgr.size == 0:  # 🤖 UNKチェック統一
            return
        dhash, ahash, layout, art_vec = self._extract(crop_bgr)
        key = f"{card_no.upper()}::0"
        with self._lock:
            self._entries[key] = _CardSignature(
                card_no=card_no.upper(),
                card_name=card_name,
                dhash=dhash,
                ahash=ahash,
                layout_vec=layout,
                art_vec=art_vec,
                source=source,
                confidence=confidence,
                updated_at=time.time(),
            )
            self._entries.move_to_end(key)
            if rotation_variant:
                # Also store 180-degree rotated variant so upside-down video frames still match cleanly
                rot180 = cv2.rotate(crop_bgr, cv2.ROTATE_180)
                d2, a2, l2, art2 = self._extract(rot180)
                key180 = f"{card_no.upper()}::180"
                self._entries[key180] = _CardSignature(
                    card_no=card_no.upper(),
                    card_name=card_name,
                    dhash=d2,
                    ahash=a2,
                    layout_vec=l2,
                    art_vec=art2,
                    source=source,
                    confidence=confidence,
                    updated_at=time.time(),
                )
                self._entries.move_to_end(key180)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)
                self._evictions += 1

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def count(self) -> int:
        with self._lock:
            return len({e.card_no for e in self._entries.values()})

    def enrolled_cards(self) -> List[Dict[str, Any]]:
        with self._lock:
            seen: Dict[str, Dict[str, Any]] = {}
            for e in self._entries.values():
                if e.card_no not in seen:
                    seen[e.card_no] = {
                        "card_no": e.card_no,
                        "card_name": e.card_name,
                        "source": e.source,
                        "hits": e.hits,
                    }
            return list(seen.values())

    def recognize(self, crop_bgr: np.ndarray, context: Optional[Dict[str, Any]] = None) -> RecognitionResult:
        t0 = time.perf_counter()
        with self._lock:
            if not self._entries:
                return RecognitionResult(
                    card_no=UNKNOWN_CARD_NO,  # 🤖 UNK統一
                    confidence=0.0,
                    method=self.name,
                    match_source="none",
                    infer_ms=(time.perf_counter() - t0) * 1000.0,
                    metadata={"reason": "no_enrolled_cards"},
                )
            dhash, ahash, layout, art_vec = self._extract(crop_bgr)
            best_sig: Optional[_CardSignature] = None
            best_key: Optional[str] = None
            best_score = -1.0

            # Also evaluate 180-deg flip? Usually stored variants cover it cleanly.
            for key, sig in self._entries.items():
                dh_sim = 1.0 - float(np.mean(dhash != sig.dhash))
                ah_sim = 1.0 - float(np.mean(ahash != sig.ahash))
                # Separate cosine similarities on HSV-art (0:72), Lab (72:144), Gray (144:)
                hs_sim = max(0.0, float(np.dot(layout[:72], sig.layout_vec[:72])))
                lab_sim = max(0.0, float(np.dot(layout[72:144], sig.layout_vec[72:144])))
                gray_sim = max(0.0, float(np.dot(layout[144:], sig.layout_vec[144:])))
                art_ncc = max(0.0, float(np.dot(art_vec, sig.art_vec)))

                score = (
                    0.26 * dh_sim
                    + 0.08 * ah_sim
                    + 0.16 * hs_sim
                    + 0.10 * lab_sim
                    + 0.10 * gray_sim
                    + 0.30 * art_ncc
                )
                if score > best_score:
                    best_score = score
                    best_sig = sig
                    best_key = key

            elapsed = (time.perf_counter() - t0) * 1000.0
            if best_sig is not None and best_score >= self.match_threshold:
                best_sig.hits += 1
                if best_key is not None:
                    self._entries.move_to_end(best_key)
                conf = float(np.clip((best_score - 0.35) / 0.60, 0.0, 0.99))
                return RecognitionResult(
                    card_no=best_sig.card_no,
                    card_name=best_sig.card_name,
                    confidence=conf,
                    method=self.name,
                    match_source="enrolled_feature",
                    infer_ms=elapsed,
                    metadata={"similarity": round(best_score, 4), "enrolled_source": best_sig.source},
                )

            return RecognitionResult(
                card_no=UNKNOWN_CARD_NO,  # 🤖 UNK統一
                confidence=max(0.0, float(best_score)),
                method=self.name,
                match_source="none",
                infer_ms=elapsed,
                metadata={
                    "best_similarity": round(max(0.0, best_score), 4),
                    "reason": f"similarity_below_threshold:{best_score:.3f}<{self.match_threshold}",
                    "candidates": (
                        [{"type": "enrolled_feature", "card_no": best_sig.card_no, "card_name": best_sig.card_name, "score": round(float(best_score), 3)}]
                        if best_sig is not None
                        else []
                    ),
                },
            )

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "available": True,
            "details": {
                "enrolled_cards": self.count(),
                "entries": len(self._entries),
                "max_entries": self.max_entries,
                "evictions": self._evictions,
                "threshold": self.match_threshold,
            },
        }
