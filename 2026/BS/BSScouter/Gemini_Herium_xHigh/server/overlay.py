from __future__ import annotations

import time
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .recognizers.base import is_unknown_card_no  # 🤖 UNK判定統一
from .schemas import RecognizedCardOut

_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\meiryob.ttc",
    r"C:\Windows\Fonts\BIZ-UDGothicB.ttc",
    r"C:\Windows\Fonts\YuGothB.ttc",
    r"C:\Windows\Fonts\msgothic.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in _FONT_CANDIDATES:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _color_for_card(card: RecognizedCardOut) -> Tuple[int, int, int]:
    """RGB color coding by identification confidence."""
    if is_unknown_card_no(card.card_no):  # 🤖 UNK判定統一
        return (245, 158, 11)  # Amber
    if card.confidence >= 0.80:
        return (34, 197, 94)  # Emerald green
    return (56, 189, 248)  # Sky blue


def render_overlay(
    image_bgr: np.ndarray,
    cards: List[RecognizedCardOut],
    fps: float,
    active_model: str,
    detect_ms: float,
    infer_ms_per_card: float,
    max_output_long: int = 1600,
    mode: str = "live",  # 🤖 撮影モード (live / still) をHUDに表示
) -> Tuple[np.ndarray, float]:
    """Draw oriented card quads, #index badges, BS card numbers, Japanese names, and HUD onto image."""
    t0 = time.perf_counter()
    orig_h, orig_w = image_bgr.shape[:2]
    scale = min(1.0, max_output_long / float(max(orig_h, orig_w)))
    if scale < 1.0:
        canvas = cv2.resize(
            image_bgr,
            (int(round(orig_w * scale)), int(round(orig_h * scale))),
            interpolation=cv2.INTER_AREA,
        )
    else:
        canvas = image_bgr.copy()

    ch, cw = canvas.shape[:2]
    stroke_w = max(2, int(round(min(ch, cw) / 260)))

    # Draw semi-transparent polygons with OpenCV first (very fast)
    poly_layer = canvas.copy()
    for card in cards:
        col_rgb = _color_for_card(card)
        col_bgr = (col_rgb[2], col_rgb[1], col_rgb[0])
        pts = np.round(np.array(card.quad, dtype=np.float32) * scale).astype(np.int32)
        cv2.polylines(poly_layer, [pts], True, col_bgr, stroke_w, cv2.LINE_AA)
    cv2.addWeighted(poly_layer, 0.92, canvas, 0.08, 0, canvas)

    # Render crisp Japanese text labels via PIL
    pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img, "RGBA")

    font_size = max(14, int(round(min(ch, cw) / 38)))
    small_size = max(11, int(round(font_size * 0.78)))
    font_main = _load_font(font_size)
    font_sub = _load_font(small_size)

    for card in cards:
        col_rgb = _color_for_card(card)
        bx, by, bw, bh = [int(round(v * scale)) for v in card.bbox]
        label_top = f"#{card.index}  {card.card_no}"
        sub_parts = []
        if card.card_name:
            sub_parts.append(card.card_name)
        if not is_unknown_card_no(card.card_no):  # 🤖 UNK時はカード名のみまたは方式を明示
            sub_parts.append(f"{card.confidence * 100:.0f}%")
        label_sub = "  ".join(sub_parts) if sub_parts else f"({card.method})"

        tb1 = draw.textbbox((0, 0), label_top, font=font_main)
        tb2 = draw.textbbox((0, 0), label_sub, font=font_sub)
        h1 = tb1[3] - tb1[1]
        h2 = tb2[3] - tb2[1]
        tw = max(tb1[2] - tb1[0], tb2[2] - tb2[0]) + 22
        th = h1 + h2 + 24

        lx = max(4, min(cw - tw - 4, bx + 4))
        ly = max(4, by + 4)

        # Dark frosted badge for readability on foil cards and sleeves
        draw.rounded_rectangle(
            [lx, ly, lx + tw, ly + th],
            radius=8,
            fill=(15, 23, 42, 222),
            outline=(col_rgb[0], col_rgb[1], col_rgb[2], 255),
            width=max(1, stroke_w // 2),
        )
        draw.text((lx + 11, ly + 6 - tb1[1]), label_top, font=font_main, fill=(248, 250, 252, 255))
        draw.text(
            (lx + 11, ly + 14 + h1 - tb2[1]),
            label_sub,
            font=font_sub,
            fill=(col_rgb[0], col_rgb[1], col_rgb[2], 255),
        )

    # Compact HUD bar at top-left
    mode_tag = "STILL" if mode == "still" else "LIVE"  # 🤖 撮影モード表記
    hud_text = (
        f"BSCardScouter [{mode_tag}] | {active_model} | {len(cards)} cards | "
        f"FPS {fps:.1f} | det {detect_ms:.1f}ms | inf {infer_ms_per_card:.1f}ms/card"
    )
    hb = draw.textbbox((0, 0), hud_text, font=font_sub)
    draw.rounded_rectangle(
        [8, 8, (hb[2] - hb[0]) + 24, (hb[3] - hb[1]) + 18],
        radius=6,
        fill=(15, 23, 42, 210),
        outline=(56, 189, 248, 180),
        width=1,
    )
    draw.text((16, 13), hud_text, font=font_sub, fill=(226, 232, 240, 255))

    out_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return out_bgr, elapsed_ms
