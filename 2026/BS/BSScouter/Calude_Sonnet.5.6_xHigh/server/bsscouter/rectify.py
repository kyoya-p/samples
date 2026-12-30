# 🤖[AI 生成 (Claude)]
"""検出した四角形を縦向きのカード画像へ射影変換する。"""

from __future__ import annotations

import cv2
import numpy as np

from .detector import order_quad, quad_size

CARD_ASPECT = 63 / 88  # 幅 / 高さ


def rectify(image: np.ndarray, quad: np.ndarray, long_side: int | None = None) -> np.ndarray:
    """縦向き画像を返す。上下 (180 度) の向きは呼び出し側が両方試す。

    long_side を省略すると、元画像での解像度を保つ (504〜1400 px に制限)。
    """
    q = order_quad(quad)
    w, h = quad_size(q)
    if w > h:  # 画像内で横向き -> 時計回りに起こす
        q = np.roll(q, 1, axis=0)
        w, h = h, w
    if long_side is None:
        long_side = int(np.clip(h, 504, 1400))
    dh = long_side
    dw = int(round(dh * CARD_ASPECT))
    dst = np.float32([[0, 0], [dw - 1, 0], [dw - 1, dh - 1], [0, dh - 1]])
    interp = cv2.INTER_CUBIC
    if h > dh * 2:  # 大きく縮小する場合は先に間引いてエイリアスを避ける
        # 写真全体ではなくカード周辺だけを切り出して縮小する
        x0, y0 = np.maximum(np.floor(q.min(axis=0)).astype(int) - 4, 0)
        x1, y1 = np.ceil(q.max(axis=0)).astype(int) + 5
        s = dh * 1.5 / h
        image = cv2.resize(image[y0:y1, x0:x1], None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        q = (q - (x0, y0)) * s
        interp = cv2.INTER_LINEAR
    m = cv2.getPerspectiveTransform(q.astype(np.float32), dst)
    return cv2.warpPerspective(image, m, (dw, dh), flags=interp, borderMode=cv2.BORDER_REPLICATE)


def flip180(card: np.ndarray) -> np.ndarray:
    return cv2.rotate(card, cv2.ROTATE_180)


def sharpness(card: np.ndarray) -> float:
    g = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_32F).var())
