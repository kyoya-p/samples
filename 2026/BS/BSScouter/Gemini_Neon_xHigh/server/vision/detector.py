"""Fast multi-cue Battle Spirits card detector, perspective warper, and matte-sleeve trimmer."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Tuple

import cv2
import numpy as np


@dataclass
class DetectedCard:
    index: int  # 1-based reading-order index (#1 .. #N)
    box: np.ndarray  # (4, 2) float32 polygon corners in original image coordinates
    bbox: Tuple[int, int, int, int]  # (x, y, w, h) axis-aligned bounding box
    center: Tuple[float, float]
    long_side_px: float
    short_side_px: float
    aspect_ratio: float
    rectangularity: float
    det_score: float
    cue: str  # "lab16" | "lab24" | "hsv" | "edge"


@dataclass
class WarpedCard:
    detection: DetectedCard
    image: np.ndarray  # Canonical upright portrait card crop (BGR), matte sleeve trimmed
    image_180: np.ndarray  # Lazy/ready 180-deg alternative for orientation fallback
    dhash: int  # 64-bit perceptual difference hash of artwork/body
    was_sleeved: bool
    is_high_res: bool


def fast_downscale(img: np.ndarray, max_side: int = 640) -> Tuple[np.ndarray, float, float]:
    """Ultra-fast downscale (<2 ms even for 16MP photos) via strided pre-subsampling + linear resize."""
    H, W = img.shape[:2]
    m = max(H, W)
    if m <= max_side:
        return img, 1.0, 1.0
    step = max(1, int(m // (max_side * 1.5)))
    sub = img[::step, ::step] if step > 1 else img
    sh, sw = sub.shape[:2]
    sc = max_side / float(max(sh, sw))
    small = cv2.resize(sub, (max(1, int(sw * sc)), max(1, int(sh * sc))), interpolation=cv2.INTER_LINEAR)
    return small, small.shape[1] / float(W), small.shape[0] / float(H)


def box_iou(b1: np.ndarray, b2: np.ndarray) -> float:
    r1 = cv2.boundingRect(b1.astype(np.float32))
    r2 = cv2.boundingRect(b2.astype(np.float32))
    x1 = max(r1[0], r2[0])
    y1 = max(r1[1], r2[1])
    x2 = min(r1[0] + r1[2], r2[0] + r2[2])
    y2 = min(r1[1] + r1[3], r2[1] + r2[3])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    a1 = r1[2] * r1[3]
    a2 = r2[2] * r2[3]
    return inter / float(max(a1 + a2 - inter, 1))


def compute_dhash(img: np.ndarray) -> int:
    """Compute a fast 64-bit difference hash (dHash) on card interior for stability tracking."""
    h, w = img.shape[:2]
    # Focus on central 80% to be insensitive to minor crop/sleeve jitter
    sub = img[int(h * 0.08):int(h * 0.90), int(w * 0.08):int(w * 0.92)]
    if sub.size == 0:
        sub = img
    gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY) if sub.ndim == 3 else sub
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    val = 0
    for bit in diff.flatten():
        val = (val << 1) | int(bit)
    return val


def dhash_distance(h1: int, h2: int) -> int:
    return (int(h1) ^ int(h2)).bit_count()


class CardDetector:
    """Multi-cue Battle Spirits card detector designed for >= 10 FPS live video and 16MP stills."""

    def __init__(self, max_side: int = 640):
        self.max_side = max_side
        self._k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        self._k_open_sep = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        self._k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        self._k_dilate = np.ones((3, 3), dtype=np.uint8)

    def detect(self, img: np.ndarray, max_side: int | None = None) -> Tuple[List[DetectedCard], float]:
        t0 = time.perf_counter()
        H, W = img.shape[:2]
        ms = max_side or self.max_side
        small, sx, sy = fast_downscale(img, ms)
        sh, sw = small.shape[:2]
        img_area = float(sh * sw)

        # 1. Dominant background estimation via quantized Lab histogram mode on 4x4 strided grid (<0.4ms!)
        lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
        blur_lab = cv2.GaussianBlur(lab, (5, 5), 0)
        q_sub = (blur_lab[::4, ::4] // 8).astype(np.int32)
        keys = q_sub[:, :, 0] * 1024 + q_sub[:, :, 1] * 32 + q_sub[:, :, 2]
        vals, counts = np.unique(keys, return_counts=True)
        bg_lab = np.median(blur_lab[::4, ::4].reshape(-1, 3), axis=0).astype(np.int16)
        for idx in np.argsort(counts)[::-1][:10]:
            k = int(vals[idx])
            lb = (k // 1024) * 8 + 4
            if 20 <= lb <= 235:
                bg_lab = np.array([lb, ((k % 1024) // 32) * 8 + 4, (k % 32) * 8 + 4], dtype=np.int16)
                break

        # Fast squared Lab distance in int32 (avoids float32 allocation + sqrt -> 4x faster!)
        diff = blur_lab.astype(np.int16) - bg_lab
        dist_sq = (
            diff[:, :, 0].astype(np.int32) ** 2
            + diff[:, :, 1].astype(np.int32) ** 2
            + diff[:, :, 2].astype(np.int32) ** 2
        )
        # 🤖 AI 追記 (2026-12-29): 木目テーブル傷や影との連結をオープニング分離する lab28_sep / ab_sep を追加
        ab_sq = diff[:, :, 1].astype(np.int32) ** 2 + diff[:, :, 2].astype(np.int32) ** 2
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        edges = cv2.dilate(
            cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 120),
            self._k_dilate,
            iterations=1,
        )

        # 🤖 AI 追記 (2026-12-27): 隣接白背景との連結をオープニングで分離する bright_sep マスクを追加
        bright_sep = cv2.morphologyEx(
            cv2.morphologyEx((lab[:, :, 0] > 175).astype(np.uint8) * 255, cv2.MORPH_CLOSE, self._k_open),
            cv2.MORPH_OPEN,
            self._k_open_sep,
        )
        lab28_sep = cv2.morphologyEx((dist_sq > 784).astype(np.uint8) * 255, cv2.MORPH_OPEN, self._k_open_sep)
        ab_sep = cv2.morphologyEx((ab_sq > 225).astype(np.uint8) * 255, cv2.MORPH_OPEN, self._k_open_sep)
        # 🤖 AI 追記 (2026-12-27): bright_sep の輪郭はみ出し補正用 Sobel 勾配（1回のみ計算）
        gx_abs = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        gy_abs = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
        masks = [
            ("lab16", (dist_sq > 256).astype(np.uint8) * 255),
            ("lab24", (dist_sq > 576).astype(np.uint8) * 255),
            ("lab28_sep", lab28_sep),
            ("ab_sep", ab_sep),
            ("hsv", ((hsv[:, :, 1] > 55) | (hsv[:, :, 2] < 55) | (hsv[:, :, 2] > 165)).astype(np.uint8) * 255),
            ("edge", edges),
            ("bright_sep", bright_sep),
        ]

        candidates = []
        for cue, raw_m in masks:
            if cue == "edge":
                m = cv2.morphologyEx(raw_m, cv2.MORPH_CLOSE, self._k_close)
            elif cue == "bright_sep":
                m = raw_m
            elif cue in ("lab28_sep", "ab_sep"):
                # 🤖 AI 追記 (2026-12-29): 既に(11,11)オープニング済のためクロージングのみ適用
                m = cv2.morphologyEx(raw_m, cv2.MORPH_CLOSE, self._k_close)
            else:
                m = cv2.morphologyEx(raw_m, cv2.MORPH_OPEN, self._k_open)
                m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, self._k_close)

            cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in cnts:
                if cue == "bright_sep":
                    # 🤖 AI 修正 (2026-12-27): convexHull はみ出し防止のため密度トリミング＋Sobel境界スナップでカード実枠へ密着
                    refined = self._refine_bright_sep_box(m, gx_abs, gy_abs, cnt)
                    if refined is None:
                        continue
                    rl, rt, rr, rb = refined
                    rw, rh = float(rr - rl), float(rb - rt)
                    cx, cy = (rl + rr) * 0.5, (rt + rb) * 0.5
                    area = rw * rh
                    rel_area = area / img_area
                    # 🤖 AI 修正 (2026-12-29): 遠景スマホスチル(3024x4032等)のカード面積下限を 0.015 -> 0.005 へ緩和
                    if rel_area < 0.005 or rel_area > 0.36:
                        continue
                    if rw < 20 or rh < 20:
                        continue
                    short_s, long_s = min(rw, rh), max(rw, rh)
                    aspect = long_s / short_s
                    if not (1.18 <= aspect <= 1.78):
                        continue
                    # 密度チェック: トリミング後枠内の bright_sep 充填率が十分高いこと
                    fill_ratio = float((m[rt:rb + 1, rl:rr + 1] > 0).mean())
                    if fill_ratio < 0.65:
                        continue
                    rect_score = min(0.95, max(0.80, fill_ratio))
                    if cy < sh * 0.06 or cy > sh * 0.95:
                        continue
                    patch = gray[max(0, rt):min(sh, rb + 1), max(0, rl):min(sw, rr + 1)]
                    if patch.size == 0 or float(patch.std()) < 18.0:
                        continue
                    # 🤖 AI 追記 (2026-12-29): 畳・床・白背景の誤検出を除去するため bright_sep は厳しめのエッジ密度ガード(0.22/0.26)を適用
                    edge_density = float((edges[max(0, rt):min(sh, rb + 1), max(0, rl):min(sw, rr + 1)] > 0).mean())
                    touches_border = rl <= 3 or rt <= 3 or rr >= sw - 4 or rb >= sh - 4
                    if edge_density < (0.26 if touches_border else 0.22):
                        continue
                    asp_score = 1.0 - min(abs(aspect - 1.458) / 0.42, 1.0)
                    score = rect_score * 0.65 + asp_score * 0.35
                    box = np.array(
                        [[rl, rt], [rr, rt], [rr, rb], [rl, rb]],
                        dtype=np.float32,
                    )
                    box[:, 0] /= sx
                    box[:, 1] /= sy
                    candidates.append((score, rect_score, aspect, rel_area, cue, box))
                    continue

                geom = cnt
                area = cv2.contourArea(geom)
                rel_area = area / img_area
                # 🤖 AI 修正 (2026-12-29): 遠景スチル対応のため最小相対面積を 0.005 へ緩和
                if rel_area < 0.005 or rel_area > 0.36:
                    continue
                rect = cv2.minAreaRect(geom)
                (cx, cy), (rw, rh), _ = rect
                if rw < 20 or rh < 20:
                    continue
                short_s, long_s = min(rw, rh), max(rw, rh)
                aspect = long_s / short_s
                # Battle Spirits card ratio: 86/59 = 1.458 (sleeved ~1.38-1.52)
                if not (1.18 <= aspect <= 1.78):
                    continue
                rect_score = area / max(rw * rh, 1.0)
                if rect_score < 0.72:
                    continue
                # Reject thin strips right at extreme top/bottom edge (table lip / border)
                if cy < sh * 0.06 or cy > sh * 0.95:
                    continue

                # Interior texture check: real BS cards have artwork + text (high local variance + edge density)
                bx, by, bw, bh = cv2.boundingRect(geom)
                patch = gray[max(0, by):min(sh, by + bh), max(0, bx):min(sw, bx + bw)]
                if patch.size == 0 or float(patch.std()) < 18.0:
                    continue
                # 🤖 AI 追記 (2026-12-29): 畳・テーブル木目・床コード等の低エッジ領域を除外
                edge_density = float((edges[max(0, by):min(sh, by + bh), max(0, bx):min(sw, bx + bw)] > 0).mean())
                touches_border = bx <= 3 or by <= 3 or (bx + bw) >= sw - 4 or (by + bh) >= sh - 4
                if edge_density < (0.24 if touches_border else 0.14):
                    continue

                asp_score = 1.0 - min(abs(aspect - 1.458) / 0.42, 1.0)
                score = rect_score * 0.65 + asp_score * 0.35
                # 🤖 AI 追記 (2026-12-29): lab28_sep/ab_sep は連結橋分離の補完専用とし、lab16/lab24が綺麗に検出済のカード枠を上書きしないよう優先度を微調整
                if cue in ("lab28_sep", "ab_sep"):
                    score -= 0.08

                box = cv2.boxPoints(rect).astype(np.float32)
                box[:, 0] /= sx
                box[:, 1] /= sy
                candidates.append((score, rect_score, aspect, rel_area, cue, box))

        # Non-maximum suppression by IoU
        candidates.sort(key=lambda x: x[0], reverse=True)
        kept = []
        for cand in candidates:
            if all(box_iou(cand[5], k[5]) < 0.35 for k in kept):
                kept.append(cand)

        # 🤖 AI 修正 (2026-12-29): 複数枚時は極小ノイズに加え極大背景(畳領域 >2.3x中央値)も除外
        if len(kept) >= 3:
            areas = sorted(k[3] for k in kept)
            med_area = areas[len(areas) // 2]
            kept = [k for k in kept if med_area * 0.40 <= k[3] <= med_area * 2.30]

        # Reading order sort (row buckets of ~15% image height, then left-to-right)
        row_bucket = max(1.0, H * 0.15)
        kept.sort(key=lambda k: (int(k[5][:, 1].mean() / row_bucket), float(k[5][:, 0].mean())))

        detections: List[DetectedCard] = []
        for idx, (score, rect_s, asp, _rel, cue, box) in enumerate(kept, start=1):
            bx, by, bw, bh = cv2.boundingRect(box.astype(np.float32))
            e0 = float(np.linalg.norm(box[1] - box[0]))
            e1 = float(np.linalg.norm(box[2] - box[1]))
            short_px, long_px = min(e0, e1), max(e0, e1)
            detections.append(
                DetectedCard(
                    index=idx,
                    box=box,
                    bbox=(int(bx), int(by), int(bw), int(bh)),
                    center=(float(box[:, 0].mean()), float(box[:, 1].mean())),
                    long_side_px=long_px,
                    short_side_px=short_px,
                    aspect_ratio=round(asp, 3),
                    rectangularity=round(rect_s, 3),
                    det_score=round(score, 3),
                    cue=cue,
                )
            )

        dt_ms = (time.perf_counter() - t0) * 1000.0
        return detections, dt_ms

    @staticmethod
    def _trim_matte_sleeve(card: np.ndarray) -> Tuple[np.ndarray, bool]:
        """
        Trim contiguous matte-black sleeve borders from the outer edges of a warped card
        without cutting into dark-colored cards (which contain bright borders/text -> p90 > 85).
        """
        h, w = card.shape[:2]
        if h < 120 or w < 80:
            return card, False
        gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
        step = max(1, min(4, w // 90))
        g = cv2.resize(gray, (max(20, w // step), max(30, h // step)), interpolation=cv2.INTER_AREA)
        gh, gm = g.shape[:2]

        def find_contig_sleeve(sub_2d: np.ndarray, axis: int, max_trim: int, from_end: bool) -> int:
            # 🤖 AI 修正 (2026-12-29): 暗色カード枠(BS72-063/26RBS01-039等)の誤カットを防ぐため p90<85 を厳守しつつ、
            # 斜めテーブル配置の黒スリーブ外周余白を allow_cloth=5.5% で許容
            med = np.median(sub_2d, axis=axis)
            p90 = np.percentile(sub_2d, 90, axis=axis)
            n = len(med)
            allow_cloth = max(2, int(n * 0.055))
            d = -1 if from_end else 1
            start = n - 1 if from_end else 0
            pos = start
            in_sleeve = False
            for _ in range(allow_cloth):
                if med[pos] < 55 and p90[pos] < 85:
                    in_sleeve = True
                    break
                pos += d
            if not in_sleeve:
                return start
            end_pos = pos
            steps_taken = abs(pos - start)
            while steps_taken < max_trim:
                nxt = end_pos + d
                if not (0 <= nxt < n):
                    break
                if med[nxt] < 55 and p90[nxt] < 85:
                    end_pos = nxt
                    steps_taken += 1
                else:
                    break
            if abs(end_pos - pos) >= 2:
                return end_pos + d
            return start

        mid_c = g[:, int(gm * 0.15):int(gm * 0.85)]
        mid_r = g[int(gh * 0.15):int(gh * 0.85), :]
        t = find_contig_sleeve(mid_c, axis=1, max_trim=int(gh * 0.12), from_end=False) * step
        b = min(h - 1, find_contig_sleeve(mid_c, axis=1, max_trim=int(gh * 0.12), from_end=True) * step)
        l = find_contig_sleeve(mid_r, axis=0, max_trim=int(gm * 0.14), from_end=False) * step
        r = min(w - 1, find_contig_sleeve(mid_r, axis=0, max_trim=int(gm * 0.14), from_end=True) * step)

        trimmed_any = (t > 4) or (b < h - 5) or (l > 4) or (r < w - 5)
        if trimmed_any and (b - t) > h * 0.74 and (r - l) > w * 0.74:
            cropped = card[t:b + 1, l:r + 1]
            return cv2.resize(cropped, (w, h), interpolation=cv2.INTER_CUBIC), True
        return card, False

    @staticmethod
    def _score_upright(card: np.ndarray) -> float:
        """
        Heuristic upright score using universal Battle Spirits layout cues:
        - Upper half holds the colorful detailed illustration + circular Cost Orb (higher brightness & saturation)
        - Lower half holds the darker/structured effect text box + copyright/card-no footer
        """
        h, w = card.shape[:2]
        small = cv2.resize(card, (118, 172), interpolation=cv2.INTER_AREA) if w > 140 else card
        sh, sw = small.shape[:2]
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        v_top = float(hsv[int(sh * 0.08):int(sh * 0.44), int(sw * 0.12):int(sw * 0.88), 2].mean())
        v_bot = float(hsv[int(sh * 0.56):int(sh * 0.90), int(sw * 0.12):int(sw * 0.88), 2].mean())
        s_top = float(hsv[int(sh * 0.06):int(sh * 0.44), int(sw * 0.06):int(sw * 0.90), 1].mean())
        s_bot = float(hsv[int(sh * 0.56):int(sh * 0.92), int(sw * 0.06):int(sw * 0.90), 1].mean())
        # Cost orb in top-left (y: 3..16%, x: 3..24%) has higher color saturation & luminance than bottom-right footer
        tl_v = float(hsv[int(sh * 0.03):int(sh * 0.16), int(sw * 0.03):int(sw * 0.24), 2].mean())
        br_v = float(hsv[int(sh * 0.84):int(sh * 0.97), int(sw * 0.76):int(sw * 0.97), 2].mean())
        # 🤖 AI 修正 (2026-12-27): 白/薄色カードの下半分テキスト欄は明度が高く上下反転誤判定していたため彩度差(s_top-s_bot)を重視
        return (v_top - v_bot) * 0.35 + (s_top - s_bot) * 0.85 + (tl_v - br_v) * 0.20

    @staticmethod
    def _refine_bright_sep_box(
        mask: np.ndarray,
        gx_abs: np.ndarray,
        gy_abs: np.ndarray,
        cnt: np.ndarray,
    ) -> Tuple[int, int, int, int] | None:
        """🤖 AI 追記 (2026-12-27): bright_sep 輪郭から隣接白紙のはみ出しを密度トリミング＋Sobel境界スナップで除去する。"""
        sh, sw = mask.shape[:2]
        # 🤖 AI 修正 (2026-12-29): 遠景カード検出のため bright_sep の面積下限も 0.005 へ統一
        if cv2.contourArea(cnt) / float(max(sh * sw, 1)) < 0.005:
            return None
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < 20 or bh < 20:
            return None

        sub = mask[by:by + bh, bx:bx + bw] > 0
        ys = np.where(sub.mean(axis=1) >= 0.55)[0]
        xs = np.where(sub.mean(axis=0) >= 0.55)[0]
        if len(ys) < 16 or len(xs) < 16:
            return None
        ty0, ty1 = by + int(ys[0]), by + int(ys[-1])
        tx0, tx1 = bx + int(xs[0]), bx + int(xs[-1])

        # 2段目トリミングで残った細い連結橋を除去
        sub2 = mask[ty0:ty1 + 1, tx0:tx1 + 1] > 0
        ys2 = np.where(sub2.mean(axis=1) >= 0.60)[0]
        xs2 = np.where(sub2.mean(axis=0) >= 0.60)[0]
        if len(ys2) >= 16 and len(xs2) >= 16:
            ty0, ty1 = ty0 + int(ys2[0]), ty0 + int(ys2[-1])
            tx0, tx1 = tx0 + int(xs2[0]), tx0 + int(xs2[-1])

        tw, th = tx1 - tx0, ty1 - ty0
        if tw < 16 or th < 16:
            return None

        pad_y = max(3, int(th * 0.08))
        pad_x = max(3, int(tw * 0.08))
        ix0, ix1 = tx0 + int(tw * 0.15), tx1 - int(tw * 0.15)
        iy0, iy1 = ty0 + int(th * 0.15), ty1 - int(th * 0.15)
        if ix1 <= ix0 or iy1 <= iy0:
            return tx0, ty0, tx1, ty1

        def snap_y(s0: int, s1: int) -> int:
            a, b = max(0, s0), min(sh, s1)
            if b <= a:
                return max(0, min(sh - 1, s0))
            return a + int(np.argmax(gy_abs[a:b, ix0:ix1].mean(axis=1)))

        def snap_x(s0: int, s1: int) -> int:
            a, b = max(0, s0), min(sw, s1)
            if b <= a:
                return max(0, min(sw - 1, s0))
            return a + int(np.argmax(gx_abs[iy0:iy1, a:b].mean(axis=0)))

        best_t = snap_y(ty0 - pad_y, ty0 + pad_y + 1)
        best_b = snap_y(ty1 - pad_y, ty1 + pad_y + 1)
        best_l = snap_x(tx0 - pad_x, tx0 + pad_x + 1)
        best_r = snap_x(tx1 - pad_x, tx1 + pad_x + 1)

        # 隣接白紙が左右に連結して幅広(aspect < 1.38)な場合、BS物理比(1.458)付近の内側エッジへスナップ
        nh, nw = best_b - best_t, best_r - best_l
        if nh > nw > 0 and (nh / float(nw)) < 1.38:
            target_w = nh / 1.458
            cand_r = snap_x(int(best_l + target_w * 0.94), int(best_l + target_w * 1.06) + 1)
            score_r = float(gx_abs[iy0:iy1, cand_r].mean()) if 0 <= cand_r < sw else 0.0
            cand_l = snap_x(int(best_r - target_w * 1.06), int(best_r - target_w * 0.94) + 1)
            score_l = float(gx_abs[iy0:iy1, cand_l].mean()) if 0 <= cand_l < sw else 0.0
            if score_r >= score_l and score_r > 12.0:
                best_r = cand_r
            elif score_l > 12.0:
                best_l = cand_l

        if best_r <= best_l + 16 or best_b <= best_t + 16:
            return None
        return best_l, best_t, best_r, best_b

    def warp_card(self, img: np.ndarray, det: DetectedCard, force_low_res: bool = False) -> WarpedCard:
        """Warp detected card polygon to canonical portrait aspect ratio (59:86), adapting resolution."""
        # 🤖 AI 修正 (2026-12-29): ライブ高速モード(force_low_res=True)では180x262高速ワープへ固定し10fps/0.1s目標を担保
        is_high_res = (not force_low_res) and (det.long_side_px >= 380.0)
        if is_high_res:
            out_w, out_h = 885, 1290
        else:
            out_w, out_h = 180, 262

        pts = det.box.astype(np.float32)
        center = pts.mean(axis=0)
        angles = np.arctan2(pts[:, 1] - center[1], pts[:, 0] - center[0])
        pts = pts[np.argsort(angles)]  # Clockwise in image space
        if np.linalg.norm(pts[1] - pts[0]) > np.linalg.norm(pts[2] - pts[1]):
            pts = np.roll(pts, 1, axis=0)

        dst = np.array(
            [[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]],
            dtype=np.float32,
        )
        M = cv2.getPerspectiveTransform(pts, dst)
        # 🤖 AI 修正 (2026-12-29): 高解像度スチルは INTER_CUBIC で文字輪郭を鮮明にワープ
        warp_flag = cv2.INTER_CUBIC if is_high_res else cv2.INTER_LINEAR
        warped = cv2.warpPerspective(img, M, (out_w, out_h), flags=warp_flag)
        if is_high_res:
            trimmed, was_sleeved = self._trim_matte_sleeve(warped)
            rot180 = cv2.rotate(trimmed, cv2.ROTATE_180)
            if self._score_upright(rot180) > self._score_upright(trimmed):
                primary, alt = rot180, trimmed
            else:
                primary, alt = trimmed, rot180
        else:
            # Low-res live video: skip sleeve trim & upright scoring (VisualMemory tests both 0/180 in <1ms)
            primary = warped
            alt = cv2.rotate(warped, cv2.ROTATE_180)
            was_sleeved = False

        return WarpedCard(
            detection=det,
            image=primary,
            image_180=alt,
            dhash=compute_dhash(primary),
            was_sleeved=was_sleeved,
            is_high_res=is_high_res,
        )
