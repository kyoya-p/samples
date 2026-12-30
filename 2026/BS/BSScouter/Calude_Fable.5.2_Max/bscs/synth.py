# 🤖 AI 作成 (Claude Fable 5.2): 合成劣化 (公式画像から「カメラで撮った切り出し」を模擬する)。評価とテスト用
"""公式カード画像に、撮影で起きる劣化を加える。

余白 (スリーブ)・四隅のずれ・低解像度・ぼけ・コントラスト低下・色かぶり・照り返し・雑音・JPEG 圧縮。
実写の代わりにはならないが、全カードに対する誤認識の傾向を調べられる。
"""
from __future__ import annotations

import cv2
import numpy as np


def degrade(im: np.ndarray, rng: np.random.Generator, level: float = 1.0) -> np.ndarray:
    """カード画像 (BGR) を劣化させ、同じ大きさで返す。level で強さを変える (1.0 が標準)。"""
    h, w = im.shape[:2]
    # 1) スリーブや紙の余白: カードが切り出しより少し小さく、ずれている
    pad = rng.uniform(0, 0.07) * level
    kind = rng.choice(["black", "white", "none"], p=[0.4, 0.3, 0.3])
    canvas = im.copy()
    if kind != "none" and pad > 0.005:
        s = 1 - pad
        nw, nh = int(w * s), int(h * s)
        small = cv2.resize(im, (nw, nh), interpolation=cv2.INTER_AREA)
        canvas = np.full_like(im, 15 if kind == "black" else 235)
        ox = int(rng.integers(0, w - nw + 1))
        oy = int(rng.integers(0, h - nh + 1))
        canvas[oy:oy + nh, ox:ox + nw] = small
    # 2) 四隅のずれ (検出の誤差・遠近)
    j = 0.035 * level
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = (src + rng.uniform(-j, j, (4, 2)) * [w, h]).astype(np.float32)
    out = cv2.warpPerspective(canvas, cv2.getPerspectiveTransform(src, dst), (w, h), flags=cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REPLICATE)
    # 3) 低解像度 + ぼけ
    sw = int(rng.uniform(100, 200))
    sh = int(sw * h / w)
    out = cv2.resize(out, (sw, sh), interpolation=cv2.INTER_AREA)
    out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.4, 1.3))
    f = out.astype(np.float32) / 255.0
    # 4) 色: コントラスト低下・黒浮き・彩度低下・色かぶり・ガンマ
    f = f * rng.uniform(0.55, 0.95) + rng.uniform(0.03, 0.22) * level
    gray = f.mean(2, keepdims=True)
    f = gray + (f - gray) * rng.uniform(0.55, 1.0)
    f = f * rng.uniform(0.9, 1.1, (1, 1, 3))
    f = np.clip(f, 0, 1) ** rng.uniform(0.8, 1.25)
    # 5) 照り返し (白い斑)
    if rng.random() < 0.5 * level:
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        cx, cy = rng.uniform(0, sw), rng.uniform(0, sh)
        r = rng.uniform(0.12, 0.35) * sw
        blob = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r)) * rng.uniform(0.15, 0.5)
        f = f + blob[..., None]
    # 6) 雑音 + JPEG 圧縮
    f = f + rng.normal(0, 0.015, f.shape)
    out = (np.clip(f, 0, 1) * 255).astype(np.uint8)
    ok, enc = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, int(rng.uniform(45, 85))])
    if ok:
        out = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)
