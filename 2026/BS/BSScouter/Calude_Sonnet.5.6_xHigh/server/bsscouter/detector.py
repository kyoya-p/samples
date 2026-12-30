# 🤖[AI 生成 (Claude)]
"""定点カメラ向けカード検出。

机・カーペットなどの一様な背景を Lab 色空間の統計モデル (平均 + 共分散) で表し、
背景から外れた領域の凸包を四角形に当てはめる。学習済みモデル不要・CPU で数 ms。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Detection:
    quad: np.ndarray  # (4, 2) float32, 入力画像の画素座標, 左上寄りの点から時計回り
    score: float      # 外接矩形に対する充填率
    area_frac: float

    @property
    def center(self) -> tuple[float, float]:
        c = self.quad.mean(axis=0)
        return float(c[0]), float(c[1])


def order_quad(pts: np.ndarray) -> np.ndarray:
    """4 点を時計回り (画面座標) に並べ、x+y 最小の点を先頭にする。"""
    pts = np.asarray(pts, np.float32).reshape(4, 2)
    c = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]
    return np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0)


def quad_size(quad: np.ndarray) -> tuple[float, float]:
    """(上下辺の平均長, 左右辺の平均長)"""
    q = quad
    w = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
    h = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
    return float(w), float(h)


def _intersect(l1, l2) -> np.ndarray | None:
    (vx1, vy1, x1, y1), (vx2, vy2, x2, y2) = l1, l2
    den = vx1 * vy2 - vy1 * vx2
    if abs(den) < 1e-6:
        return None
    t = ((x2 - x1) * vy2 - (y2 - y1) * vx2) / den
    return np.array([x1 + t * vx1, y1 + t * vy1], np.float32)


def _fit_quad(hull: np.ndarray) -> np.ndarray:
    """凸包に直線を当てはめて四隅を求める。失敗時は最小外接矩形。"""
    rect = cv2.minAreaRect(hull)
    box = order_quad(cv2.boxPoints(rect))
    pts = hull.reshape(-1, 2).astype(np.float32)
    # 辺上の点を等間隔に補間 (凸包は頂点が粗いため)
    dense = []
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        n = max(1, int(np.linalg.norm(b - a) / 3))
        dense.append(a + (b - a) * (np.arange(n, dtype=np.float32)[:, None] / n))
    dense = np.vstack(dense)

    lines = []
    for i in range(4):
        a, b = box[i], box[(i + 1) % 4]
        ab = b - a
        length = float(np.linalg.norm(ab))
        if length < 1:
            return box
        u = ab / length
        rel = dense - a
        t = rel @ u
        d = np.abs(rel[:, 0] * u[1] - rel[:, 1] * u[0])
        short = min(quad_size(box))
        sel = dense[(t > length * 0.12) & (t < length * 0.88) & (d < short * 0.09)]
        if len(sel) < 6:
            return box
        lines.append(cv2.fitLine(sel, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel())

    corners = []
    for i in range(4):
        p = _intersect(lines[i - 1], lines[i])
        if p is None or np.linalg.norm(p - box[i]) > min(quad_size(box)) * 0.25:
            return box
        corners.append(p)
    return order_quad(np.array(corners))


class CardDetector:
    def __init__(
        self,
        work_long_side: int = 640,
        threshold: float = 3.0,
        bg_refresh: int = 10,
        min_area_frac: float = 0.004,
        max_area_frac: float = 0.5,
        aspect_range: tuple[float, float] = (1.15, 1.8),
        min_fill: float = 0.78,
    ) -> None:
        self.work_long_side = work_long_side
        self.threshold = threshold
        self.bg_refresh = max(1, bg_refresh)
        self.min_area_frac = min_area_frac
        self.max_area_frac = max_area_frac
        self.aspect_range = aspect_range
        self.min_fill = min_fill
        self._bg: tuple[np.ndarray, tuple[int, int]] | None = None  # (変換行列, 作業サイズ)
        self._age = 0

    def reset(self) -> None:
        self._bg = None
        self._age = 0

    def _background_transform(self, lab: np.ndarray) -> np.ndarray:
        sample = lab[::4, ::4].reshape(-1, 3).astype(np.float32)
        med = np.median(sample, axis=0)
        near = sample[np.linalg.norm(sample - med, axis=1) < 25]
        if len(near) < 64:
            near = sample
        mean = near.mean(axis=0)
        cov = np.cov((near - mean).T) + np.eye(3) * 4.0
        chol = np.linalg.cholesky(np.linalg.inv(cov)).astype(np.float32)
        m = chol.T
        return np.hstack([m, (-m @ mean)[:, None]]).astype(np.float32)

    def _mask(self, small: np.ndarray) -> np.ndarray:
        lab = cv2.cvtColor(cv2.GaussianBlur(small, (5, 5), 0), cv2.COLOR_BGR2LAB)
        size = (small.shape[1], small.shape[0])
        if self._bg is None or self._bg[1] != size or self._age >= self.bg_refresh:
            self._bg = (self._background_transform(lab), size)
            self._age = 0
        self._age += 1
        y = cv2.transform(lab.astype(np.float32), self._bg[0])
        c0, c1, c2 = cv2.split(y)
        sq = cv2.multiply(c0, c0)
        cv2.accumulateSquare(c1, sq)
        cv2.accumulateSquare(c2, sq)
        mask = cv2.compare(sq, float(self.threshold**2), cv2.CMP_GT)
        long_side = max(size)
        k_open = max(3, int(round(long_side / 320)) | 1)
        k_close = max(5, int(round(long_side / 130)) | 1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k_open, k_open), np.uint8))
        return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k_close, k_close), np.uint8))

    def detect(self, bgr: np.ndarray) -> list[Detection]:
        h, w = bgr.shape[:2]
        scale = min(1.0, self.work_long_side / max(h, w))
        small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else bgr
        sh, sw = small.shape[:2]
        frame_area = float(sh * sw)
        contours, _ = cv2.findContours(self._mask(small), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        found: list[Detection] = []
        for cnt in contours:
            if cv2.contourArea(cnt) < frame_area * self.min_area_frac * 0.5:
                continue
            hull = cv2.convexHull(cnt)
            area = cv2.contourArea(hull)
            frac = area / frame_area
            if not self.min_area_frac <= frac <= self.max_area_frac:
                continue
            (_, _), (rw, rh), _ = cv2.minAreaRect(hull)
            if min(rw, rh) < 12:
                continue
            aspect = max(rw, rh) / min(rw, rh)
            fill = area / (rw * rh)
            solidity = cv2.contourArea(cnt) / max(area, 1.0)
            if not (self.aspect_range[0] <= aspect <= self.aspect_range[1]):
                continue
            if fill < self.min_fill or solidity < 0.7:
                continue
            x, y, bw, bh = cv2.boundingRect(hull)
            touched = (x <= 1) + (y <= 1) + (x + bw >= sw - 1) + (y + bh >= sh - 1)
            if touched >= 3:  # 床や机の縁などフレーム端にまたがる領域
                continue
            quad = _fit_quad(hull) / scale
            quad[:, 0] = np.clip(quad[:, 0], 0, w - 1)
            quad[:, 1] = np.clip(quad[:, 1], 0, h - 1)
            found.append(Detection(quad=quad.astype(np.float32), score=float(min(fill, 1.0)), area_frac=float(frac)))
        if len(found) >= 3:  # カードは同寸なので、面積が中央値から大きく外れる領域は除外
            med = float(np.median([d.area_frac for d in found]))
            found = [d for d in found if med / 3 <= d.area_frac <= med * 3]
        return reading_order(found)


def reading_order(dets: list[Detection]) -> list[Detection]:
    """上の段から下へ、段内は左から右へ並べる (画像 1,2,...6 の番号順)。"""
    if not dets:
        return []
    heights = [quad_size(d.quad)[1] for d in dets]
    row_gap = float(np.median(heights)) * 0.5
    rows: list[list[Detection]] = []
    for d in sorted(dets, key=lambda d: d.center[1]):
        if rows and d.center[1] - np.mean([x.center[1] for x in rows[-1]]) < row_gap:
            rows[-1].append(d)
        else:
            rows.append([d])
    return [d for row in rows for d in sorted(row, key=lambda d: d.center[0])]
