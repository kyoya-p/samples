from __future__ import annotations

import time
from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .detector import DetectedCard
from .recognizers.base import RecognitionResult, UNKNOWN_CARD_NO, is_unknown_card_no  # 🤖 UNK定数統一


def _bbox_iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x1 = max(ax, bx)
    y1 = max(ay, by)
    x2 = min(ax + aw, bx + bw)
    y2 = min(ay + ah, by + bh)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = float((x2 - x1) * (y2 - y1))
    union = float(aw * ah + bw * bh - inter)
    return inter / union if union > 0 else 0.0


def _bbox_center(b: Tuple[int, int, int, int]) -> Tuple[float, float]:
    return (b[0] + b[2] * 0.5, b[1] + b[3] * 0.5)


class FrameDiffer:
    """Lightweight frame change detector to skip redundant processing on static scenes (saves CPU/battery)."""

    def __init__(self, sample_size: Tuple[int, int] = (96, 96)) -> None:
        self.sample_size = sample_size
        self._prev: Optional[np.ndarray] = None

    def diff(self, frame_bgr: np.ndarray) -> float:
        gray = cv2.cvtColor(
            cv2.resize(frame_bgr, self.sample_size, interpolation=cv2.INTER_AREA),
            cv2.COLOR_BGR2GRAY,
        ).astype(np.float32)
        if self._prev is None or self._prev.shape != gray.shape:
            self._prev = gray
            return 999.0
        mae = float(np.mean(np.abs(gray - self._prev)))
        return mae

    def commit(self, frame_bgr: np.ndarray) -> None:
        self._prev = cv2.cvtColor(
            cv2.resize(frame_bgr, self.sample_size, interpolation=cv2.INTER_AREA),
            cv2.COLOR_BGR2GRAY,
        ).astype(np.float32)

    def reset(self) -> None:
        self._prev = None


@dataclass
class TrackState:
    track_id: int
    bbox: Tuple[int, int, int, int]
    quad: np.ndarray
    detect_score: float
    rotation_deg: int
    crop_dhash: np.ndarray
    last_seen_frame: int
    last_seen_ts: float
    last_infer_frame: int = -999
    card_no: str = UNKNOWN_CARD_NO  # 🤖 UNK統一
    card_name: str = ""
    confidence: float = 0.0
    method: str = "unknown"
    match_source: str = "none"
    ocr_raw: str = ""
    last_infer_ms: float = 0.0
    manual_override: bool = False
    votes: Deque[Tuple[str, str, float]] = field(default_factory=lambda: deque(maxlen=9))
    last_crop_jpeg: Optional[bytes] = None
    # 🤖 診断用解析ログ（候補・理由）をトラックへ保持
    last_candidates: List[dict] = field(default_factory=list)
    last_reason: str = ""

    def record_vote(self, res: RecognitionResult) -> None:
        if self.manual_override:
            return
        if res.is_identified:
            self.votes.append((res.card_no, res.card_name, res.confidence))
            # Weighted majority vote across recent frames eliminates flickering
            weights: Counter[str] = Counter()
            names: Dict[str, str] = {}
            max_conf: Dict[str, float] = {}
            for cno, cname, conf in self.votes:
                weights[cno] += conf
                if cname:
                    names[cno] = cname
                max_conf[cno] = max(max_conf.get(cno, 0.0), conf)
            top_no, _ = weights.most_common(1)[0]
            self.card_no = top_no
            self.card_name = names.get(top_no, res.card_name)
            self.confidence = max_conf[top_no]
            self.method = res.method
            self.match_source = res.match_source
        elif is_unknown_card_no(self.card_no):
            self.confidence = max(self.confidence, res.confidence)
            self.method = res.method
            self.match_source = res.match_source
            # 🤖 cardNo識別不可(UNK)でもOCRタイトル帯のカード名を保持してUI/オーバーレイへ出す
            if res.card_name and not self.card_name:
                self.card_name = res.card_name
        if res.ocr_raw:
            self.ocr_raw = res.ocr_raw
        self.last_infer_ms = res.infer_ms
        # 🤖 診断候補・理由を更新
        if res.metadata:
            if "candidates" in res.metadata:
                self.last_candidates = list(res.metadata["candidates"])
            if "reason" in res.metadata:
                self.last_reason = str(res.metadata["reason"])

    def stable_vote_count(self) -> int:
        return sum(1 for cno, _, _ in self.votes if cno == self.card_no)


