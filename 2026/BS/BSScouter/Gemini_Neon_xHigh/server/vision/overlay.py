"""High-contrast BSCardScouter overlay renderer for still images and live MJPEG streams."""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont  # 🤖 AI 追記 (2026-12-28): 日本語カード名オーバーレイ描画用 PIL

# 🤖 AI 追記 (2026-12-28): 日本語フォント探索とサイズ別キャッシュ (毎フレーム再読込を防止し高FPS維持)
_JP_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\meiryob.ttc",
    r"C:\Windows\Fonts\BIZ-UDGothicB.ttc",
    r"C:\Windows\Fonts\YuGothB.ttc",
    r"C:\Windows\Fonts\meiryo.ttc",
    r"C:\Windows\Fonts\msgothic.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
]
_RESOLVED_FONT_PATH: Optional[str] = next((p for p in _JP_FONT_CANDIDATES if os.path.exists(p)), None)
_FONT_CACHE: Dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _get_jp_font(size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    sz = max(10, int(size_px))
    f = _FONT_CACHE.get(sz)
    if f is not None:
        return f
    if _RESOLVED_FONT_PATH:
        try:
            f = ImageFont.truetype(_RESOLVED_FONT_PATH, sz)
            _FONT_CACHE[sz] = f
            return f
        except Exception:
            pass
    f = ImageFont.load_default()
    _FONT_CACHE[sz] = f
    return f


def _bgr_to_rgb(bgr: Tuple[int, int, int]) -> Tuple[int, int, int]:
    return (bgr[2], bgr[1], bgr[0])


def _color_for_card(card_no: str | None, confidence: float) -> Tuple[int, int, int]:
    """BGR color coding: green = confident ID, amber = low-confidence ID, coral = unresolved."""
    if not card_no:
        return (72, 92, 235)  # coral red
    if confidence >= 0.70:
        return (80, 215, 95)  # vivid emerald green
    if confidence >= 0.45:
        return (40, 190, 245)  # warm amber
    return (80, 130, 245)


def render_overlay(
    image: np.ndarray,
    cards: List[Dict[str, Any]],
    hud_info: Dict[str, Any],
    max_output_side: int = 1280,
) -> Tuple[np.ndarray, float]:
    """
    Draw oriented bounding boxes, #1..#N tags, BS Card No badges, and live HUD onto a copy of image.
    Downscales huge 16MP photos cleanly to max_output_side for fast JPEG encoding & low RAM.
    """
    t0 = time.perf_counter()
    H, W = image.shape[:2]
    scale = min(1.0, max_output_side / float(max(H, W)))
    if scale < 1.0:
        canvas = cv2.resize(
            image,
            (max(1, int(W * scale)), max(1, int(H * scale))),
            interpolation=cv2.INTER_AREA,
        )
    else:
        canvas = image.copy()

    ch, cw = canvas.shape[:2]
    thick = max(2, int(round(min(ch, cw) / 260.0)))
    # 🤖 AI 修正 (2026-12-28): PIL 日本語フォントサイズを画像解像度に合わせて算出
    base_px = max(14, min(30, int(round(min(ch, cw) / 34.0))))
    font_main = _get_jp_font(base_px)
    font_name = _get_jp_font(max(12, int(round(base_px * 0.78))))
    font_sub = _get_jp_font(max(11, int(round(base_px * 0.64))))
    font_hud = _get_jp_font(max(13, min(20, int(round(cw / 64.0)))))

    # 1. OpenCV でポリゴン枠・頂点・半透明背景を描画し、テキスト描画指示を収集
    # (PIL変換をフレームあたり1回に集約することで 20+ FPS を維持)
    text_draw_ops: List[Tuple[int, int, str, Any, Tuple[int, int, int]]] = []
    dummy_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def _measure(text: str, fnt: Any) -> Tuple[int, int]:
        # 🤖 AI 修正 (2026-12-28): anchor="lt" 基準で正確な描画幅・高さを計測し下辺枠被りを防止
        bb = dummy_draw.textbbox((0, 0), text, font=fnt, anchor="lt")
        return max(1, bb[2] - bb[0]), max(1, bb[3] - bb[1])

    for c in cards:
        poly_raw = c.get("polygon") or []
        if len(poly_raw) != 4:
            continue
        pts = np.array(poly_raw, dtype=np.float32) * scale
        ipts = pts.astype(np.int32).reshape((-1, 1, 2))

        card_no = c.get("card_no")
        card_name = str(c.get("card_name") or c.get("cardName") or "").strip()
        conf = float(c.get("confidence", 0.0))
        idx = int(c.get("index", 0))
        engine_tag = str(c.get("engine_short", c.get("engine", ""))).upper()[:4]
        needs_kf = bool(c.get("needs_keyframe", False))

        color = _color_for_card(card_no, conf)

        # Draw oriented polygon border
        cv2.polylines(canvas, [ipts], isClosed=True, color=(15, 18, 24), thickness=thick + 2, lineType=cv2.LINE_AA)
        cv2.polylines(canvas, [ipts], isClosed=True, color=color, thickness=thick, lineType=cv2.LINE_AA)

        # Draw corner dots
        for px, py in pts:
            cv2.circle(canvas, (int(px), int(py)), thick + 1, color, -1, lineType=cv2.LINE_AA)

        # 🤖 AI 修正 (2026-12-28): 識別不可時はすべて "UNK" 表記へ統一 + カード名行をオーバーレイ表示
        cx = int(pts[:, 0].mean())
        cy = int(pts[:, 1].mean())
        if card_no:
            label = f"#{idx} {card_no}"
            sub_label = f"{int(round(conf * 100))}% {engine_tag}"
        else:
            label = f"#{idx} UNK"
            sub_label = "NEED KEYFRAME" if needs_kf else (engine_tag or "SCAN")

        display_name = card_name[:18] + ("…" if len(card_name) > 18 else "") if card_name else ""

        tw, th = _measure(label, font_main)
        nw, nh = _measure(display_name, font_name) if display_name else (0, 0)
        sw, sh = _measure(sub_label, font_sub)
        pad_x = max(8, int(base_px * 0.45))
        pad_y = max(5, int(base_px * 0.28))
        line_gap = max(3, int(base_px * 0.20))

        box_w = max(tw, nw, sw) + pad_x * 2
        box_h = pad_y * 2 + th + line_gap + sh + ((nh + line_gap) if display_name else 0)

        x0 = max(4, min(cw - box_w - 4, cx - box_w // 2))
        y0 = max(4, min(ch - box_h - 4, cy - box_h // 2))
        x1 = x0 + box_w
        y1 = y0 + box_h

        # Translucent dark pill background
        roi = canvas[y0:y1, x0:x1]
        if roi.size > 0:
            bg = np.full_like(roi, (18, 22, 30))
            cv2.addWeighted(bg, 0.82, roi, 0.18, 0.0, roi)
        cv2.rectangle(canvas, (x0, y0), (x1, y1), color, max(1, thick - 1), lineType=cv2.LINE_AA)

        tx = x0 + pad_x
        cur_y = y0 + pad_y
        text_draw_ops.append((tx, cur_y, label, font_main, (255, 255, 255)))
        cur_y += th + line_gap
        if display_name:
            text_draw_ops.append((tx, cur_y, display_name, font_name, (235, 245, 255)))
            cur_y += nh + line_gap
        text_draw_ops.append((tx, cur_y, sub_label, font_sub, _bgr_to_rgb(color)))

    # Top HUD bar
    fps = hud_info.get("fps", 0.0)
    det_ms = hud_info.get("detect_ms", 0.0)
    inf_ms = hud_info.get("infer_ms_per_card", 0.0)
    model_id = hud_info.get("model_id", "")
    mode_tag = str(hud_info.get("mode", "LIVE")).upper()
    recognized = sum(1 for c in cards if c.get("card_no"))
    hud_line = (
        f"BSCardScouter [{mode_tag} | {model_id}] Cards: {recognized}/{len(cards)} | "
        f"FPS: {fps:.1f} | Det: {det_ms:.1f}ms | Inf: {inf_ms:.1f}ms/card"
    )
    hw, hh = _measure(hud_line, font_hud)
    bar_h = hh + 14
    bar_w = min(cw - 8, hw + 22)
    hud_roi = canvas[4:4 + bar_h, 4:4 + bar_w]
    if hud_roi.size > 0:
        hud_bg = np.full_like(hud_roi, (14, 18, 26))
        cv2.addWeighted(hud_bg, 0.80, hud_roi, 0.20, 0.0, hud_roi)
    text_draw_ops.append((12, 9, hud_line, font_hud, (235, 245, 255)))

    # 2. 単一PILパスで全カード番号・日本語カード名・HUDをアンチエイリアス描画
    pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_img)
    for tx, ty, txt, fnt, rgb in text_draw_ops:
        draw.text((tx, ty), txt, font=fnt, fill=rgb, anchor="lt")
    canvas = cv2.cvtColor(np.asarray(pil_img), cv2.COLOR_RGB2BGR)

    dt_ms = (time.perf_counter() - t0) * 1000.0
    return canvas, dt_ms
