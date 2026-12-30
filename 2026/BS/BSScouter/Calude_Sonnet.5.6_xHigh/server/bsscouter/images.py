# 🤖[AI 生成 (Claude)]
"""受信画像の検査と符号化。復号前に寸法を確かめてメモリ枯渇を防ぐ。"""

from __future__ import annotations

import struct

import cv2
import numpy as np

MAX_PIXELS = 40_000_000
MAX_BYTES = 16 * 1024 * 1024


class BadImage(ValueError):
    pass


def image_size(data: bytes) -> tuple[int, int]:
    """JPEG / PNG ヘッダーから (幅, 高さ) を読む。"""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker == 0xFF:
                i += 1
                continue
            if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + length
    raise BadImage("JPEG または PNG ではありません")


def decode(data: bytes) -> np.ndarray:
    if not data:
        raise BadImage("本文が空です")
    if len(data) > MAX_BYTES:
        raise BadImage("画像が大きすぎます")
    w, h = image_size(data)
    if w < 32 or h < 32 or w * h > MAX_PIXELS:
        raise BadImage(f"扱えない寸法です: {w}x{h}")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise BadImage("画像を復号できません")
    return img


def encode_jpeg(image: np.ndarray, quality: int = 80) -> bytes:
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise BadImage("JPEG 化に失敗しました")
    return buf.tobytes()
