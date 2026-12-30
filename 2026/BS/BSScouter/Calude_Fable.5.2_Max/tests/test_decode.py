# 🤖 AI 作成 (Claude Fable 5.2): 受け取った画像の展開の試験 (縮小しながらの展開・EXIF の向き・壊れた画像)
"""Android のスチルは「回転していない JPEG + EXIF の向き」で届くので、サーバ側で正立させる必要がある。"""
from __future__ import annotations

import io

import cv2
import numpy as np
import pytest
from PIL import Image

from bscs.server import decode_image
from scenes import encode_jpeg


def upright_scene(w: int = 600, h: int = 800) -> np.ndarray:
    """左上が赤、右下が青の縦長の画像 (BGR)。"""
    img = np.full((h, w, 3), 128, np.uint8)
    img[: h // 4, : w // 4] = (0, 0, 255)
    img[-h // 4:, -w // 4:] = (255, 0, 0)
    return img


def with_exif(bgr: np.ndarray, orientation: int) -> bytes:
    """EXIF の向きを付けた JPEG。画素は回転していない状態で保存する。"""
    exif = Image.Exif()
    exif[0x0112] = orientation
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).save(buf, "JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


def looks_upright(img: np.ndarray) -> bool:
    h, w = img.shape[:2]
    tl = img[h // 16, w // 16].astype(int)
    br = img[h - h // 16, w - w // 16].astype(int)
    return bool(h > w and tl[2] > 200 and tl[0] < 60 and br[0] > 200 and br[2] < 60)


@pytest.mark.parametrize("orientation, stored", [
    (1, lambda im: im),
    (6, lambda im: cv2.rotate(im, cv2.ROTATE_90_COUNTERCLOCKWISE)),    # 表示時に時計回り 90 度 (端末を縦に持って撮影)
    (8, lambda im: cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE)),
    (3, lambda im: cv2.rotate(im, cv2.ROTATE_180)),
])
@pytest.mark.parametrize("max_long", [4096, 800, 300, 150])               # 150: 展開時に 1/4 へ縮小する経路
def test_exif_orientation_is_applied(orientation, stored, max_long):
    data = with_exif(stored(upright_scene()), orientation)
    img = decode_image(data, max_long)
    assert img is not None
    assert looks_upright(img), f"向き {orientation} が正立していない: {img.shape}"
    assert max(img.shape[:2]) <= max(max_long * 1.05, 1)
    if max_long >= 800:
        assert img.shape[:2] == (800, 600)


def test_large_images_are_reduced_while_decoding():
    big = np.random.default_rng(0).integers(0, 255, (3000, 2000, 3), dtype=np.uint8)
    img = decode_image(encode_jpeg(big, 80), 960)
    assert img.shape[0] <= 1008 and img.shape[1] <= 672 and img.shape[0] >= 900
    same = decode_image(encode_jpeg(big[:900, :600], 80), 960)
    assert same.shape[:2] == (900, 600)                                  # 小さい画像は拡大しない


def test_png_and_webp_are_accepted():
    img = upright_scene(300, 400)
    for ext in (".png", ".webp"):
        ok, buf = cv2.imencode(ext, img)
        assert ok
        out = decode_image(buf.tobytes(), 960)
        assert out.shape[:2] == (400, 300) and looks_upright(out)


@pytest.mark.parametrize("data", [b"", b"not an image", b"\xff\xd8\xff\xe0" + b"\0" * 64, b"GIF89a" + b"\0" * 64])
def test_broken_or_unsupported_data_gives_none(data):
    assert decode_image(data, 960) is None


def test_truncated_jpeg_does_not_crash():
    data = encode_jpeg(upright_scene(), 90)
    out = decode_image(data[: len(data) // 2], 960)
    assert out is None or out.shape[:2] == (800, 600)                    # 途中で切れた画像: 読めた分だけ返すか None