def _crop_dhash(crop_bgr: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(cv2.resize(crop_bgr, (9, 8), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return (g[:, 1:] > g[:, :-1]).flatten()


class CardTracker:
    """Temporal IoU + centroid tracker keeping stable IDs #1..#N across video frames."""

    def __init__(self, max_tracks: int = 24, max_missed_frames: int = 8, ema_alpha: float = 0.55) -> None:
        self.max_tracks = max_tracks
        self.max_missed_frames = max_missed_frames
        self.ema_alpha = ema_alpha
        self._next_id = 1
        self.tracks: Dict[int, TrackState] = {}

    def reset(self) -> None:
        self.tracks.clear()
        self._next_id = 1

    def update(
        self,
        detections: List[DetectedCard],
        frame_id: int,
        image_w: int,
        image_h: int,
        is_still: bool = False,
    ) -> List[Tuple[TrackState, DetectedCard, bool]]:
        """
        Match detections to existing tracks.
        Returns list of (track_state, detection, needs_inference).
        """
        now = time.time()
        if is_still:
            self.tracks.clear()
            self._next_id = 1

        # Greedy optimal matching by combined IoU + normalized center distance
        pairs: List[Tuple[float, int, int]] = []
        diag = max(1.0, float(np.hypot(image_w, image_h)))
        for tid, tr in self.tracks.items():
            tc = _bbox_center(tr.bbox)
            for di, det in enumerate(detections):
                iou = _bbox_iou(tr.bbox, det.bbox)
                dc = _bbox_center(det.bbox)
                cdist = float(np.hypot(tc[0] - dc[0], tc[1] - dc[1])) / diag
                if iou >= 0.20 or cdist <= 0.08:
                    sim = iou * 0.75 + max(0.0, 1.0 - cdist * 8.0) * 0.25
                    pairs.append((sim, tid, di))

        pairs.sort(key=lambda x: x[0], reverse=True)
        matched_tids: set[int] = set()
        matched_dis: set[int] = set()
        assigned: List[Tuple[TrackState, DetectedCard, bool]] = []

        for sim, tid, di in pairs:
            if tid in matched_tids or di in matched_dis:
                continue
            matched_tids.add(tid)
            matched_dis.add(di)
            tr = self.tracks[tid]
            det = detections[di]
            new_hash = _crop_dhash(det.crop_bgr)
            hash_delta = float(np.mean(new_hash != tr.crop_dhash))

            # Smooth box/quad slightly to reduce jitter while reacting quickly to moves
            a = self.ema_alpha
            tr.quad = (a * det.quad + (1.0 - a) * tr.quad).astype(np.float32)
            tr.bbox = det.bbox
            tr.detect_score = det.score
            tr.rotation_deg = det.crop_rotation_deg
            tr.crop_dhash = new_hash
            tr.last_seen_frame = frame_id
            tr.last_seen_ts = now

            needs_infer = (
                is_still
                or (not tr.manual_override and is_unknown_card_no(tr.card_no) and (frame_id - tr.last_infer_frame) >= 2)  # 🤖 UNK統一
                or (not tr.manual_override and hash_delta > 0.22)
            )
            assigned.append((tr, det, needs_infer))

        # Create new tracks for unmatched detections
        for di, det in enumerate(detections):
            if di in matched_dis:
                continue
            tid = self._next_id
            self._next_id += 1
            tr = TrackState(
                track_id=tid,
                bbox=det.bbox,
                quad=det.quad.copy(),
                detect_score=det.score,
                rotation_deg=det.crop_rotation_deg,
                crop_dhash=_crop_dhash(det.crop_bgr),
                last_seen_frame=frame_id,
                last_seen_ts=now,
            )
            self.tracks[tid] = tr
            assigned.append((tr, det, True))

        # Prune stale tracks and enforce memory cap
        stale = [tid for tid, tr in self.tracks.items() if (frame_id - tr.last_seen_frame) > self.max_missed_frames]
        for tid in stale:
            self.tracks.pop(tid, None)
        while len(self.tracks) > self.max_tracks:
            oldest_tid = min(self.tracks.keys(), key=lambda k: self.tracks[k].last_seen_frame)
            self.tracks.pop(oldest_tid, None)

        # Keep order consistent with detection reading order
        order_map = {id(det): idx for idx, det in enumerate(detections)}
        assigned.sort(key=lambda item: order_map.get(id(item[1]), 0))
        return assigned
