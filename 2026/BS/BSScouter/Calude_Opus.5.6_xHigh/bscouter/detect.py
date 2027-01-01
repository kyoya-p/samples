# 🤖 AI生成 (Claude Opus 5.6): カード領域検出 (マット背景差分 + 輪郭線の補助検出)
"""定点カメラで上から見たカードの外形四角形を求める。学習モデルは使わない (CPU で数ms)。

1) 縮小画像の最頻色を背景色とみなし、色差マスクの塊をカード候補とする
2) 背景が一様でない場合だけ、Canny 輪郭の四角形で補う
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

DEFAULTS = {
    "work_side": 640,        # 検出に使う縮小画像の長辺
    "min_area": 0.004,       # 画面に対する最小面積比
    "max_area": 0.45,
    "aspect_min": 1.12,      # 長辺/短辺 (カード実寸 1.40、スリーブ余白と傾きを許容)
    "aspect_max": 1.85,
    "rect_min": 0.86,        # 凸包の面積 / 外接回転矩形の面積
    "solid_min": 0.62,       # 塊の面積 / 凸包の面積
    "levels": [0.6, 0.8, 1.0, 1.35],
    "k_mad": 5.0,            # 背景の色ばらつきに対するしきい値係数
    "thr_min": 11.0,
    "thr_max": 40.0,
    "bg_min": 0.18,          # 背景がこの割合未満なら輪郭線検出も併用
    "max_cards": 12,
}


@dataclass(eq=False)      # 配列を持つため内容比較は不可。同一物かどうかで比べる
class Detection:
    quad: np.ndarray         # 4x2 float32 入力画像座標、時計回り、[0]->[1] が短辺
    score: float
    method: str
    clipped: bool            # 画面端で切れている
    contour: np.ndarray | None = None


def order_quad(p: np.ndarray) -> np.ndarray:
    """時計回りに並べ、[0]->[1] を短辺にする (縦長カードとして切り出すため)。"""
    p = np.asarray(p, np.float32).reshape(4, 2)
    if cv2.contourArea(p, oriented=True) < 0:
        p = p[::-1].copy()
    e = np.linalg.norm(p - np.roll(p, -1, 0), axis=1)
    if e[0] + e[2] > e[1] + e[3]:
        p = np.roll(p, -1, 0)
    return p.astype(np.float32)


def quad_dims(q: np.ndarray) -> tuple[float, float]:
    e = np.linalg.norm(q - np.roll(q, -1, 0), axis=1)
    return float((e[0] + e[2]) / 2), float((e[1] + e[3]) / 2)


def reduce_int(img: np.ndarray, k: int) -> np.ndarray:
    """1/k (整数) の面積平均。端数倍より数倍速い。割り切れない端の k-1 画素までは捨てる。"""
    h, w = img.shape[0] // k, img.shape[1] // k
    return cv2.resize(img[:h * k, :w * k], (w, h), interpolation=cv2.INTER_AREA)


def crop_quad(img: np.ndarray, quad: np.ndarray, w: int, h: int, pad: float = 0.0):
    """四角形を w x h の正面画像へ。戻り値は (画像, 入力座標->切り出し座標の行列)。"""
    px, py = w * pad, h * pad
    dst = np.float32([[px, py], [w - px, py], [w - px, h - py], [px, h - py]])
    M = cv2.getPerspectiveTransform(quad.astype(np.float32), dst)
    qw, qh = quad_dims(quad)
    interp = cv2.INTER_AREA if qh > h * 1.5 else cv2.INTER_LINEAR
    if qh > h * 2:           # 大きく縮小する時は先に面積平均で縮めて折り返しを防ぐ
        x0, y0 = np.maximum(np.floor(quad.min(0)).astype(int) - 4, 0)
        x1, y1 = np.ceil(quad.max(0)).astype(int) + 4
        sub = img[y0:y1, x0:x1]
        k = int(qh / (h * 1.3))
        s = 1 / k if k >= 2 else h * 1.4 / qh
        sm = reduce_int(sub, k) if k >= 2 else cv2.resize(sub, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        A = np.array([[s, 0, -x0 * s], [0, s, -y0 * s], [0, 0, 1]], np.float64)
        return cv2.warpPerspective(sm, M @ np.linalg.inv(A), (w, h), flags=cv2.INTER_LINEAR), M
    return cv2.warpPerspective(img, M, (w, h), flags=cv2.INTER_LINEAR if interp == cv2.INTER_AREA else cv2.INTER_CUBIC), M


class Detector:
    def __init__(self, params: dict | None = None):
        self.p = {**DEFAULTS, **(params or {})}
        self.last: dict = {}

    def detect(self, img: np.ndarray, debug: bool = False) -> list[Detection]:
        p = self.p
        H0, W0 = img.shape[:2]
        s = min(1.0, p["work_side"] / max(H0, W0))
        k = int(0.5 / s)                 # 高解像度の静止画は、先に整数倍で粗く縮めてから目的の大きさにする
        pre = reduce_int(img, k) if k >= 2 else img
        sm = cv2.resize(pre, (max(1, round(W0 * s)), max(1, round(H0 * s))), interpolation=cv2.INTER_AREA) if s < 1 else img
        h, w = sm.shape[:2]
        lab = cv2.GaussianBlur(cv2.cvtColor(sm, cv2.COLOR_BGR2LAB), (0, 0), 1.4)

        # 背景色 = 最頻色のまわりの中央値
        smp = lab[::4, ::4].reshape(-1, 3).astype(np.int32)
        q = (smp[:, 0] >> 4) * 4096 + (smp[:, 1] // 6) * 64 + smp[:, 2] // 6
        mode = np.bincount(q).argmax()
        mq = np.array([mode // 4096, (mode % 4096) // 64, mode % 64])
        near = (np.abs(np.stack([smp[:, 0] >> 4, smp[:, 1] // 6, smp[:, 2] // 6], 1) - mq) <= 1).all(1)
        bg = np.median(smp[near], 0)
        f = (lab.astype(np.float32) - bg.astype(np.float32)) * np.float32([0.6, 1.6, 1.6])
        d = np.sqrt(np.einsum("ijk,ijk->ij", f, f))
        ds = d[::4, ::4].reshape(-1)[near]
        med = float(np.median(ds)); mad = float(np.median(np.abs(ds - med))) + 1e-3
        thr = float(np.clip(med + p["k_mad"] * 1.4826 * mad, p["thr_min"], p["thr_max"]))
        # 絵柄の一部が背景色に近いと輪郭が途切れるため、しきい値を3段階試して良い四角形を採る
        k = max(3, round(max(h, w) / 160) | 1)
        ker = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
        opk = cv2.getStructuringElement(cv2.MORPH_RECT, (2 * k + 1, 2 * k + 1))
        dets: list[Detection] = []
        self.joined: list[np.ndarray] = []       # 縦横比は合わないが四角い塊 (隣接カードの連結候補)
        solid = None; nblob = 0
        for m in p["levels"]:
            mask = (d > thr * m).astype(np.uint8) * 255
            closed = _fill(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, ker))
            opened = cv2.morphologyEx(closed, cv2.MORPH_OPEN, opk)
            cs, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            dets += [x for x in (self._quad(c, w, h, "color") for c in cs) if x]
            if m == 1.0:
                solid, nblob = opened, len(cs)
                bg_ratio = 1 - float(np.count_nonzero(mask)) / mask.size
        dets = _nms(dets)

        # 🤖 AI 修正 (2026-12-28/29): 黒マット反射・チラシ等の大枠混入時も輪郭線検出(edge)を併用する
        has_skewed = any(_skew_ratio(x.quad) > 1.09 or x.score < 0.92 or cv2.contourArea(x.quad) > 0.08 * w * h for x in dets)
        if bg_ratio < p["bg_min"] or not dets or has_skewed:
            dets += self._edges(sm, w, h)
        # 🤖 AI 追記 (2026-12-30): Fable 参考 — 背景分離不能または大枠(チラシ等 >18%面積)混入時は適応二値化・寒色マスクの RETR_TREE 補完を追加
        has_giant = any(cv2.contourArea(x.quad) > 0.18 * w * h for x in dets)
        if not dets or has_giant:
            extra = self._cluttered(sm, w, h)
            if extra:
                dets = [
                    d for d in dets
                    if not (cv2.contourArea(d.quad) > 0.18 * w * h and any(_inside(e.quad, d.quad) for e in extra))
                ]
                dets += extra
        dets = _nms(dets)
        dets = _split_even(dets, self.joined)[: p["max_cards"]]
        for x in dets:
            if x.contour is not None and x.method == "color":
                x.quad = order_quad(_fit_sides(x.contour.reshape(-1, 2).astype(np.float32), x.quad))
            x.contour = None
            x.quad = (x.quad / s).astype(np.float32)
        self.last = {"bg_lab": [round(float(v), 1) for v in bg], "thr": round(thr, 1), "bg_ratio": round(bg_ratio, 3),
                     "blobs": nblob, "scale": round(s, 4)}
        if debug:
            self.last["mask"] = solid
        return dets

    def _quad(self, c, w, h, method) -> Detection | None:
        p = self.p
        area = cv2.contourArea(c)
        if not p["min_area"] * w * h <= area <= p["max_area"] * w * h:
            return None
        hull = cv2.convexHull(c)
        rect = cv2.minAreaRect(hull)
        rw, rh = max(rect[1]), min(rect[1])
        if rh < 8:
            return None
        ha = cv2.contourArea(hull)
        rectness, solidity = ha / (rw * rh), area / ha
        x, y, bw, bh = cv2.boundingRect(c)
        clipped = x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1
        if rectness < p["rect_min"] or solidity < p["solid_min"]:
            return None
        quad = None
        per = cv2.arcLength(hull, True)
        for eps in (0.02, 0.035, 0.05, 0.07):
            ap = cv2.approxPolyDP(hull, eps * per, True)
            if len(ap) == 4 and cv2.isContourConvex(ap):
                if cv2.contourArea(ap) > 0.9 * cv2.contourArea(hull):
                    quad = ap.reshape(4, 2)
                break
        if quad is None:
            quad = cv2.boxPoints(rect)
        quad = order_quad(quad)
        a, b = quad_dims(quad)
        asp = b / max(a, 1)
        lo, hi = (1.0, 2.6) if clipped else (p["aspect_min"], p["aspect_max"])
        if not lo <= asp <= hi:
            if method == "color" and not clipped:
                self.joined.append(quad)
            return None
        if clipped and area > 0.12 * w * h:      # 机の縁・床など画面端の大きな塊
            return None
        return Detection(quad, round(float(min(rectness, 1.0) * (0.6 + 0.4 * solidity)), 3), method, clipped, c)

    def _edges(self, sm, w, h) -> list[Detection]:
        g = cv2.bilateralFilter(cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY), 7, 40, 7)
        out = []
        for lo, hi in ((30, 90), (70, 180)):
            e = cv2.dilate(cv2.Canny(g, lo, hi), np.ones((3, 3), np.uint8))
            cs, _ = cv2.findContours(e, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            for c in cs:
                hull = cv2.convexHull(c)
                if cv2.contourArea(hull) < self.p["min_area"] * w * h:
                    continue
                ap = cv2.approxPolyDP(hull, 0.03 * cv2.arcLength(hull, True), True)
                if len(ap) == 4 and cv2.contourArea(ap) > 0.93 * cv2.contourArea(hull):
                    x = self._quad(ap, w, h, "edge")
                    if x and not x.clipped:
                        out.append(x)
        return out

    # 🤖 AI 追記 (2026-12-30): Fable 参考の非一様背景(机+白チラシ混在)向け適応二値化・寒色マスク補完検出
    def _cluttered(self, sm, w, h) -> list[Detection]:
        blur = cv2.GaussianBlur(sm, (3, 3), 0)
        lab = cv2.cvtColor(blur, cv2.COLOR_BGR2LAB)
        L, A, B = cv2.split(lab)
        g = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
        k3 = np.ones((3, 3), np.uint8)
        at10 = cv2.adaptiveThreshold(L, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 45, 10)
        at18 = cv2.adaptiveThreshold(L, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 45, 18)
        chroma = np.sqrt((A.astype(np.float32) - 128.0) ** 2 + (B.astype(np.float32) - 128.0) ** 2)
        masks = (
            cv2.morphologyEx(at10, cv2.MORPH_CLOSE, k3),
            cv2.morphologyEx(at18, cv2.MORPH_CLOSE, k3),
            cv2.morphologyEx((L < 120).astype(np.uint8) * 255, cv2.MORPH_CLOSE, k3),
            cv2.morphologyEx(((chroma > 10.0) | (L < 110)).astype(np.uint8) * 255, cv2.MORPH_OPEN, k3),
            cv2.morphologyEx((B < 122).astype(np.uint8) * 255, cv2.MORPH_CLOSE, k3),
        )
        eg = cv2.Canny(g, 35, 110)
        out: list[Detection] = []
        for m in masks:
            cs, _ = cv2.findContours(m, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
            for c in cs:
                area = cv2.contourArea(c)
                if not (self.p["min_area"] * w * h <= area <= 0.16 * w * h):
                    continue
                x, y, bw, bh = cv2.boundingRect(c)
                if x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1:
                    continue
                patch = g[y:y + bh, x:x + bw]
                if patch.size == 0 or float(patch.std()) < 14.0 or float((eg[y:y + bh, x:x + bw] > 0).mean()) < 0.015:
                    continue
                det = self._quad(c, w, h, "edge")
                if det and not det.clipped:
                    out.append(det)
        return out


def _fit_sides(pts: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """輪郭点へ各辺の直線を当てはめ直し、角の丸みや欠けの影響を除いた四隅を返す。"""
    seg = pts
    lines = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        d = b - a; L = float(np.hypot(*d))
        if L < 8:
            return quad
        u = d / L; n = np.float32([-u[1], u[0]])
        t = (seg - a) @ u; e = np.abs((seg - a) @ n)
        s = seg[(t > 0.12 * L) & (t < 0.88 * L) & (e < max(2.5, 0.03 * L))]
        if len(s) < 8:
            lines.append((a, u)); continue
        vx, vy, x, y = cv2.fitLine(s, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.float32([x, y]), np.float32([vx, vy])))
    out = []
    for i in range(4):
        (p, u), (q, v) = lines[i - 1], lines[i]
        den = u[0] * v[1] - u[1] * v[0]
        if abs(den) < 0.2:
            return quad
        r = q - p
        out.append(p + u * ((r[0] * v[1] - r[1] * v[0]) / den))
    out = np.float32(out)
    return out if np.abs(out - quad).max() < 0.15 * np.sqrt(abs(cv2.contourArea(quad))) else quad


def _fill(m: np.ndarray) -> np.ndarray:
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return cv2.drawContours(np.zeros_like(m), cs, -1, 255, cv2.FILLED)


def _skew_ratio(q: np.ndarray) -> float:
    """🤖 AI 追記 (2026-12-28): 対辺の長さ比の最大値 (1.0=平行四辺形、大きいほど反射等で歪んだ台形)。"""
    e = np.linalg.norm(q - np.roll(q, -1, 0), axis=1)
    r0 = max(e[0], e[2]) / max(min(e[0], e[2]), 1e-3)
    r1 = max(e[1], e[3]) / max(min(e[1], e[3]), 1e-3)
    return float(max(r0, r1))


def _nms(ds: list[Detection]) -> list[Detection]:
    """重なる候補は、四角形らしさが同程度なら大きい方 (カード全体) を残す。"""
    # 🤖 AI 修正 (2026-12-28): 反射で台形に歪んだcolor候補(skew>1.09)より端正なedge矩形を優先
    ds.sort(key=lambda d: (_skew_ratio(d.quad) > 1.09, d.method != "color", -d.score * cv2.contourArea(d.quad) ** 0.5))
    keep: list[Detection] = []
    for d in ds:
        if all(quad_iou(d.quad, k.quad) < 0.3 and not _inside(d.quad, k.quad) for k in keep):
            keep.append(d)
    return _split_joined(keep, ds)


def _has_peer(d: Detection, keep: list[Detection]) -> bool:
    """同程度の大きさのカードが他にもあるか。斜めから撮ると手前の列だけが大きく写るため、連結した大枠と区別する。"""
    def ok(x):
        a, b = quad_dims(x.quad)
        return not x.clipped and 1.15 <= b / max(a, 1) <= 1.65
    A = cv2.contourArea(d.quad)
    return ok(d) and any(k is not d and ok(k) and 0.77 < cv2.contourArea(k.quad) / A < 1.3 for k in keep)


def _split_joined(keep: list[Detection], ds: list[Detection]) -> list[Detection]:
    """隣のカードとつながって1つの大枠になったものを、内側の個別候補へ戻す。

    1枚のカードも「絵柄」と「文章」の2領域に見えるため、内側に2つあるだけでは判断できない。
    同じ画面のカードは大きさがほぼ同じことを使い、他より明らかに大きい枠だけを対象にする。
    """
    if len(keep) < 3:
        return keep
    med = float(np.median([cv2.contourArea(d.quad) for d in keep]))
    out: list[Detection] = []
    for big in keep:
        A = cv2.contourArea(big.quad)
        inner: list[Detection] = []
        if A > 1.5 * med and not _has_peer(big, keep):
            for d in sorted(ds, key=lambda d: abs(cv2.contourArea(d.quad) / med - 1)):
                a = cv2.contourArea(d.quad)
                if (d is not big and 0.6 * med < a < 1.4 * med and cv2.intersectConvexConvex(d.quad, big.quad)[0] > 0.8 * a
                        and all(cv2.intersectConvexConvex(d.quad, k.quad)[0] < 0.15 * a for k in inner)):
                    inner.append(d)
        out += inner if len(inner) >= 2 else [big]
    return out


def _split_even(keep: list[Detection], joined: list[np.ndarray]) -> list[Detection]:
    """大枠を、他のカードの寸法で割り切れる場合だけ等分する (2〜4枚分まで)。"""
    if len(keep) < 3:
        return keep
    dims = np.float32([quad_dims(d.quad) for d in keep])
    w, h = np.median(dims, 0)
    out: list[Detection] = []
    odd = [q for q in sorted(joined, key=lambda q: -cv2.contourArea(q)) if cv2.contourArea(q) > 1.5 * w * h]
    for d in keep + [Detection(q, 0.7, "color", False) for q in odd]:
        a, b = quad_dims(d.quad)
        if a * b <= 1.5 * w * h or _has_peer(d, keep):
            if all(quad_iou(d.quad, k.quad) < 0.3 for k in out):
                out.append(d)
            continue
        best = None
        for cw, ch in ((w, h), (h, w)):
            nx, ny = max(1, round(a / cw)), max(1, round(b / ch))
            err = max(abs(a / (nx * cw) - 1), abs(b / (ny * ch) - 1))
            if 2 <= nx * ny <= 4 and err < 0.16 and (best is None or err < best[0]):
                best = (err, nx, ny)
        if best is None:
            if d in keep:
                out.append(d)
            continue
        _, nx, ny = best
        p0, p1, p2, p3 = d.quad
        at = lambda u, v: (p0 * (1 - u) + p1 * u) * (1 - v) + (p3 * (1 - u) + p2 * u) * v  # noqa: E731
        for i in range(nx):
            for j in range(ny):
                q = order_quad(np.float32([at(i / nx, j / ny), at((i + 1) / nx, j / ny), at((i + 1) / nx, (j + 1) / ny), at(i / nx, (j + 1) / ny)]))
                if all(quad_iou(q, k.quad) < 0.3 for k in out):
                    out.append(Detection(q, 0.65, "split", False))
    return out


def _inside(a, b) -> bool:
    c = a.mean(0)
    return cv2.pointPolygonTest(b.reshape(-1, 1, 2), (float(c[0]), float(c[1])), False) >= 0


# 🤖 AI 追記 (2026-12-31): 枠に隣のカードが少し入ると、隣のカードの番号がその枠に付いた
def belongs(card: np.ndarray, quad: np.ndarray) -> bool:
    """照合で求めたカードの四隅 card が、枠 quad の中身といえるか (枠の半分以上を占める、または 2 枚連結の枠などでカードの大半が枠内にある)。"""
    card, quad = np.float32(card), np.float32(quad)
    a = cv2.intersectConvexConvex(card, quad)[0]
    return a >= 0.5 * cv2.contourArea(quad) or a >= 0.8 * cv2.contourArea(card)


# 🤖 AI 修正 (2026-12-31): is_piece でも使うため occlude.py から移動
def expand_quad(quad: np.ndarray, scale: float = 1.03, sy: float | None = None) -> np.ndarray:
    """スリーブ余白・輪郭エッジのにじみを除外するため四隅を重心から拡大する (sy 指定時は短辺=scale, 長辺=sy の異方拡大)。"""
    q = np.asarray(quad, np.float32).reshape(4, 2)
    c = q.mean(axis=0, keepdims=True)
    if sy is None:
        return (c + (q - c) * float(scale)).astype(np.float32)
    # [0]->[1] を短辺軸 (x), [1]->[2] を長辺軸 (y) として各軸ごとに拡大
    q = order_quad(q)
    c = q.mean(axis=0, keepdims=True)
    ux = (q[1] - q[0]) + (q[2] - q[3])
    nx = float(np.hypot(*ux))
    if nx < 1e-3:
        return (c + (q - c) * float(scale)).astype(np.float32)
    ux = ux / nx
    uy = np.float32([-ux[1], ux[0]])
    d = q - c
    px = (d @ ux)[:, None] * ux[None, :] * float(scale)
    py = (d @ uy)[:, None] * uy[None, :] * float(sy)
    return (c + px + py).astype(np.float32)


# 🤖 AI 追記 (2026-12-31): 1 枚のカードの一部 (反射した所・スリーブの縁) に付いた余分な枠を、別のカードとして出していた
def is_piece(quad: np.ndarray, card: np.ndarray, same: bool = False) -> bool:
    """quad が、番号の決まったカード card の一部か。内側に 85% 以上入る枠と、カードの 6 割より小さく、スリーブの余白 (左右 11%・上下 7%) まで含めれば 85% 以上入る枠。

    80% 重なって載った別のカードは、大きさがカードと同じで内側に入るのは 0.80 なので含まれない。
    same: 番号も同じ時。映像が急に動くと断片の枠だけ遅れてずれるため、小さい枠は半分が内側にあれば同じカードとみなす。
    """
    quad, card = np.float32(quad), np.float32(card); a = cv2.contourArea(quad); inner = cv2.intersectConvexConvex(quad, card)[0]
    return inner >= 0.85 * a or a < 0.6 * cv2.contourArea(card) and (
        same and inner >= 0.5 * a or cv2.intersectConvexConvex(quad, expand_quad(card, 1.22, 1.14))[0] >= 0.85 * a)


# 🤖 AI 追記 (2026-12-31): 画面の隅に写った床や物の端を、UNK のカードとして出していた (要求仕様のサンプル動画で 300 フレーム中 33)
def edge_scrap(quad: np.ndarray, size: tuple, cards: list) -> bool:
    """番号の無い枠 quad が、画面 (幅・高さ size) の端にかかり、番号の決まったカード cards の 1/3 ほどしか無いか。採取画像の 7 件は、全てカードではなかった"""
    q, wh = np.float32(quad), np.float32(size)
    return bool(cards) and bool((q <= 0.01 * wh).any() or (q >= 0.99 * wh).any()) and cv2.contourArea(q) < 0.35 * float(np.median([cv2.contourArea(np.float32(c)) for c in cards]))


def quad_iou(a: np.ndarray, b: np.ndarray) -> float:
    ia, _ = cv2.intersectConvexConvex(a.astype(np.float32), b.astype(np.float32))
    u = cv2.contourArea(a) + cv2.contourArea(b) - ia
    return float(ia / u) if u > 0 else 0.0
