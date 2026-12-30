# 🤖 AI 作成 (Claude Fable 5.2): カード領域の検出 (学習モデルなし・OpenCV のみ)
"""フレームからカードの四角形を検出する。

方針:
    1. 縮小した作業画像で背景色 (マット/敷物) を推定する。照明むらは 2 次曲面で補正する
    2. 背景と異なる領域を前景とし、連結成分ごとに四角形を当てはめる
    3. カードらしい大きさ・縦横比・凸性のものを残す
    4. 黒いスリーブ/台紙に入ったカードは、領域内の「黒でない部分」から内側の四角形も候補に出す
       (内側と外側のどちらが正しいかは識別側のスコアで決める)
    5. 画像の端に接する領域は、一部しか写っていないカードなので捨てる。ただしスリーブの端が接しているだけで、
       内側のカード本体が画像の中に収まっているものは残す

学習済みの検出モデルを使わないので、メモリ消費が小さく 1 フレーム数 ms で動く。
前提: 背景がほぼ一様な色で、カード同士が接していないこと。
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

CARD_ASPECT = 88.0 / 63.0  # 長辺 / 短辺


@dataclass
class DetectConfig:
    work_long: int = 512          # 作業画像の長辺 (px)
    min_area_frac: float = 0.006  # フレーム面積に対するカードの最小割合
    max_area_frac: float = 0.60
    aspect_min: float = 1.12      # 長辺/短辺の許容範囲 (遠近・スリーブ込み)
    aspect_max: float = 1.80
    min_solidity: float = 0.86    # 領域面積 / 凸包面積 (穴は埋めた後)
    min_rect_fill: float = 0.82   # 凸包面積 / 四角形面積
    z_thr: float = 4.5            # 背景からの外れ度 (チャネル別標準偏差で正規化) のしきい値
    sigma_floor_l: float = 2.0    # 背景の標準偏差の下限 (明度)。一様すぎる背景での過検出を防ぐ
    sigma_floor_ab: float = 0.8   # 同 (色度)
    dark_ratio: float = 0.56      # 背景の明度 × この値より暗い部分をスリーブ (黒) とみなす
    inner_min_frac: float = 0.45  # 内側候補の面積比の範囲 (外側に対して)
    inner_max_frac: float = 0.94
    border_margin: int = 2        # 画像端からこの距離以内に届く領域を「端に接している」とみなす (作業画像の px)
    border_inner_margin: int = 3  # 端に接する領域を残す条件: 内側 (カード本体) の四角形が端からこの距離より離れている
    border_bbox_aspect: float = 2.2  # 端に接する領域のうち、外接矩形がこれより細長いものは調べずに捨てる (床・壁など)
    max_cards: int = 12


@dataclass
class Candidate:
    """カード 1 枚の検出結果。四角形は元画像座標の 4 点 (時計回り、0-1 が短辺)。

    outer: 背景から分離した領域 (スリーブ/台紙を含むことがある)
    inner: 領域内の「黒でない部分」(スリーブ内のカード本体)。なければ None
    """

    outer: np.ndarray                     # (4, 2) float32
    inner: np.ndarray | None = None
    area: float = 0.0
    solidity: float = 0.0

    @property
    def kind(self) -> str:
        return "sleeved" if self.inner is not None else "plain"

    @property
    def quad(self) -> np.ndarray:
        """カード本体として最も確からしい四角形。"""
        return self.inner if self.inner is not None else self.outer

    @property
    def alternates(self) -> list[np.ndarray]:
        return [self.outer] if self.inner is not None else []

    @property
    def center(self) -> tuple[float, float]:
        c = self.outer.mean(axis=0)
        return float(c[0]), float(c[1])


def order_quad(pts: np.ndarray) -> np.ndarray:
    """4 点を時計回りに並べ、0-1 と 2-3 が短辺になるようにする。

    カードの上下 (180 度) はここでは決めない (識別時に両方を試す)。
    先頭は 2 本の短辺のうち画像上で上にある側の左端。
    """
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    c = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]  # 画像座標 (y 下向き) で時計回り
    d01 = np.linalg.norm(pts[1] - pts[0]) + np.linalg.norm(pts[3] - pts[2])
    d12 = np.linalg.norm(pts[2] - pts[1]) + np.linalg.norm(pts[0] - pts[3])
    if d01 > d12:
        pts = np.roll(pts, -1, axis=0)
    top = pts[0] + pts[1]
    bottom = pts[2] + pts[3]
    # 上側の短辺を先頭に。横向き (短辺が左右) のときは左側を先頭にする
    if abs(top[1] - bottom[1]) > abs(top[0] - bottom[0]):
        swap = top[1] > bottom[1]
    else:
        swap = top[0] > bottom[0]
    if swap:
        pts = np.roll(pts, -2, axis=0)
    return pts


def align_corners(quad: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """quad の角の並びを ref に最も近い巡回シフトへ合わせる。"""
    best, best_cost = 0, float("inf")
    for shift in range(4):
        cost = float(np.linalg.norm(np.roll(quad, -shift, axis=0) - ref, axis=1).sum())
        if cost < best_cost:
            best, best_cost = shift, cost
    return np.roll(quad, -best, axis=0)


def quad_metrics(quad: np.ndarray) -> tuple[float, float, float]:
    """(面積, 長辺/短辺, 短辺の長さ) を返す。"""
    q = quad.astype(np.float32)
    short = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[3] - q[2])) / 2
    long = (np.linalg.norm(q[2] - q[1]) + np.linalg.norm(q[0] - q[3])) / 2
    area = float(cv2.contourArea(q))
    return area, float(long / max(short, 1e-6)), float(short)


def _line_intersection(l1: np.ndarray, l2: np.ndarray) -> np.ndarray | None:
    """fitLine 形式 (vx, vy, x0, y0) の 2 直線の交点。"""
    vx1, vy1, x1, y1 = l1
    vx2, vy2, x2, y2 = l2
    den = vx1 * vy2 - vy1 * vx2
    if abs(den) < 1e-6:
        return None
    t = ((x2 - x1) * vy2 - (y2 - y1) * vx2) / den
    return np.array([x1 + t * vx1, y1 + t * vy1], dtype=np.float32)


def _refine_quad(hull_pts: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """各辺に近い輪郭点へ直線を当てはめ、その交点を角とする (角の丸みの影響を除く)。"""
    pts = hull_pts.reshape(-1, 2).astype(np.float32)
    if len(pts) < 8:
        return quad
    lines = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        ab = b - a
        length = float(np.linalg.norm(ab))
        if length < 4:
            return quad
        u = ab / length
        rel = pts - a
        along = rel @ u
        perp = np.abs(rel[:, 0] * u[1] - rel[:, 1] * u[0])
        sel = (along > 0.14 * length) & (along < 0.86 * length) & (perp < max(2.5, 0.05 * length))
        if int(sel.sum()) < 4:
            return quad
        vx, vy, x0, y0 = cv2.fitLine(pts[sel], cv2.DIST_L2, 0, 0.01, 0.01).ravel()
        lines.append(np.array([vx, vy, x0, y0], dtype=np.float32))
    out = np.zeros((4, 2), np.float32)
    for i in range(4):
        p = _line_intersection(lines[i - 1], lines[i])
        if p is None or float(np.linalg.norm(p - quad[i])) > 0.2 * float(np.linalg.norm(quad[i] - quad[i - 1])) + 4:
            return quad
        out[i] = p
    return out


def _fit_quad(contour: np.ndarray, dense: np.ndarray | None = None) -> tuple[np.ndarray, float, float]:
    """輪郭に四角形を当てはめる。(quad, 凸包面積, 輪郭面積) を返す。"""
    hull = cv2.convexHull(contour)
    hull_area = float(cv2.contourArea(hull))
    cnt_area = float(cv2.contourArea(contour))
    rect = cv2.boxPoints(cv2.minAreaRect(hull)).astype(np.float32)
    peri = cv2.arcLength(hull, True)
    quad = None
    for eps in (0.02, 0.03, 0.045, 0.06, 0.08):
        approx = cv2.approxPolyDP(hull, eps * peri, True)
        if len(approx) == 4:
            quad = approx.reshape(4, 2).astype(np.float32)
            break
    rect_area = float(cv2.contourArea(rect))
    if quad is None or rect_area <= 0 or not (0.78 <= cv2.contourArea(quad) / rect_area <= 1.03):
        quad = rect
    quad = order_quad(quad)
    quad = _refine_quad(dense if dense is not None else hull, quad)
    return order_quad(quad), hull_area, cnt_area


_BASIS_CACHE: dict[tuple[int, int], np.ndarray] = {}


def _poly_basis(h: int, w: int) -> np.ndarray:
    key = (h, w)
    basis = _BASIS_CACHE.get(key)
    if basis is None:
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        xs = xs / max(w - 1, 1) * 2 - 1
        ys = ys / max(h - 1, 1) * 2 - 1
        basis = np.stack([np.ones_like(xs), xs, ys, xs * xs, xs * ys, ys * ys], axis=-1)
        if len(_BASIS_CACHE) > 8:
            _BASIS_CACHE.clear()
        _BASIS_CACHE[key] = basis
    return basis


def foreground_mask(small_bgr: np.ndarray, cfg: DetectConfig) -> tuple[np.ndarray, np.ndarray, dict]:
    """作業画像から前景マスクを作る。

    背景 (敷物) の色を「位置の 2 次曲面 + チャネル別の標準偏差」でモデル化し、
    そこから統計的に外れた画素を前景とする。明度は敷物の毛並みで大きく揺れ、
    色度はほとんど揺れないので、チャネルごとに正規化すると黒いスリーブも
    色の薄いカードも背景から分離できる。
    戻り値: (前景マスク, [明度, 背景の明度] の 2 チャネル画像, 診断情報)
    """
    blur = cv2.GaussianBlur(small_bgr, (5, 5), 0)
    lab = cv2.cvtColor(blur, cv2.COLOR_BGR2LAB).astype(np.float32)
    h, w = lab.shape[:2]
    step = 4
    sub = lab[::step, ::step].reshape(-1, 3)
    basis = _poly_basis(h, w)
    sub_basis = basis[::step, ::step].reshape(-1, 6)
    floor = np.array([cfg.sigma_floor_l, cfg.sigma_floor_ab, cfg.sigma_floor_ab], np.float32)

    med = np.median(sub, axis=0)
    res = sub - med
    sig = np.maximum(np.median(np.abs(res), axis=0) * 1.4826, floor)
    bg_sel = (np.abs(res) / sig < 2.5).all(axis=1)
    coef = np.zeros((6, 3), np.float32)
    coef[0] = med
    for _ in range(2):
        if int(bg_sel.sum()) < 60:
            break
        coef, *_ = np.linalg.lstsq(sub_basis[bg_sel], sub[bg_sel], rcond=None)
        res = sub - sub_basis @ coef
        sig = np.maximum(np.median(np.abs(res[bg_sel]), axis=0) * 1.4826, floor)
        bg_sel = np.sqrt(((res / sig) ** 2).sum(axis=1)) < 3.5

    bg = (basis.reshape(-1, 6) @ coef.astype(np.float32)).reshape(h, w, 3)
    diff = cv2.absdiff(lab, bg.astype(np.float32))
    sq = cv2.multiply(diff, diff)
    z = cv2.sqrt(cv2.transform(sq, (1.0 / (sig * sig)).reshape(1, 3).astype(np.float32)))
    fg = (z > cfg.z_thr).astype(np.uint8) * 255
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k3)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k5)
    info = {"bgFrac": float(bg_sel.mean()), "sigma": [round(float(v), 2) for v in sig],
            "bgLab": [round(float(v), 1) for v in med]}
    return fg, np.dstack([lab[..., 0], bg[..., 0]]), info


def detect_cards(bgr: np.ndarray, cfg: DetectConfig | None = None, debug: dict | None = None) -> list[Candidate]:
    """BGR 画像からカード候補を検出する。"""
    cfg = cfg or DetectConfig()
    h, w = bgr.shape[:2]
    scale = cfg.work_long / float(max(h, w))
    if scale < 1.0:
        small = cv2.resize(bgr, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    else:
        small, scale = bgr, 1.0
    sh, sw = small.shape[:2]
    frame_area = float(sh * sw)

    fg, light, info = foreground_mask(small, cfg)
    lum, bg_lum = light[..., 0], light[..., 1]
    contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if debug is not None:
        debug.update(info)
        debug.update({"scale": scale, "fg": fg, "contours": len(contours), "rejected": []})

    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    out: list[Candidate] = []
    m = cfg.border_margin
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < cfg.min_area_frac * frame_area or area > cfg.max_area_frac * frame_area:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        at_border = x <= m or y <= m or x + bw >= sw - m or y + bh >= sh - m
        if at_border and max(bw, bh) > cfg.border_bbox_aspect * min(bw, bh):
            if debug is not None:
                debug["rejected"].append(("border", (x, y, bw, bh)))
            continue
        outer, hull_area, cnt_area = _fit_quad(cnt, cnt)
        q_area, aspect, _short = quad_metrics(outer)
        if q_area <= 0 or hull_area <= 0:
            continue
        solidity = cnt_area / hull_area
        rect_fill = hull_area / q_area
        if (solidity < cfg.min_solidity or rect_fill < cfg.min_rect_fill
                or not (cfg.aspect_min <= aspect <= cfg.aspect_max)):
            if debug is not None:
                debug["rejected"].append(("shape", (x, y, bw, bh), round(solidity, 2), round(rect_fill, 2), round(aspect, 2)))
            continue

        # 領域内の「黒でない部分」= スリーブ/台紙の内側にあるカード本体
        region = np.zeros((bh, bw), np.uint8)
        cv2.drawContours(region, [cnt - [x, y]], -1, 255, -1)
        roi_l = lum[y:y + bh, x:x + bw]
        dark_thr = bg_lum[y:y + bh, x:x + bw] * cfg.dark_ratio
        bright = ((roi_l >= dark_thr) & (region > 0)).astype(np.uint8) * 255
        region_px = max(float(cv2.countNonZero(region)), 1.0)
        dark_frac = 1.0 - float(cv2.countNonZero(bright)) / region_px
        inner_quad = None
        if dark_frac > 0.05:
            bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
            bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, k5)
            in_cnts, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            if in_cnts:
                big = max(in_cnts, key=cv2.contourArea) + [x, y]
                cand, c_hull, _c_area = _fit_quad(big, big)
                c_area, c_aspect, _ = quad_metrics(cand)
                frac = c_area / q_area
                if (cfg.inner_min_frac <= frac <= cfg.inner_max_frac
                        and cfg.aspect_min <= c_aspect <= cfg.aspect_max
                        and c_hull / max(c_area, 1e-6) >= 0.80):
                    inner_quad = cand

        if at_border:
            # 端に接している領域: スリーブの端が切れている (または端のすぐそばにある) だけで、内側のカード本体が
            # 画像の中に収まっていれば残す。本体まで切れているもの・スリーブなしのものは四角形を決められないので捨てる
            lim = float(cfg.border_inner_margin)
            clear = (inner_quad is not None and float(inner_quad[:, 0].min()) > lim and float(inner_quad[:, 1].min()) > lim
                     and float(inner_quad[:, 0].max()) < sw - 1 - lim and float(inner_quad[:, 1].max()) < sh - 1 - lim)
            if not clear:
                if debug is not None:
                    debug["rejected"].append(("border", (x, y, bw, bh)))
                continue

        inv = 1.0 / scale
        if inner_quad is not None:
            inner_quad = align_corners(inner_quad, outer)
        out.append(Candidate(outer=outer * inv, inner=None if inner_quad is None else inner_quad * inv,
                             area=q_area * inv * inv, solidity=solidity))

    out.sort(key=lambda c: c.area, reverse=True)
    out = out[: cfg.max_cards]
    # 🤖 AI 追記 (2026-12-30): 非一様背景(sigma膨張)またはチラシ等の大枠(>20%面積)検出時に多手がかり補完検出を実行
    full_area = float(h * w)
    has_giant = any(c.area > 0.20 * full_area for c in out)
    if not out or has_giant or (len(out) < 6 and (info["sigma"][0] > 22.0 or info["sigma"][2] > 10.0)):
        extra = _detect_cluttered_fallback(bgr, cfg)
        if extra:
            # 大枠(チラシ等)の内側にカード候補が見つかった場合は大枠を除外して内側候補を採用
            out = [
                cur for cur in out
                if not (
                    cur.area > 0.20 * full_area
                    and any(cv2.pointPolygonTest(cur.outer.astype(np.float32), cand.center, False) >= 0 for cand in extra)
                )
            ]
            for cand in extra:
                if all(_quad_iou(cand.outer, cur.outer) < 0.30 for cur in out):
                    out.append(cand)
            if len(out) >= 3:
                med_a = float(np.median([c.area for c in out]))
                out = [c for c in out if 0.30 * med_a <= c.area <= 2.60 * med_a]
            out.sort(key=lambda c: c.area, reverse=True)
            out = out[: cfg.max_cards]
    # 表示順を安定させる: 上から下、左から右
    out.sort(key=lambda c: (round(c.center[1] / max(h, 1) * 6), c.center[0]))
    return out


# 🤖 AI 追記 (2026-12-30): 非一様背景(木目机+印刷チラシ+畳等)向けの多手がかり輪郭検出
def _quad_iou(a: np.ndarray, b: np.ndarray) -> float:
    ia, _ = cv2.intersectConvexConvex(a.astype(np.float32), b.astype(np.float32))
    u = cv2.contourArea(a.astype(np.float32)) + cv2.contourArea(b.astype(np.float32)) - ia
    return float(ia / u) if u > 0 else 0.0


def _detect_cluttered_fallback(bgr: np.ndarray, cfg: DetectConfig) -> list[Candidate]:
    """単一背景仮定が崩れた画角で、適応二値化・寒色/彩度・勾配マスクの RETR_TREE 輪郭からカード候補を抽出する。"""
    h, w = bgr.shape[:2]
    scale = min(1.0, max(cfg.work_long, 640) / float(max(h, w)))
    small = cv2.resize(bgr, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1.0 else bgr
    sh, sw = small.shape[:2]
    frame_area = float(sh * sw)
    blur = cv2.GaussianBlur(small, (3, 3), 0)
    lab = cv2.cvtColor(blur, cv2.COLOR_BGR2LAB)
    L, A, B = cv2.split(lab)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    k3 = np.ones((3, 3), np.uint8)

    at10 = cv2.adaptiveThreshold(L, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 45, 10)
    at18 = cv2.adaptiveThreshold(L, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 45, 18)
    chroma = np.sqrt((A.astype(np.float32) - 128.0) ** 2 + (B.astype(np.float32) - 128.0) ** 2)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    ed_mask = cv2.dilate((cv2.magnitude(gx, gy) > 34.0).astype(np.uint8) * 255, k3)

    masks = [
        ("cool122", cv2.morphologyEx((B < 122).astype(np.uint8) * 255, cv2.MORPH_CLOSE, k3)),
        ("cool126", cv2.morphologyEx((B < 126).astype(np.uint8) * 255, cv2.MORPH_OPEN, k3)),
        ("at10", cv2.morphologyEx(at10, cv2.MORPH_CLOSE, k3)),
        ("at10_b", cv2.morphologyEx(255 - at10, cv2.MORPH_OPEN, k3)),
        ("at18", cv2.morphologyEx(at18, cv2.MORPH_CLOSE, k3)),
        ("L105_inv", (L >= 105).astype(np.uint8) * 255),
        ("L120", cv2.morphologyEx((L < 120).astype(np.uint8) * 255, cv2.MORPH_CLOSE, k3)),
        ("nw10", cv2.morphologyEx(((chroma > 10.0) | (L < 110)).astype(np.uint8) * 255, cv2.MORPH_OPEN, k3)),
        ("canny", cv2.dilate(cv2.Canny(gray, 40, 120), k3)),
        ("grad_inv", 255 - ed_mask),
    ]

    edges_g = cv2.Canny(gray, 35, 110)
    raw: list[tuple[float, float, np.ndarray, float]] = []
    for tag, mask in masks:
        cnts, _ = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE)
        for cnt in cnts:
            area = cv2.contourArea(cnt)
            if not (cfg.min_area_frac * frame_area <= area <= 0.16 * frame_area):
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            if x <= 1 or y <= 1 or x + bw >= sw - 1 or y + bh >= sh - 1:
                continue
            outer, ha, ca = _fit_quad(cnt, cnt)
            qa, asp, _ = quad_metrics(outer)
            if qa <= 0 or ha <= 0:
                continue
            sol, rf = ca / ha, ha / qa
            if sol < 0.78 or rf < 0.80 or not (cfg.aspect_min <= asp <= cfg.aspect_max):
                continue
            patch = gray[y:y + bh, x:x + bw]
            ed = float((edges_g[y:y + bh, x:x + bw] > 0).mean())
            if patch.size == 0 or float(patch.std()) < 14.0 or ed < 0.015:
                continue
            sc = rf * 0.55 + sol * 0.45 + (0.04 if tag in ("at10", "at18", "L120", "nw10") else 0.0)
            raw.append((sc, qa, outer, sol))

    raw.sort(key=lambda r: -r[0])
    kept: list[tuple[float, float, np.ndarray, float]] = []
    for item in raw:
        if all(_quad_iou(item[2], k[2]) < 0.30 for k in kept):
            kept.append(item)
    if len(kept) >= 3:
        med = float(np.median([k[1] for k in kept]))
        kept = [k for k in kept if 0.30 * med <= k[1] <= 2.60 * med]

    inv = 1.0 / scale
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    results: list[Candidate] = []
    for _sc, qa, outer, sol in kept[: cfg.max_cards]:
        # 🤖 AI 追記 (2026-12-30): 黒スリーブ外枠を拾った場合も内側カード本体(inner)を抽出して照合精度を確保
        inner_quad = None
        ox, oy, obw, obh = cv2.boundingRect(np.round(outer).astype(np.int32))
        ox0, oy0 = max(0, ox), max(0, oy)
        ox1, oy1 = min(sw, ox + obw), min(sh, oy + obh)
        if ox1 - ox0 >= 20 and oy1 - oy0 >= 20:
            reg = np.zeros((oy1 - oy0, ox1 - ox0), np.uint8)
            cv2.fillConvexPoly(reg, np.round(outer - [ox0, oy0]).astype(np.int32), 255)
            roi_l = L[oy0:oy1, ox0:ox1]
            bright = ((roi_l >= 78) & (reg > 0)).astype(np.uint8) * 255
            reg_px = max(float(cv2.countNonZero(reg)), 1.0)
            dark_frac = 1.0 - float(cv2.countNonZero(bright)) / reg_px
            if 0.06 < dark_frac < 0.55:
                bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, k3)
                bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, k5)
                in_cnts, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
                if in_cnts:
                    big = max(in_cnts, key=cv2.contourArea) + [ox0, oy0]
                    cand_q, c_hull, _ = _fit_quad(big, big)
                    c_area, c_asp, _ = quad_metrics(cand_q)
                    frac = c_area / max(qa, 1e-6)
                    if (cfg.inner_min_frac <= frac <= cfg.inner_max_frac
                            and cfg.aspect_min <= c_asp <= cfg.aspect_max
                            and c_hull / max(c_area, 1e-6) >= 0.80):
                        inner_quad = align_corners(cand_q, outer)
        results.append(
            Candidate(
                outer=outer * inv,
                inner=None if inner_quad is None else inner_quad * inv,
                area=qa * inv * inv,
                solidity=sol,
            )
        )
    return results


def warp_card(bgr: np.ndarray, quad: np.ndarray, out_w: int = 252, out_h: int = 352, flip: bool = False) -> np.ndarray:
    """四角形を正面から見たカード画像に変換する。flip=True で 180 度回した向きにする。

    元のカードが出力よりずっと大きいときは、整数倍の大きさで正面化してから面積平均で縮小する
    (warpPerspective は面積平均に対応しておらず、そのまま縮小すると細かい模様が雑音になるため)。
    """
    src = quad.astype(np.float32)
    if flip:
        src = np.roll(src, -2, axis=0)
    _area, _aspect, short = quad_metrics(quad)
    k = int(min(max(short / float(out_w), 1.0), 8.0))
    w, h = out_w * k, out_h * k
    dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
    m = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(bgr, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if k > 1:
        out = cv2.resize(out, (out_w, out_h), interpolation=cv2.INTER_AREA)
    return out
