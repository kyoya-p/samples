"""Ultra-fast local visual signature matcher (LAB spatial grid + HSV hist + dHash + ORB)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ...storage import ScouterStorage
from ..bs_parser import lookup_known_title
from ..detector import WarpedCard, compute_dhash, dhash_distance
from .base import CardRecognition, RecognitionEngine


@dataclass
class VisualEntry:
    card_no: str
    card_name: str
    source: str
    confidence: float
    hsv_hist: np.ndarray  # float32 (128,) normalized
    lab_grid: np.ndarray  # float32 (72,) zero-mean unit-norm spatial LAB layout
    dhash: int
    orb_desc: Optional[np.ndarray]  # uint8 (K, 32) or None


def compute_visual_signature(card_img: np.ndarray) -> Tuple[np.ndarray, np.ndarray, int, Optional[np.ndarray]]:
    """
    Compute compact illumination-robust visual features of a warped portrait card (<1.5 ms).
    Focuses on inner artwork/text core (10..86% H, 12..88% W) so matte black sleeve margins
    (present on untrimmed low-res video crops vs trimmed high-res keyframes) never distort matching.
    """
    h, w = card_img.shape[:2]
    inner = card_img[int(h * 0.10):int(h * 0.86), int(w * 0.12):int(w * 0.88)]
    if inner.size == 0:
        inner = card_img
    std = cv2.resize(inner, (120, 176), interpolation=cv2.INTER_AREA)

    # 1. HSV 2D Hue-Saturation histogram (16 x 8 = 128 bins)
    hsv = cv2.cvtColor(std, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256]).flatten().astype(np.float32)
    hnorm = float(np.linalg.norm(hist))
    if hnorm > 1e-6:
        hist /= hnorm

    # 2. LAB 4x6 spatial layout (72 floats) normalized per-channel for exposure invariance
    lab_small = cv2.resize(cv2.cvtColor(std, cv2.COLOR_BGR2LAB), (4, 6), interpolation=cv2.INTER_AREA).astype(np.float32)
    for ch in range(3):
        c = lab_small[:, :, ch]
        c = c - float(c.mean())
        sd = float(c.std())
        if sd > 1e-4:
            c = c / sd
        lab_small[:, :, ch] = c
    lab_vec = lab_small.flatten()
    lnorm = float(np.linalg.norm(lab_vec))
    if lnorm > 1e-6:
        lab_vec /= lnorm

    # 3. 64-bit dHash
    dh = compute_dhash(std)

    # 4. Compact ORB descriptors (up to 64 keypoints)
    gray = cv2.cvtColor(std, cv2.COLOR_BGR2GRAY)
    orb = cv2.ORB_create(nfeatures=64, scaleFactor=1.2, nlevels=4, fastThreshold=12)
    _kp, desc = orb.detectAndCompute(gray, None)
    return hist, lab_vec, dh, desc


class VisualMemoryEngine(RecognitionEngine):
    """
    Self-learning local visual matcher backed by SQLite.
    Enables <3 ms/card recognition on low-resolution 540p live video once high-res
    keyframes have been observed, and is invariant to 180-degree card orientation flips.
    """

    engine_id = "visual_hash"

    def __init__(self, storage: ScouterStorage, min_similarity: float = 0.56):
        self.storage = storage
        self.min_similarity = min_similarity
        self._lock = threading.Lock()
        self._entries: Dict[str, VisualEntry] = {}
        self._bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.reload_from_storage()

    def reload_from_storage(self) -> int:
        rows = self.storage.load_visual_entries()
        loaded: Dict[str, VisualEntry] = {}
        for r in rows:
            hsv = np.frombuffer(r["hsv_hist"], dtype=np.float32).copy()
            lab = np.frombuffer(r["lab_grid"], dtype=np.float32).copy()
            orb_b = r.get("orb_desc")
            orb = np.frombuffer(orb_b, dtype=np.uint8).reshape(-1, 32).copy() if orb_b else None
            loaded[r["card_no"]] = VisualEntry(
                card_no=r["card_no"],
                card_name=r.get("card_name", ""),
                source=r.get("source", "sqlite"),
                confidence=float(r.get("confidence", 0.0)),
                hsv_hist=hsv,
                lab_grid=lab,
                dhash=int(r["dhash"], 16) if isinstance(r["dhash"], str) else int(r["dhash"]),
                orb_desc=orb,
            )
        with self._lock:
            self._entries = loaded
        return len(loaded)

    def learn(self, card_no: str, card_img: np.ndarray, card_name: str = "", confidence: float = 0.8, source: str = "ocr_learn") -> None:
        if not card_no:
            return
        hsv, lab, dh, desc = compute_visual_signature(card_img)
        entry = VisualEntry(
            card_no=card_no,
            card_name=card_name or lookup_known_title(card_no),
            source=source,
            confidence=confidence,
            hsv_hist=hsv,
            lab_grid=lab,
            dhash=dh,
            orb_desc=desc,
        )
        with self._lock:
            self._entries[card_no] = entry
        self.storage.upsert_visual_entry(
            card_no=card_no,
            card_name=entry.card_name,
            source=source,
            confidence=confidence,
            hsv_hist=hsv.tobytes(),
            lab_grid=lab.tobytes(),
            dhash=dh,
            orb_desc=desc.tobytes() if desc is not None else None,
        )

    def clear(self) -> int:
        with self._lock:
            self._entries.clear()
        return self.storage.clear_visual_index()

    def list_entries(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    "card_no": e.card_no,
                    "card_name": e.card_name,
                    "source": e.source,
                    "confidence": round(e.confidence, 3),
                    "has_orb": e.orb_desc is not None,
                }
                for e in self._entries.values()
            ]

    def health(self) -> Dict[str, Any]:
        with self._lock:
            n = len(self._entries)
        return {
            "engine_id": self.engine_id,
            "available": True,
            "indexed_cards": n,
            "min_similarity": self.min_similarity,
        }

    def _score_pair(
        self,
        hsv: np.ndarray,
        lab: np.ndarray,
        dh: int,
        desc: Optional[np.ndarray],
        entry: VisualEntry,
    ) -> float:
        cos_hsv = float(np.dot(hsv, entry.hsv_hist))
        cos_lab = max(0.0, float(np.dot(lab, entry.lab_grid)))
        dh_sim = max(0.0, 1.0 - dhash_distance(dh, entry.dhash) / 32.0)

        # Fast pre-score weighting glare-resistant LAB spatial layout + dHash higher than glossy HSV
        pre = cos_lab * 0.58 + dh_sim * 0.24 + cos_hsv * 0.18
        if pre >= 0.40 and desc is not None and entry.orb_desc is not None and len(desc) >= 6 and len(entry.orb_desc) >= 6:
            matches = self._bf.match(desc, entry.orb_desc)
            good = sum(1 for m in matches if m.distance < 48)
            orb_sim = min(1.0, good / float(max(12, min(len(desc), len(entry.orb_desc)) * 0.45)))
            return pre * 0.80 + orb_sim * 0.20
        return pre

    def match_one(self, wc: WarpedCard) -> CardRecognition:
        t0 = time.perf_counter()
        with self._lock:
            entries = list(self._entries.values())
        if not entries:
            return CardRecognition(
                card_no=None,
                confidence=0.0,
                engine_id=self.engine_id,
                engine_short="VIS",
                infer_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                needs_keyframe=(not wc.is_high_res),
                notes="visual_index_empty",
            )

        best_entry: Optional[VisualEntry] = None
        best_score = 0.0
        best_orient = 0

        # Evaluate BOTH 0 deg and 180 deg orientations so low-res orientation flips never cause misses!
        for orient_deg, img in ((0, wc.image), (180, wc.image_180)):
            hsv, lab, dh, desc = compute_visual_signature(img)
            for e in entries:
                s = self._score_pair(hsv, lab, dh, desc, e)
                if s > best_score:
                    best_score = s
                    best_entry = e
                    best_orient = orient_deg

        dt_ms = (time.perf_counter() - t0) * 1000.0
        if best_entry is not None and best_score >= self.min_similarity:
            return CardRecognition(
                card_no=best_entry.card_no,
                card_name=best_entry.card_name or lookup_known_title(best_entry.card_no),
                confidence=round(min(0.99, best_score), 3),
                engine_id=self.engine_id,
                engine_short="VIS",
                infer_ms=round(dt_ms, 2),
                raw_text=f"visual:{best_entry.card_no}@{best_score:.3f}",
                orientation_deg=best_orient,
                needs_keyframe=False,
                notes=f"visual_match(sim={best_score:.3f},orient={best_orient})",
            )

        return CardRecognition(
            card_no=None,
            confidence=round(best_score, 3),
            engine_id=self.engine_id,
            engine_short="VIS",
            infer_ms=round(dt_ms, 2),
            raw_text=f"best_miss:{best_entry.card_no if best_entry else 'none'}@{best_score:.3f}",
            orientation_deg=best_orient,
            needs_keyframe=(not wc.is_high_res),
            notes=f"below_threshold({best_score:.3f}<{self.min_similarity})",
        )

    def recognize_batch(self, cards: List[WarpedCard]) -> List[CardRecognition]:
        return [self.match_one(c) for c in cards]
