from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np


BS_CARD_ASPECT = 86.0 / 59.0  # ~1.4576 portrait height/width


@dataclass
class DetectedCard:
    bbox: Tuple[int, int, int, int]  # x, y, w, h in original image coordinates
    quad: np.ndarray  # shape (4, 2) float32 in original image coordinates (tl, tr, br, bl order)
    score: float  # geometric confidence 0..1
    aspect_ratio: float
    area_ratio: float
    crop_bgr: np.ndarray  # deskewed upright portrait crop (h > w)
    crop_rotation_deg: int  # clockwise rotation applied to landscape ROI to make upright
    source_mask: str  # which mask produced best contour


def order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Return 4 quad points ordered as: top-left, top-right, bottom-right, bottom-left."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1).reshape(4)
    tl = pts[np.argmin(s)]
    br = pts[np.argmax(s)]
    tr = pts[np.argmin(diff)]
    bl = pts[np.argmax(diff)]
    return np.array([tl, tr, br, bl], dtype=np.float32)


def _quad_iou(q1: np.ndarray, q2: np.ndarray, canvas_shape: Optional[Tuple[int, int]] = None) -> float:
    b1 = cv2.boundingRect(q1.astype(np.float32))
    b2 = cv2.boundingRect(q2.astype(np.float32))
    x1 = max(b1[0], b2[0])
    y1 = max(b1[1], b2[1])
    x2 = min(b1[0] + b1[2], b2[0] + b2[2])
    y2 = min(b1[1] + b1[3], b2[1] + b2[3])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = float((x2 - x1) * (y2 - y1))
    a1 = float(b1[2] * b1[3])
    a2 = float(b2[2] * b2[3])
    union = a1 + a2 - inter
    return inter / union if union > 0 else 0.0


def _containment_ratio(inner: np.ndarray, outer: np.ndarray) -> float:
    bi = cv2.boundingRect(inner.astype(np.float32))
    bo = cv2.boundingRect(outer.astype(np.float32))
    x1 = max(bi[0], bo[0])
    y1 = max(bi[1], bo[1])
    x2 = min(bi[0] + bi[2], bo[0] + bo[2])
    y2 = min(bi[1] + bi[3], bo[1] + bo[3])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = float((x2 - x1) * (y2 - y1))
    ai = float(max(1, bi[2] * bi[3]))
    return inter / ai


def _refine_quad(cnt: np.ndarray) -> Tuple[np.ndarray, float]:
    """Extract clean 4-corner quad from contour, falling back to minAreaRect."""
    rect = cv2.minAreaRect(cnt)
    box = cv2.boxPoints(rect).astype(np.float32)
    rect_area = max(1.0, rect[1][0] * rect[1][1])
    cnt_area = cv2.contourArea(cnt)
    rectangularity = float(min(1.0, cnt_area / rect_area))

    peri = cv2.arcLength(cnt, True)
    approx = cv2.approxPolyDP(cnt, 0.025 * peri, True)
    if len(approx) == 4 and cv2.isContourConvex(approx):
        ap_pts = approx.reshape(4, 2).astype(np.float32)
        ap_area = cv2.contourArea(ap_pts)
        # Prefer approxPolyDP when it covers the minAreaRect tightly (handles perspective skew)
        if 0.78 <= (ap_area / rect_area) <= 1.05:
            return order_quad_points(ap_pts), rectangularity

    return order_quad_points(box), rectangularity


def _warp_quad(image: np.ndarray, quad: np.ndarray, max_crop_long: int = 1280) -> np.ndarray:
    tl, tr, br, bl = order_quad_points(quad)
    w_top = float(np.linalg.norm(tr - tl))
    w_bot = float(np.linalg.norm(br - bl))
    h_left = float(np.linalg.norm(bl - tl))
    h_right = float(np.linalg.norm(br - tr))
    dst_w = max(24, int(round(max(w_top, w_bot))))
    dst_h = max(24, int(round(max(h_left, h_right))))

    long_side = max(dst_w, dst_h)
    if long_side > max_crop_long:
        s = max_crop_long / float(long_side)
        dst_w = max(24, int(round(dst_w * s)))
        dst_h = max(24, int(round(dst_h * s)))

    # Pre-slice axis-aligned ROI around quad to avoid warping the entire 16MP canvas
    ih, iw = image.shape[:2]
    pad = 8
    x0 = max(0, int(math.floor(float(quad[:, 0].min()))) - pad)
    y0 = max(0, int(math.floor(float(quad[:, 1].min()))) - pad)
    x1 = min(iw, int(math.ceil(float(quad[:, 0].max()))) + pad)
    y1 = min(ih, int(math.ceil(float(quad[:, 1].max()))) + pad)
    roi = image[y0:y1, x0:x1]
    if roi.size == 0:
        return np.zeros((dst_h, dst_w, 3), dtype=np.uint8)

    local_src = np.array([tl, tr, br, bl], dtype=np.float32) - np.array([x0, y0], dtype=np.float32)
    dst = np.array(
        [[0, 0], [dst_w - 1, 0], [dst_w - 1, dst_h - 1], [0, dst_h - 1]],
        dtype=np.float32,
    )
    M = cv2.getPerspectiveTransform(local_src, dst)
    return cv2.warpPerspective(roi, M, (dst_w, dst_h), flags=cv2.INTER_LINEAR)


