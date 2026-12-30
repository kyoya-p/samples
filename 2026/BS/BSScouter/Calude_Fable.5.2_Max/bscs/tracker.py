# 🤖 AI 作成 (Claude Fable 5.2): カードの追跡 (フレーム間の対応づけと位置の平滑化)
"""検出したカードをフレーム間で対応づける。

カメラが動くと全カードが同じ向きに動くので、まず全体の移動量を見積もってから
最近傍で対応づける。追跡があるので、識別結果を複数フレームで平均でき、
重い認識 (埋め込み・OCR・LLM) を毎フレーム実行しなくて済む。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .detect import Candidate, align_corners, quad_metrics


@dataclass
class Track:
    id: int
    outer: np.ndarray                   # (4, 2) 元画像座標。背景から分離した領域。平滑化済み
    inner: np.ndarray | None = None     # スリーブ内のカード本体 (検出できたとき)
    inner_age: int = 0                  # inner を最後に検出してからのフレーム数
    hits: int = 1
    misses: int = 0
    born: float = 0.0
    last_seen: float = 0.0
    matched: bool = True                # このフレームで検出と対応したか
    state: dict = field(default_factory=dict)   # 識別側が使う領域 (類似度の移動平均など)

    @property
    def center(self) -> np.ndarray:
        return self.outer.mean(axis=0)

    @property
    def short_side(self) -> float:
        return quad_metrics(self.outer)[2]

    def quads(self) -> list[np.ndarray]:
        """識別で試す四角形 (0: 内側があれば内側、最後: 外側)。"""
        return [self.inner, self.outer] if self.inner is not None else [self.outer]


class Tracker:
    def __init__(self, max_misses: int = 6, smooth: float = 0.6, gate: float = 0.75, inner_keep: int = 8):
        self.max_misses = max_misses
        self.smooth = smooth          # 検出位置へ寄せる割合 (1 で平滑化なし)
        self.gate = gate              # 対応づけの距離上限 (カード短辺に対する比)
        self.inner_keep = inner_keep  # 内側の四角形を検出なしで保持するフレーム数
        self.tracks: list[Track] = []
        self._next_id = 1
        self.last_shift = np.zeros(2, np.float32)

    def reset(self) -> None:
        self.tracks = []
        self.last_shift = np.zeros(2, np.float32)

    def update(self, cands: list[Candidate], frame_size: tuple[int, int], now: float) -> list[Track]:
        """検出結果で追跡を更新し、有効な追跡の一覧を返す。frame_size は (幅, 高さ)。"""
        tracks = self.tracks
        for t in tracks:
            t.matched = False
        assigned: dict[int, int] = {}
        shift = np.zeros(2, np.float32)
        if tracks and cands:
            t_centers = np.array([t.center for t in tracks], np.float32)
            c_centers = np.array([c.center for c in cands], np.float32)
            dist = np.linalg.norm(c_centers[:, None] - t_centers[None], axis=2)
            # 全体の移動量: 各検出の最近傍との差の中央値 (カメラの動きを打ち消す)
            nn = dist.argmin(axis=1)
            shift = np.median(c_centers - t_centers[nn], axis=0).astype(np.float32)
            sizes = np.array([t.short_side for t in tracks], np.float32)
            if float(np.linalg.norm(shift)) > float(np.median(sizes)) * 1.5:
                shift = np.zeros(2, np.float32)
            dist = np.linalg.norm(c_centers[:, None] - (t_centers + shift)[None], axis=2)
            used_t: set[int] = set()
            for ci in np.argsort(dist.min(axis=1)):
                for ti in np.argsort(dist[ci]):
                    if int(ti) in used_t:
                        continue
                    if dist[ci, ti] <= self.gate * sizes[ti]:
                        assigned[int(ci)] = int(ti)
                        used_t.add(int(ti))
                    break
        self.last_shift = shift
        matched_tracks = set(assigned.values())
        for ti, t in enumerate(tracks):
            if ti not in matched_tracks:
                # 検出できなかった追跡は全体の動きで運ぶ (画面端で切れたカードなど)
                t.outer = t.outer + shift
                if t.inner is not None:
                    t.inner = t.inner + shift
                t.misses += 1
        for ci, ti in assigned.items():
            self._apply(tracks[ti], cands[ci], shift, now)

        w, h = frame_size
        kept = []
        for t in tracks:
            cx, cy = t.center
            inside = -0.1 * w <= cx <= 1.1 * w and -0.1 * h <= cy <= 1.1 * h
            if t.misses <= self.max_misses and inside:
                kept.append(t)
        for ci, c in enumerate(cands):
            if ci in assigned:
                continue
            outer = c.outer.astype(np.float32)
            inner = None if c.inner is None else align_corners(c.inner.astype(np.float32), outer)
            kept.append(Track(id=self._next_id, outer=outer, inner=inner, born=now, last_seen=now))
            self._next_id += 1
        self.tracks = kept
        return kept

    def _apply(self, t: Track, c: Candidate, shift: np.ndarray, now: float) -> None:
        a = self.smooth
        pred = t.outer + shift
        outer = align_corners(c.outer.astype(np.float32), pred)
        t.outer = pred + a * (outer - pred)
        if c.inner is not None:
            if t.inner is None:
                t.inner = align_corners(c.inner.astype(np.float32), t.outer)
            else:
                pred_in = t.inner + shift
                inner = align_corners(c.inner.astype(np.float32), pred_in)
                t.inner = pred_in + a * (inner - pred_in)
            t.inner_age = 0
        elif t.inner is not None:
            t.inner = t.inner + shift
            t.inner_age += 1
            if t.inner_age > self.inner_keep:
                t.inner = None
        t.hits += 1
        t.misses = 0
        t.matched = True
        t.last_seen = now
