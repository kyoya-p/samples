# 🤖 AI 作成 (Claude Fable 5.2): 試験用の合成画像 (机・カード・カタログにない偽カード)
from __future__ import annotations

import cv2
import numpy as np

from bscs.detect import CARD_ASPECT


def table(w: int = 720, h: int = 960, seed: int = 0) -> np.ndarray:
    """照明むらと細かい模様のある机。"""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    shade = 150 + 25 * (xx / w) - 20 * (yy / h)
    img = np.stack([shade * 0.75, shade * 0.9, shade], axis=-1)
    img += rng.normal(0, 3.0, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def card_corners(cx: float, cy: float, short: float, angle_deg: float = 0.0) -> np.ndarray:
    """カードの 4 隅 (左上から時計回り)。short は短辺の長さ (px)。"""
    long = short * CARD_ASPECT
    base = np.array([[-short / 2, -long / 2], [short / 2, -long / 2], [short / 2, long / 2], [-short / 2, long / 2]], np.float32)
    a = np.deg2rad(angle_deg)
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]], np.float32)
    return base @ rot.T + np.array([cx, cy], np.float32)


def paint_card(img: np.ndarray, corners: np.ndarray, top=(40, 60, 200), bottom=(200, 80, 40)) -> None:
    """上半分と下半分で色の違うカードを描く (向きの確認用)。"""
    mid_r = (corners[1] + corners[2]) / 2
    mid_l = (corners[0] + corners[3]) / 2
    cv2.fillConvexPoly(img, np.round(np.array([corners[0], corners[1], mid_r, mid_l])).astype(np.int32), top, cv2.LINE_AA)
    cv2.fillConvexPoly(img, np.round(np.array([mid_l, mid_r, corners[2], corners[3]])).astype(np.int32), bottom, cv2.LINE_AA)


def paste_image(bg: np.ndarray, card: np.ndarray, corners: np.ndarray) -> None:
    """カード画像を、机の画像の 4 隅の位置へ貼る。"""
    h, w = card.shape[:2]
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    m = cv2.getPerspectiveTransform(src, corners.astype(np.float32))
    size = (bg.shape[1], bg.shape[0])
    warped = cv2.warpPerspective(card, m, size, flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), m, size, flags=cv2.INTER_LINEAR)
    bg[mask > 127] = warped[mask > 127]


def fake_card(seed: int = 0, w: int = 400, h: int = 559) -> np.ndarray:
    """カタログにないカード (色のむら + 図形 + 枠)。未識別 (UNK) になるべき入力。"""
    rng = np.random.default_rng(seed)
    low = rng.integers(0, 255, (7, 5, 3), dtype=np.uint8)
    img = cv2.resize(low, (w, h), interpolation=cv2.INTER_CUBIC)
    for _ in range(6):
        color = tuple(int(v) for v in rng.integers(0, 255, 3))
        center = (int(rng.integers(40, w - 40)), int(rng.integers(40, h - 40)))
        if rng.random() < 0.5:
            cv2.circle(img, center, int(rng.integers(20, 70)), color, -1, cv2.LINE_AA)
        else:
            size = (int(rng.integers(30, 120)), int(rng.integers(20, 80)))
            cv2.rectangle(img, center, (center[0] + size[0], center[1] + size[1]), color, -1)
    cv2.rectangle(img, (0, 0), (w - 1, h - 1), (30, 30, 30), 14)
    cv2.rectangle(img, (24, int(h * 0.72)), (w - 24, h - 30), (235, 235, 225), -1)
    return img


def encode_jpeg(img: np.ndarray, quality: int = 88) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return buf.tobytes()