def _trim_outer_sleeve(crop: np.ndarray) -> np.ndarray:
    """Detect whether a dark sleeve border wraps the card; keep untouched for display/matching."""
    return crop


def _estimate_bs_upright_rotation(crop: np.ndarray) -> Tuple[np.ndarray, int]:
    """
    Normalize a deskewed card crop into upright portrait orientation (height > width).
    Heuristics based on Battle Spirits layout:
      - Upright card has cost orb in top-left corner and denser horizontal text/dark box in bottom third.
      - For landscape crops (w > h), score both 90 deg CW and 90 deg CCW and pick the better one.
    """
    h, w = crop.shape[:2]

    def orientation_score(img: np.ndarray) -> float:
        ih, iw = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # Cost orb heuristic: top-left quadrant has higher circular/local contrast near corner
        tl = gray[int(ih * 0.03) : int(ih * 0.22), int(iw * 0.03) : int(iw * 0.25)]
        br = gray[int(ih * 0.78) : int(ih * 0.97), int(iw * 0.75) : int(iw * 0.97)]
        tr = gray[int(ih * 0.03) : int(ih * 0.22), int(iw * 0.75) : int(iw * 0.97)]
        bl = gray[int(ih * 0.78) : int(ih * 0.97), int(iw * 0.03) : int(iw * 0.25)]

        # Battle Spirits cards usually have a bright/golden/colored cost badge at TL
        # and a dense high-edge-frequency text box in the bottom 38% (y=0.58..0.94).
        top_half = gray[int(ih * 0.10) : int(ih * 0.45), int(iw * 0.10) : int(iw * 0.90)]
        bot_half = gray[int(ih * 0.55) : int(ih * 0.92), int(iw * 0.10) : int(iw * 0.90)]

        top_edges = float(np.mean(cv2.Canny(top_half, 60, 160))) if top_half.size else 0.0
        bot_edges = float(np.mean(cv2.Canny(bot_half, 60, 160))) if bot_half.size else 0.0

        # Effect box typically darker than art OR has stronger horizontal gradient (text lines)
        sobel_y_top = float(np.mean(np.abs(cv2.Sobel(top_half, cv2.CV_32F, 0, 1, ksize=3)))) if top_half.size else 0.0
        sobel_y_bot = float(np.mean(np.abs(cv2.Sobel(bot_half, cv2.CV_32F, 0, 1, ksize=3)))) if bot_half.size else 0.0

        # Cost orb creates bright/high-std ring at top-left relative to other corners
        tl_std = float(np.std(tl)) if tl.size else 0.0
        br_std = float(np.std(br)) if br.size else 0.0
        tr_std = float(np.std(tr)) if tr.size else 0.0
        bl_std = float(np.std(bl)) if bl.size else 0.0

        # Horizontal text box tends to have strong horizontal-vs-vertical edge ratio in lower band
        sobel_x_bot = float(np.mean(np.abs(cv2.Sobel(bot_half, cv2.CV_32F, 1, 0, ksize=3)))) if bot_half.size else 1.0
        h_ratio_bot = sobel_y_bot / (sobel_x_bot + 1e-3)

        # In upright BS card: bottom has text lines (higher edge density + higher y-grad),
        # TL has cost orb (higher std than TR/BL/BR slightly).
        score = (
            (bot_edges - top_edges) * 0.6
            + (sobel_y_bot - sobel_y_top) * 0.8
            + (tl_std - br_std) * 0.15
            + (tl_std - tr_std) * 0.05
            + (h_ratio_bot - 1.0) * 10.0
        )
        # Penalize if bottom-right looks brighter than TL? No, white-border cards vary.
        return score

    if w > h:
        c90 = cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE)
        c270 = cv2.rotate(crop, cv2.ROTATE_90_COUNTERCLOCKWISE)
        s90 = orientation_score(c90)
        s270 = orientation_score(c270)
        if s90 >= s270:
            return c90, 90
        return c270, 270
    else:
        c0 = crop
        c180 = cv2.rotate(crop, cv2.ROTATE_180)
        if orientation_score(c0) >= orientation_score(c180):
            return c0, 0
        return c180, 180


