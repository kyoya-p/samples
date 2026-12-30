# 🤖 AI生成 (Claude Opus 5.6): フレーム間のカード追跡と識別結果の保持
"""識別は重いので、カードが現れた時・見た目が変わった時だけ行い、以後は追跡で No を引き継ぐ。"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

from .detect import Detection, order_quad, quad_dims, quad_iou

LOOK_W, LOOK_H = 24, 34

# 識別状態
PENDING, UNKNOWN, TENTATIVE, IDENTIFIED, VERIFIED, CONFIRMED = "pending", "unknown", "tentative", "identified", "verified", "confirmed"
# 🤖 AI 追記 (2026-12-29): app.md の出力項目 cardNo。識別できていないカードは UNK (内部の no は従来どおり None)
UNK = "UNK"


@dataclass(eq=False)      # 配列を持つため内容比較は不可。同一物かどうかで比べる
class Track:
    id: int
    quad: np.ndarray
    first: float
    last: float
    hits: int = 1
    miss: int = 0
    clipped: bool = False
    slot: int = 0
    status: str = PENDING
    no: str | None = None
    name: str = ""
    conf: float = 0.0
    sources: list = field(default_factory=list)
    look: np.ndarray | None = None       # 識別した時の見た目
    look_bad: int = 0
    inflight: bool = False
    attempts: int = 0
    next_try: float = 0.0
    gen: int = 0                          # 差し替え検知で増え、古い識別結果を捨てる
    history: deque = field(default_factory=lambda: deque(maxlen=8))
    # 🤖 AI 追記 (2026-12-30): P2 ライブ遮蔽保持 (別カードが上に重なった間は No を保持し、離れた時に再確認)
    occluded: bool = False
    occluded_since: float = 0.0

    def public(self) -> dict:
        w, h = quad_dims(self.quad)
        # 🤖 AI 修正 (2026-12-29/30): cardNo と occluded を追加
        return {"slot": self.slot, "track": self.id, "gen": self.gen, "cardNo": self.no or UNK, "no": self.no, "name": self.name, "status": self.status,
                "conf": round(self.conf, 3), "sources": self.sources, "clipped": self.clipped, "occluded": self.occluded,
                "quad": [[round(float(x), 1), round(float(y), 1)] for x, y in self.quad],
                "card_px": round(h), "attempts": self.attempts}


def look_of(img: np.ndarray, quad: np.ndarray) -> np.ndarray:
    dst = np.float32([[0, 0], [LOOK_W, 0], [LOOK_W, LOOK_H], [0, LOOK_H]])
    g = cv2.warpPerspective(img, cv2.getPerspectiveTransform(quad.astype(np.float32), dst), (LOOK_W, LOOK_H), flags=cv2.INTER_LINEAR)
    return cv2.GaussianBlur(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY), (3, 3), 0).astype(np.float32)


def look_corr(a: np.ndarray, b: np.ndarray) -> float:
    a = a - a.mean(); b = b - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


class Tracker:
    def __init__(self, params: dict):
        self.p = params
        self.tracks: list[Track] = []
        self.seq = 0

    def update(self, dets: list[Detection], small: np.ndarray, scale: float, now: float, on_swap=None) -> list[Track]:
        """small/scale: 検出に使った縮小画像 (見た目の変化確認用)。"""
        pairs = []
        for ti, t in enumerate(self.tracks):
            size = quad_dims(t.quad)[0]
            for di, d in enumerate(dets):
                iou = quad_iou(t.quad, d.quad)
                dist = float(np.hypot(*(t.quad.mean(0) - d.quad.mean(0)))) / max(size, 1)
                if iou > 0.2 or dist < 0.45:
                    pairs.append((iou - dist * 0.5, ti, di))
        def _covered_by(q_base: np.ndarray, q_other: np.ndarray) -> bool:
            if quad_iou(q_base, q_other) >= 0.12:
                return True
            area = float(cv2.contourArea(q_base.astype(np.float32)))
            if area <= 1.0:
                return False
            inter = float(cv2.intersectConvexConvex(q_base.astype(np.float32), q_other.astype(np.float32))[0])
            return inter / area >= 0.25

        occ_keep = float(self.p.get("occluded_keep_s", 12.0))
        used_t, used_d = set(), set()
        matched_det: dict[int, int] = {}
        for _, ti, di in sorted(pairs, reverse=True):
            if ti in used_t or di in used_d:
                continue
            t, d = self.tracks[ti], dets[di]
            # 🤖 AI 追記 (2026-12-30): P2.1 識別済みカードに別カードが部分重なりした単一枠を「移動」と誤認せず、下側を遮蔽保持して上側を新規追跡
            iou_td = quad_iou(t.quad, d.quad)
            if (t.no and t.look is not None and not t.inflight and iou_td < 0.65
                    and look_corr(look_of(small, _align(d.quad, t.quad) * scale), t.look) < self.p["swap_corr"]):
                continue
            used_t.add(ti); used_d.add(di); matched_det[ti] = di
            q = _align(d.quad, t.quad)
            jump = np.abs(q - t.quad).max() > 0.08 * quad_dims(q)[1]
            t.quad = q if jump else (0.5 * t.quad + 0.5 * q).astype(np.float32)
            t.last, t.hits, t.miss, t.clipped = now, t.hits + 1, 0, d.clipped
            # 🤖 AI 追記 (2026-12-30): 他カードが重なっている間は見た目変化による No 消去を抑制
            covered = bool(t.no) and any(
                dj != di and _covered_by(t.quad, d2.quad) for dj, d2 in enumerate(dets)
            )
            if covered:
                if not t.occluded:
                    t.occluded_since = now
                t.occluded, t.look_bad = True, 0
            else:
                t.occluded, t.occluded_since = False, 0.0
                if t.look is not None and not t.inflight:
                    c = look_corr(look_of(small, t.quad * scale), t.look)
                    t.look_bad = t.look_bad + 1 if c < self.p["swap_corr"] else 0
                    if t.look_bad >= self.p["swap_frames"]:
                        if on_swap:
                            on_swap(t, c)
                        t.status, t.no, t.name, t.conf, t.sources = PENDING, None, "", 0.0, []
                        t.look, t.look_bad, t.attempts, t.next_try, t.gen = None, 0, 0, 0.0, t.gen + 1
        for ti, t in enumerate(self.tracks):
            if ti not in used_t:
                t.miss += 1
                # 🤖 AI 追記 (2026-12-30): 識別済みカードが別カードに完全に覆われて未検出になった場合も遮蔽中として保持
                if t.no and t.hits >= self.p["min_hits"] and any(_covered_by(t.quad, d.quad) for d in dets):
                    if not t.occluded:
                        t.occluded_since = now
                    t.occluded, t.look_bad = True, 0
                elif t.occluded:
                    # 上側カードが移動したのに下側カードも消えていた場合は速やかに失効させ残留を防ぐ
                    t.occluded, t.occluded_since = False, 0.0
                    t.last = min(t.last, now - self.p["keep_s"] * 0.5)
        self.tracks = [
            t for t in self.tracks
            if (t.occluded and now - t.occluded_since <= occ_keep)
            or (now - t.last <= (self.p["keep_s"] if t.hits >= self.p["min_hits"] else 0.35))
        ]
        for di, d in enumerate(dets):
            if di not in used_d:
                self.seq += 1
                self.tracks.append(Track(self.seq, d.quad.copy(), now, now, clipped=d.clipped))
        self._slots()
        return self.visible()

    def visible(self) -> list[Track]:
        return sorted((t for t in self.tracks if t.hits >= self.p["min_hits"]), key=lambda t: t.slot)

    def _slots(self):
        """画面の左上から右下へ、行ごとに 1,2,...6 と番号を振る。"""
        for i, t in enumerate(reading_order([t for t in self.tracks if t.hits >= self.p["min_hits"]], lambda t: t.quad), 1):
            t.slot = i


def reading_order(items, quad_of):
    items = sorted(items, key=lambda t: float(quad_of(t)[:, 1].mean()))
    rows: list[list] = []
    for t in items:
        q = quad_of(t); cy = float(q[:, 1].mean()); hgt = float(np.ptp(q[:, 1]))
        if rows and cy - float(np.mean([quad_of(o)[:, 1].mean() for o in rows[-1]])) < 0.5 * hgt:
            rows[-1].append(t)
        else:
            rows.append([t])
    return [t for r in rows for t in sorted(r, key=lambda t: float(quad_of(t)[:, 0].mean()))]


def _align(q: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """頂点の開始位置を直前フレームに合わせる (向きの反転によるちらつき防止)。"""
    q = order_quad(q)
    return min((np.roll(q, k, 0) for k in range(4)), key=lambda c: float(np.abs(c - ref).sum())).astype(np.float32)
