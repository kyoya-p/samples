"""Lightweight IoU + perceptual dHash card tracker for >= 10 FPS low-heat live video."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .detector import DetectedCard, box_iou, dhash_distance


@dataclass
class TrackState:
    track_id: int
    box: np.ndarray
    center: Tuple[float, float]
    dhash: int
    last_seen_ts: float
    last_inferred_ts: float
    stable_frames: int
    card_no: Optional[str] = None
    card_name: str = ""
    confidence: float = 0.0
    engine_used: str = ""
    raw_text: str = ""
    needs_keyframe: bool = False


class CardTracker:
    """
    Associates detected cards across frames via IoU + dHash stability.
    When a card is stationary and already confidently identified, skips redundant
    heavy OCR/VLM inference to cut CPU/heat and sustain 30-60 FPS live tracking.
    """

    def __init__(
        self,
        iou_threshold: float = 0.45,
        dhash_max_dist: int = 10,
        ttl_sec: float = 15.0,
        expire_missing_sec: float = 2.0,
        max_tracks: int = 32,
    ):
        self.iou_threshold = iou_threshold
        self.dhash_max_dist = dhash_max_dist
        self.ttl_sec = ttl_sec
        self.expire_missing_sec = expire_missing_sec
        self.max_tracks = max_tracks
        self._next_id = 1
        self._tracks: Dict[int, TrackState] = {}

    def reset(self) -> None:
        self._tracks.clear()
        self._next_id = 1

    def prune(self, now: Optional[float] = None) -> None:
        ts = now or time.time()
        dead = [tid for tid, t in self._tracks.items() if (ts - t.last_seen_ts) > self.expire_missing_sec]
        for tid in dead:
            del self._tracks[tid]
        if len(self._tracks) > self.max_tracks:
            oldest = sorted(self._tracks.items(), key=lambda kv: kv[1].last_seen_ts)
            for tid, _ in oldest[: len(self._tracks) - self.max_tracks]:
                del self._tracks[tid]

    def match(
        self,
        detections: List[DetectedCard],
        dhashes: List[int],
        ttl_sec: Optional[float] = None,
    ) -> List[Tuple[TrackState, bool]]:
        """
        Match current detections to existing tracks.
        Returns list of (TrackState, should_infer_now).
        """
        now = time.time()
        eff_ttl = self.ttl_sec if ttl_sec is None else ttl_sec
        self.prune(now)

        used_tids = set()
        matched: List[Tuple[TrackState, bool]] = []

        for det, dh in zip(detections, dhashes):
            best_tid: Optional[int] = None
            best_score = 0.0
            for tid, tr in self._tracks.items():
                if tid in used_tids:
                    continue
                iou = box_iou(det.box, tr.box)
                if iou < self.iou_threshold:
                    continue
                hdist = dhash_distance(dh, tr.dhash)
                # Combine spatial IoU and visual similarity
                sim = iou * 0.75 + max(0.0, 1.0 - hdist / 24.0) * 0.25
                if sim > best_score:
                    best_score = sim
                    best_tid = tid

            if best_tid is not None:
                used_tids.add(best_tid)
                tr = self._tracks[best_tid]
                hdist = dhash_distance(dh, tr.dhash)
                tr.box = det.box
                tr.center = det.center
                tr.last_seen_ts = now
                if hdist <= self.dhash_max_dist:
                    tr.stable_frames += 1
                    # Smooth dhash update slowly
                    tr.dhash = dh
                    has_valid_id = bool(tr.card_no) and tr.confidence >= 0.45
                    ttl_ok = (now - tr.last_inferred_ts) < eff_ttl
                    should_infer = not (has_valid_id and ttl_ok)
                else:
                    # Card at same slot visually changed (e.g., player swapped card!)
                    tr.dhash = dh
                    tr.stable_frames = 1
                    tr.card_no = None
                    tr.card_name = ""
                    tr.confidence = 0.0
                    should_infer = True
                matched.append((tr, should_infer))
            else:
                tid = self._next_id
                self._next_id += 1
                tr = TrackState(
                    track_id=tid,
                    box=det.box,
                    center=det.center,
                    dhash=dh,
                    last_seen_ts=now,
                    last_inferred_ts=0.0,
                    stable_frames=1,
                )
                self._tracks[tid] = tr
                matched.append((tr, True))

        return matched

    def update_recognition(
        self,
        track: TrackState,
        card_no: Optional[str],
        card_name: str,
        confidence: float,
        engine_used: str,
        raw_text: str,
        needs_keyframe: bool,
    ) -> None:
        now = time.time()
        track.last_inferred_ts = now
        if card_no and (confidence >= track.confidence * 0.85 or not track.card_no):
            track.card_no = card_no
            track.card_name = card_name or track.card_name
            track.confidence = confidence
            track.engine_used = engine_used
            track.raw_text = raw_text
            track.needs_keyframe = needs_keyframe
        elif not track.card_no:
            track.needs_keyframe = needs_keyframe
            track.engine_used = engine_used
            track.raw_text = raw_text

    def stats(self) -> Dict[str, Any]:
        return {
            "active_tracks": len(self._tracks),
            "identified_tracks": sum(1 for t in self._tracks.values() if t.card_no),
        }