class CardDetector:
    """
    Fast multi-cue Battle Spirits card detector.
    Combines background-distance segmentation in Lab space (catches both black sleeves
    and bright unsleeved cards) with edge-based contour backup.
    """

    def __init__(
        self,
        working_max_dim: int = 720,
        min_area_ratio: float = 0.015,
        max_area_ratio: float = 0.55,
        min_aspect: float = 1.12,
        max_aspect: float = 1.90,
        max_crop_long: int = 1200,
        max_cards: int = 12,
    ) -> None:
        self.working_max_dim = working_max_dim
        self.min_area_ratio = min_area_ratio
        self.max_area_ratio = max_area_ratio
        self.min_aspect = min_aspect
        self.max_aspect = max_aspect
        self.max_crop_long = max_crop_long
        self.max_cards = max_cards

    def _estimate_bg_lab(self, lab: np.ndarray) -> Tuple[np.ndarray, float]:
        """Estimate dominant background Lab color using quantized histogram mode & median of outer border."""
        h, w = lab.shape[:2]
        # Sample outer strips (where table/mat typically shows) + full grid fallback
        b = max(4, min(h, w) // 18)
        border_pixels = np.concatenate(
            [
                lab[:b, :].reshape(-1, 3),
                lab[-b:, :].reshape(-1, 3),
                lab[:, :b].reshape(-1, 3),
                lab[:, -b:].reshape(-1, 3),
            ],
            axis=0,
        ).astype(np.float32)

        # Quantize L,a,b to bins of 12 to find dominant mat color even if top/bottom has table edge
        all_small = lab[::4, ::4].reshape(-1, 3).astype(np.int32)
        q = all_small // 12
        keys = q[:, 0] * 10000 + q[:, 1] * 100 + q[:, 2]
        uniq, counts = np.unique(keys, return_counts=True)
        dom_key = uniq[int(np.argmax(counts))]
        dom_mask = keys == dom_key
        dom_bg = np.median(all_small[dom_mask].astype(np.float32), axis=0)

        border_med = np.median(border_pixels, axis=0)
        # Prefer dominant interior cluster if it occupies >= 22% of frame (typical playmat)
        dom_frac = float(counts.max()) / max(1, len(keys))
        bg = dom_bg if dom_frac >= 0.22 else border_med

        # Compute robust scale (MAD of distance around background)
        dists = np.linalg.norm(all_small.astype(np.float32) - bg, axis=1)
        # Focus on lower half (likely background pixels)
        lower_half = dists[dists <= np.percentile(dists, 55)]
        mad = float(np.median(np.abs(lower_half - np.median(lower_half)))) if lower_half.size else 5.0
        return bg, max(4.0, mad)

    def _build_masks(self, small_bgr: np.ndarray) -> List[Tuple[str, np.ndarray]]:
        lab = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2LAB)
        bg, mad = self._estimate_bg_lab(lab)

        # Weighted Lab distance (luminance catches black sleeves + white cards; a,b catch colored art)
        diff = lab.astype(np.float32) - bg.reshape(1, 1, 3)
        dist = np.sqrt((diff[:, :, 0] * 1.15) ** 2 + (diff[:, :, 1] * 1.35) ** 2 + (diff[:, :, 2] * 1.35) ** 2)

        # Mask 1: Adaptive Lab background distance (conservative threshold to keep close cards separated)
        thresh_tight = float(np.clip(np.percentile(dist, 42) + mad * 3.2, 18.0, 42.0))
        mask_lab_tight = (dist > thresh_tight).astype(np.uint8) * 255

        # Mask 2: Slightly looser Lab distance (handles low-contrast card edges on dark mats)
        thresh_loose = float(np.clip(thresh_tight * 0.72, 13.0, 32.0))
        mask_lab_loose = (dist > thresh_loose).astype(np.uint8) * 255

        k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        k_close_sm = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))

        m1 = cv2.morphologyEx(mask_lab_tight, cv2.MORPH_OPEN, k_open)
        m1 = cv2.morphologyEx(m1, cv2.MORPH_CLOSE, k_close_sm)

        m2 = cv2.morphologyEx(mask_lab_loose, cv2.MORPH_OPEN, k_open)
        m2 = cv2.morphologyEx(m2, cv2.MORPH_CLOSE, k_close)

        # Mask 3: Edge-closed mask (useful for patterned mats or heavy glare)
        gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        v = float(np.median(blurred))
        lo = int(max(15, 0.5 * v))
        hi = int(min(220, 1.35 * v))
        edges = cv2.Canny(blurred, lo, hi)
        k_dil = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        edges = cv2.dilate(edges, k_dil, iterations=1)
        m3 = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, k_close_sm)

        # Mask 4: Dark-sleeve + bright-card combo using luminance & chroma distance against bg
        l_diff = np.abs(lab[:, :, 0].astype(np.float32) - bg[0])
        chroma_diff = np.sqrt(diff[:, :, 1] ** 2 + diff[:, :, 2] ** 2)
        m4 = ((l_diff > 20.0) | (chroma_diff > 15.0)).astype(np.uint8) * 255
        m4 = cv2.morphologyEx(m4, cv2.MORPH_OPEN, k_open)
        m4 = cv2.morphologyEx(m4, cv2.MORPH_CLOSE, k_close_sm)

        # Fill holes gently on edge mask so hollow rectangles become solid cards
        return [
            ("lab_tight", m1),
            ("lum_chroma", m4),
            ("lab_loose", m2),
            ("edges", m3),
        ]

    def _score_candidate(
        self,
        cnt: np.ndarray,
        img_area: float,
        img_w: int,
        img_h: int,
        source_mask: str,
    ) -> Optional[Tuple[np.ndarray, float, float, float]]:
        area = cv2.contourArea(cnt)
        area_ratio = area / img_area
        if area_ratio < self.min_area_ratio or area_ratio > self.max_area_ratio:
            return None

        rect = cv2.minAreaRect(cnt)
        rw, rh = rect[1]
        if rw < 18 or rh < 18:
            return None

        long_s = max(rw, rh)
        short_s = min(rw, rh)
        aspect = long_s / short_s
        if aspect < self.min_aspect or aspect > self.max_aspect:
            return None

        quad, rectangularity = _refine_quad(cnt)
        if rectangularity < 0.68:
            return None

        # Reject thin border-hugging strips (e.g., table edge across full frame width/height)
        bx, by, bw, bh = cv2.boundingRect(quad)
        if bw > img_w * 0.94 or bh > img_h * 0.94:
            return None

        # Aspect similarity score (peak at BS_CARD_ASPECT ~1.46)
        aspect_err = abs(aspect - BS_CARD_ASPECT) / BS_CARD_ASPECT
        aspect_score = max(0.0, 1.0 - aspect_err * 2.2)

        # Mask reliability weight (Lab tight/lum_chroma slightly cleaner than loose/edges)
        mask_bonus = {
            "lab_tight": 0.08,
            "lum_chroma": 0.06,
            "lab_loose": 0.04,
            "edges": 0.02,
        }.get(source_mask, 0.0)

        # Slight penalty if contour touches image edge (likely table/furniture fragment)
        edge_touches = int(bx <= 2) + int(by <= 2) + int(bx + bw >= img_w - 2) + int(by + bh >= img_h - 2)
        edge_penalty = 0.06 * edge_touches

        score = float(np.clip(0.55 * rectangularity + 0.45 * aspect_score + mask_bonus - edge_penalty, 0.0, 1.0))
        return quad, score, aspect, area_ratio

    def detect(self, image_bgr: np.ndarray, fast_mode: bool = False) -> Tuple[List[DetectedCard], float]:
        cards, elapsed_ms, _ = self.detect_with_debug(image_bgr, fast_mode=fast_mode, collect_debug=False)
        return cards, elapsed_ms

    # 🤖 診断自動採取用にマスク・候補詳細を返せる detect_with_debug を追加
    def detect_with_debug(
        self,
        image_bgr: np.ndarray,
        fast_mode: bool = False,
        collect_debug: bool = False,
    ) -> Tuple[List[DetectedCard], float, dict]:
        t0 = time.perf_counter()
        orig_h, orig_w = image_bgr.shape[:2]
        if orig_h == 0 or orig_w == 0:
            return [], 0.0, {}

        # Slightly lower min_dim for smaller frames
        work_dim = 540 if fast_mode else self.working_max_dim
        scale = min(1.0, work_dim / float(max(orig_h, orig_w)))
        if scale < 1.0:
            small = cv2.resize(
                image_bgr,
                (int(round(orig_w * scale)), int(round(orig_h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            small = image_bgr

        sh, sw = small.shape[:2]
        img_area = float(sh * sw)

        masks = self._build_masks(small)
        if fast_mode:
            # Keep lab_tight + lum_chroma + edges for full recall on black-sleeved & unsleeved cards
            masks = [m for m in masks if m[0] in ("lab_tight", "lum_chroma", "edges")]

        candidates: List[Tuple[np.ndarray, float, float, float, str]] = []
        for mask_name, mask in masks:
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                res = self._score_candidate(cnt, img_area, sw, sh, mask_name)
                if res is not None:
                    quad, score, aspect, area_ratio = res
                    # Check internal texture variance so blank shadows/patches aren't treated as cards
                    bx, by, bw, bh = cv2.boundingRect(quad)
                    roi = small[max(0, by) : min(sh, by + bh), max(0, bx) : min(sw, bx + bw)]
                    if roi.size == 0:
                        continue
                    gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
                    if float(np.std(gray_roi)) < 18.0:
                        continue
                    candidates.append((quad, score, aspect, area_ratio, mask_name))

        # Sort highest score first, then slightly prefer complete (larger) box on high overlap
        candidates.sort(key=lambda c: (round(c[1], 3), c[3]), reverse=True)

        kept: List[Tuple[np.ndarray, float, float, float, str]] = []
        for cand in candidates:
            q, sc, asp, ar, mn = cand
            skip = False
            for idx, k in enumerate(kept):
                kq, ksc, kasp, kar, kmn = k
                iou = _quad_iou(q, kq)
                c_in = _containment_ratio(q, kq)
                k_in = _containment_ratio(kq, q)
                if iou > 0.35 or c_in > 0.72 or k_in > 0.72:
                    # Prefer outer card sleeve contour over inner art crop when both have strong score
                    if kar < ar and c_in < 0.72 and k_in > 0.78 and sc >= 0.65:
                        kept[idx] = cand
                    skip = True
                    break
            if not skip:
                kept.append(cand)
            if len(kept) >= self.max_cards:
                break

        # Sort stably in reading order (top-to-bottom rows, left-to-right columns)
        inv_scale = 1.0 / scale

        def sort_key(item: Tuple[np.ndarray, float, float, float, str]) -> Tuple[int, int]:
            c = item[0].mean(axis=0)
            row = int(round(c[1] / max(1.0, sh * 0.22)))
            return (row, int(c[0]))

        kept.sort(key=sort_key)

        results: List[DetectedCard] = []
        for q_small, sc, asp, ar, mn in kept:
            q_orig = np.clip(q_small * inv_scale, [0, 0], [orig_w - 1, orig_h - 1]).astype(np.float32)
            q_orig = order_quad_points(q_orig)
            bx, by, bw, bh = cv2.boundingRect(q_orig)
            bx = max(0, bx)
            by = max(0, by)
            bw = min(orig_w - bx, bw)
            bh = min(orig_h - by, bh)

            crop_raw = _warp_quad(image_bgr, q_orig, max_crop_long=self.max_crop_long)
            crop_up, rot_deg = _estimate_bs_upright_rotation(crop_raw)

            results.append(
                DetectedCard(
                    bbox=(bx, by, bw, bh),
                    quad=q_orig,
                    score=sc,
                    aspect_ratio=asp,
                    area_ratio=ar,
                    crop_bgr=crop_up,
                    crop_rotation_deg=rot_deg,
                    source_mask=mn,
                )
            )

        debug_info: dict = {}
        if collect_debug:
            debug_info = {
                "working_size": [sw, sh],
                "scale": round(scale, 4),
                "raw_candidate_count": len(candidates),
                "kept_count": len(results),
                "masks": {name: m.copy() for name, m in masks},
                "kept_details": [
                    {
                        "source_mask": r.source_mask,
                        "score": round(r.score, 3),
                        "aspect_ratio": round(r.aspect_ratio, 3),
                        "area_ratio": round(r.area_ratio, 4),
                        "bbox": [int(v) for v in r.bbox],
                        "rotation_deg": r.crop_rotation_deg,
                    }
                    for r in results
                ],
            }

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return results, elapsed_ms, debug_info
