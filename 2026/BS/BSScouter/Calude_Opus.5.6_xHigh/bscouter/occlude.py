# 🤖 AI生成 (Claude Opus 5.6 設計レビュー P0/P1/P2): 重なり・部分遮蔽カードの局所再探索と正規化相関検証
"""上側カードの射影変換で近傍を同一平面へ正面化し、確定カード領域をピクセル空間でマスク除外して
残存露出帯から高密度 SIFT + 4自由度相似変換 (scale≒1) + 露出域特徴点一致率・2位マージン・
マスク内正規化畳み込み相関で下側カード (同一カード2枚目・3枚階段含む) を同定する。
"""
from __future__ import annotations

import time
from collections import Counter

import cv2
import numpy as np

from .catalog import (
    CARD_H, CARD_W, THUMB_H, THUMB_W, Catalog, Match, base_no, card_corners, extract, _plausible,
)
from .detect import Detection, _inside, order_quad, quad_dims, quad_iou
from .tracker import IDENTIFIED, TENTATIVE, UNKNOWN, VERIFIED, Track, look_of, reading_order

# 近傍正面化キャンバスの余白 (基準カード 290x420 に対し周囲約 1 カード分)
_PAD_X = 280
_PAD_Y = 400
_PATCH_W = CARD_W + 2 * _PAD_X
_PATCH_H = CARD_H + 2 * _PAD_Y
_CARD_RECT = np.float32([[0, 0], [CARD_W, 0], [CARD_W, CARD_H], [0, CARD_H]])
_ANCHOR_DST = _CARD_RECT + np.float32([_PAD_X, _PAD_Y])
_S_THUMB = np.diag([THUMB_W / CARD_W, THUMB_H / CARD_H, 1.0])
_HALF4 = np.diag([4.0, 4.0, 1.0])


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


def _rectify_similarity(anchor_q: np.ndarray, dst_q: np.ndarray) -> np.ndarray:
    """anchor_q -> dst_q の 4 自由度相似変換 (3x3)。射影変換のコーナー誤差がカード外へ増幅するのを防ぐ。"""
    M, _ = cv2.estimateAffinePartial2D(anchor_q.reshape(-1, 1, 2).astype(np.float32), dst_q.reshape(-1, 1, 2).astype(np.float32))
    if M is None:
        return cv2.getPerspectiveTransform(anchor_q.astype(np.float32), dst_q.astype(np.float32))
    return np.array([[M[0, 0], M[0, 1], M[0, 2]], [M[1, 0], M[1, 1], M[1, 2]], [0.0, 0.0, 1.0]], np.float64)


def _norm_blur(img: np.ndarray, mask_f: np.ndarray, ksize: tuple[int, int], sigma: float) -> np.ndarray:
    """可視マスク内のみで重み正規化したガウシアン平滑化 (上側カード色の混入を防止)。"""
    num = cv2.GaussianBlur(img * mask_f[..., None], ksize, sigma)
    den = cv2.GaussianBlur(mask_f, ksize, sigma)[..., None]
    return num / np.maximum(den, 1e-4)


def masked_similarity_norm(
    a: np.ndarray,
    b: np.ndarray,
    vis_mask: np.ndarray,
    *,
    min_px: int = 36,
    min_ratio: float = 0.12,
) -> float:
    """vis_mask (>0 が露出領域、THUMB_H x THUMB_W) 内で正規化平滑化を行い、可視ピクセルのみで類似度を算出する。"""
    m_full = (vis_mask > 0).astype(np.float32)
    vis_frac = float(m_full.mean())
    if vis_frac < min_ratio * 0.8:
        return -1.0
    af = a.astype(np.float32)
    bf = b.astype(np.float32)
    a_s = _norm_blur(af, m_full, (3, 3), 0)
    b_s = _norm_blur(bf, m_full, (3, 3), 0)
    ha = a_s - _norm_blur(a_s, m_full, (0, 0), 5)
    hb = b_s - _norm_blur(b_s, m_full, (0, 0), 5)

    # 露出幅が狭い時は外縁トリムを薄くして情報欠落を防ぐ
    if vis_frac >= 0.30:
        ys, xs = slice(2, -2), slice(3, -3)
    else:
        ys, xs = slice(1, -1), slice(1, -1)
    m_all = vis_mask[ys, xs] > 0
    if int(m_all.sum()) < max(min_px, int(m_all.size * min_ratio)):
        return -1.0

    def mncc(x: np.ndarray, y: np.ndarray, m: np.ndarray) -> float:
        xv = x[m]
        yv = y[m]
        xv = xv - xv.mean(0)
        yv = yv - yv.mean(0)
        return float((xv * yv).sum() / (np.sqrt((xv * xv).sum() * (yv * yv).sum()) + 1e-6))

    s_all = mncc(ha[ys, xs], hb[ys, xs], m_all)
    m_top = vis_mask[3:23, 2:-2] > 0
    if int(m_top.sum()) >= max(20, int(m_top.size * max(min_ratio, 0.14))):
        return 0.5 * s_all + 0.5 * mncc(a_s[3:23, 2:-2], b_s[3:23, 2:-2], m_top)
    return s_all


def overlap_front_corr(
    th_a: np.ndarray, ref_a: np.ndarray, H_a: np.ndarray, quad_b: np.ndarray, scale: float
) -> float:
    """候補 A が他候補 B との重なり領域内でどれだけ実画像と一致するか (前後関係判定用)。"""
    inv_m = _S_THUMB @ np.linalg.inv(H_a)
    inter = np.zeros((THUMB_H, THUMB_W), np.uint8)
    pts = cv2.perspectiveTransform((quad_b * scale).reshape(-1, 1, 2).astype(np.float32), inv_m).reshape(-1, 2)
    cv2.fillConvexPoly(inter, np.round(pts).astype(np.int32), 255)
    if int((inter > 0).sum()) < 24:
        return -1.0
    return masked_similarity_norm(th_a, ref_a, inter, min_px=20, min_ratio=0.04)


def _is_blocked(quad: np.ndarray, no: str, occupied: list[tuple[np.ndarray, str]], same_no_iou: float = 0.68) -> bool:
    c_new = quad.mean(0)
    w_new = max(quad_dims(quad)[0], 1.0)
    for ex_q, ex_no in occupied:
        iou = quad_iou(quad, ex_q)
        dist = float(np.hypot(*(c_new - ex_q.mean(0)))) / w_new
        if iou >= 0.72 or dist < 0.14:
            return True
        if ex_no and ex_no == no and iou >= same_no_iou and dist < 0.22:
            return True
    return False


def _same_plane_affine(src_xy: np.ndarray, dst_xy: np.ndarray) -> tuple[np.ndarray | None, np.ndarray | None]:
    """同一平面近傍向け 4自由度相似変換 (scale≒1)。斜め撮影等で相似一致が少ない時のみ同寸射影変換へフォールバック。"""
    if len(src_xy) < 6:
        return None, None
    best_H, best_inl, best_n = None, None, 0
    M, inl = cv2.estimateAffinePartial2D(
        src_xy.reshape(-1, 1, 2),
        dst_xy.reshape(-1, 1, 2),
        method=cv2.RANSAC,
        ransacReprojThreshold=5.0,
        maxIters=1000,
        confidence=0.99,
        refineIters=10,
    )
    if M is not None and inl is not None:
        scale = float(np.hypot(M[0, 0], M[1, 0]))
        det = float(M[0, 0] * M[1, 1] - M[0, 1] * M[1, 0])
        if det > 0 and 0.78 <= scale <= 1.28:
            H = np.array([[M[0, 0], M[0, 1], M[0, 2]], [M[1, 0], M[1, 1], M[1, 2]], [0.0, 0.0, 1.0]], np.float64)
            if _plausible(H):
                m = inl.ravel() > 0
                best_H, best_inl, best_n = H, m, int(m.sum())
    if best_n < 14 and len(src_xy) >= 8:
        Hh, mh = cv2.findHomography(src_xy, dst_xy, cv2.RANSAC, 5.5, maxIters=600, confidence=0.99)
        if Hh is not None and mh is not None and _plausible(Hh):
            area = float(cv2.contourArea(card_corners(Hh).astype(np.float32)))
            if 0.65 * CARD_W * CARD_H <= area <= 1.55 * CARD_W * CARD_H:
                m2 = mh.ravel() > 0
                if int(m2.sum()) >= max(best_n, 8):
                    best_H, best_inl = Hh, m2
    return best_H, best_inl


def search_neighbors(
    catalog: Catalog,
    bgr: np.ndarray,
    confirmed: list[tuple[np.ndarray, str]],
    *,
    max_rounds: int = 2,
    n_patch: int = 950,
    min_sim: float = 0.60,
    mask_expand: float = 1.09,
    vis_expand: float = 1.22,
) -> tuple[list[tuple[np.ndarray, Match, dict]], dict]:
    """P1: 識別済みカードの近傍を同一平面へ正面化し、確定領域をピクセルマスク除外して下側カードを探索する。

    戻り値: ([(quad_bgr, Match, meta), ...], diag_dict)
    """
    t0 = time.perf_counter()
    rejects: Counter = Counter()
    diag = {"rounds": 0, "anchors": 0, "found": 0, "ms": 0.0, "rejects": {}}
    idx = catalog._index()
    if idx is None or bgr is None or bgr.size == 0 or not confirmed:
        return [], diag
    fl, D, owner, ofs, num, ids, names, sources, txy, thumbs = idx
    H0, W0 = bgr.shape[:2]
    img_poly = np.float32([[0, 0], [W0 - 1, 0], [W0 - 1, H0 - 1], [0, H0 - 1]])
    label = lambda c: (names[c] if sources[c] == "official" else "") or catalog.name_of(base_no(ids[c])) or names[c]  # noqa: E731

    occupied: list[tuple[np.ndarray, str]] = [(order_quad(np.asarray(q, np.float32)), str(no or "")) for q, no in confirmed]
    searched_anchors: list[np.ndarray] = []
    found_all: list[tuple[np.ndarray, Match, dict]] = []

    for rnd in range(max_rounds):
        new_anchors = [q for q, _ in occupied if all(quad_iou(q, s) < 0.70 for s in searched_anchors)]
        if not new_anchors:
            break
        diag["rounds"] += 1
        found_round = 0
        for anchor_q in new_anchors:
            searched_anchors.append(anchor_q)
            diag["anchors"] += 1
            M_rect = _rectify_similarity(anchor_q, _ANCHOR_DST)
            try:
                inv_rect = np.linalg.inv(M_rect)
            except np.linalg.LinAlgError:
                continue
            patch = cv2.warpPerspective(bgr, M_rect, (_PATCH_W, _PATCH_H), flags=cv2.INTER_LINEAR)
            # 有効画像領域マスク (カメラ画角外は 0)
            valid = np.zeros((_PATCH_H, _PATCH_W), np.uint8)
            img_in_p = cv2.perspectiveTransform(img_poly.reshape(-1, 1, 2), M_rect).reshape(-1, 2)
            cv2.fillConvexPoly(valid, np.round(img_in_p).astype(np.int32), 255)
            # 全確定カードをスリーブ余白込みでマスク除外 (薄めマスク=素カード深重なり向け、広めマスク=実スリーブ境界向け)
            search_mask = valid.copy()
            vis_tight = valid.copy()
            vis_sleeve = valid.copy()
            for ex_q, _ in occupied:
                exp = expand_quad(ex_q, mask_expand, max(1.04, mask_expand - 0.03))
                pts = cv2.perspectiveTransform(exp.reshape(-1, 1, 2), M_rect).reshape(-1, 2)
                cv2.fillConvexPoly(search_mask, np.round(pts).astype(np.int32), 0)
                exp_t = expand_quad(ex_q, 1.10, 1.06)
                pts_t = cv2.perspectiveTransform(exp_t.reshape(-1, 1, 2), M_rect).reshape(-1, 2)
                cv2.fillConvexPoly(vis_tight, np.round(pts_t).astype(np.int32), 0)
                exp_s = expand_quad(ex_q, vis_expand, max(1.08, vis_expand - 0.08))
                pts_s = cv2.perspectiveTransform(exp_s.reshape(-1, 1, 2), M_rect).reshape(-1, 2)
                cv2.fillConvexPoly(vis_sleeve, np.round(pts_s).astype(np.int32), 0)
            if int((search_mask > 0).sum()) < 2500:
                rejects["tiny_search_area"] += 1
                continue

            gray_p = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
            # 確定カード周辺リングに前景エッジがほぼ無ければ (孤立カード+単色背景) SIFT 抽出を即スキップ
            anc_poly = expand_quad(_ANCHOR_DST, mask_expand)
            ring_out = expand_quad(_ANCHOR_DST, 1.38)
            ring_mask = np.zeros((_PATCH_H, _PATCH_W), np.uint8)
            cv2.fillConvexPoly(ring_mask, np.round(ring_out).astype(np.int32), 255)
            cv2.fillConvexPoly(ring_mask, np.round(anc_poly).astype(np.int32), 0)
            ring_mask = cv2.bitwise_and(ring_mask, search_mask)
            ring_n = int((ring_mask > 0).sum())
            if ring_n < 400:
                rejects["tiny_ring"] += 1
                continue
            gx = np.abs(np.diff(gray_p.astype(np.int16), axis=1))
            gy = np.abs(np.diff(gray_p.astype(np.int16), axis=0))
            grad = np.zeros_like(gray_p, dtype=np.uint8)
            grad[:, :-1] |= (gx > 16).astype(np.uint8)
            grad[:-1, :] |= (gy > 16).astype(np.uint8)
            if float(grad[ring_mask > 0].mean()) < 0.006:
                rejects["clean_surroundings"] += 1
                continue
            xy, des = extract(gray_p, n_patch, mask=search_mask)
            if len(xy) < 12:
                rejects["few_patch_feats"] += 1
                continue
            q = des.astype(np.float32)
            q /= np.linalg.norm(q, axis=1, keepdims=True) + 1e-6
            with catalog._qlock:
                knn = fl.knnMatch(q, k=4)
            votes: dict[int, int] = {}
            for ms in knn:
                if len(ms) < 2:
                    continue
                o0 = int(owner[ms[0].trainIdx])
                n0 = num[o0]
                d2 = next((m.distance for m in ms[1:] if num[int(owner[m.trainIdx])] != n0), ms[-1].distance)
                if ms[0].distance <= 0.88 * d2:
                    votes[o0] = votes.get(o0, 0) + 1

            q_rows = np.arange(len(q))
            patch_cands: list[dict] = []
            for cid, v in sorted(votes.items(), key=lambda kv: -kv[1])[:12]:
                if v < 3:
                    break
                sim_m = q @ D[ofs[cid]:ofs[cid + 1]].T
                b = sim_m.argmax(1)
                s1 = sim_m[q_rows, b].copy()
                mutual = sim_m.argmax(0)[b] == q_rows
                sim_m[q_rows, b] = -1
                ok = (np.sqrt(np.maximum(2 - 2 * s1, 0)) < 0.89 * np.sqrt(np.maximum(2 - 2 * sim_m.max(1), 0))) & mutual
                if int(ok.sum()) < 6:
                    rejects["few_mutual"] += 1
                    continue
                H_p, inl_mask = _same_plane_affine(txy[cid][b[ok]], xy[ok])
                if H_p is None or inl_mask is None:
                    rejects["bad_affine"] += 1
                    continue
                ninl = int(inl_mask.sum())
                if ninl < 7:
                    rejects["low_inliers"] += 1
                    continue
                H_scene = inv_rect @ H_p
                corners_scene = card_corners(H_scene)
                if not np.isfinite(corners_scene).all():
                    rejects["bad_corners"] += 1
                    continue
                quad_scene = order_quad(corners_scene.astype(np.float32))
                no = base_no(ids[cid])
                if _is_blocked(quad_scene, no, occupied, same_no_iou=0.68):
                    rejects["blocked"] += 1
                    continue

                # 露出領域内のカタログ特徴点数・一致率・可視マスクを算出
                inv_hp = np.linalg.inv(H_p)
                proj_cat = cv2.perspectiveTransform(txy[cid].reshape(-1, 1, 2).astype(np.float32), H_p).reshape(-1, 2)
                px = np.round(proj_cat[:, 0]).astype(np.int32)
                py = np.round(proj_cat[:, 1]).astype(np.int32)
                inb = (px >= 0) & (px < _PATCH_W) & (py >= 0) & (py < _PATCH_H)
                vis_cat_kps = int((search_mask[py[inb], px[inb]] > 0).sum())
                vis_ratio = ninl / max(vis_cat_kps, 8)

                vt_tight = cv2.warpPerspective(vis_tight, _S_THUMB @ inv_hp, (THUMB_W, THUMB_H), flags=cv2.INTER_NEAREST)
                vt_sleeve = cv2.warpPerspective(vis_sleeve, _S_THUMB @ inv_hp, (THUMB_W, THUMB_H), flags=cv2.INTER_NEAREST)
                vf_t, vf_s = float((vt_tight > 0).mean()), float((vt_sleeve > 0).mean())
                vis_frac = max(vf_t, vf_s)
                if vis_frac < 0.12:
                    rejects["low_vis_frac"] += 1
                    continue
                w4 = cv2.warpPerspective(patch, _HALF4 @ _S_THUMB @ inv_hp, (THUMB_W * 4, THUMB_H * 4))
                th = cv2.resize(w4, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
                mncc_t = masked_similarity_norm(th, thumbs[cid], vt_tight, min_px=18, min_ratio=0.09) if vf_t >= 0.12 else -1.0
                mncc_s = masked_similarity_norm(th, thumbs[cid], vt_sleeve, min_px=18, min_ratio=0.09) if vf_s >= 0.12 else -1.0
                mncc = max(mncc_t, mncc_s)
                if mncc < min_sim - 0.06:
                    rejects["low_masked_sim"] += 1
                    continue

                rank_score = ninl * max(mncc, 0.0) * (0.6 + min(vis_ratio, 0.6))
                patch_cands.append({
                    "cid": cid, "no": no, "ninl": ninl, "votes": v, "mncc": mncc,
                    "vis_kps": vis_cat_kps, "vis_ratio": round(vis_ratio, 3), "vis_frac": round(vis_frac, 3),
                    "quad": quad_scene, "exact": corners_scene.astype(np.float32),
                    "H": H_scene, "rank": rank_score,
                })

            # 同位置クラスタ内で 1位と 2位 (別カードNo) の差を検証し誤爆を排除
            patch_cands.sort(key=lambda d: -d["rank"])
            for cand in patch_cands:
                if _is_blocked(cand["quad"], cand["no"], occupied, same_no_iou=0.68):
                    continue
                # 重なる別カードNo候補のうち最良の2位を取得
                ru = next(
                    (o for o in patch_cands if o["no"] != cand["no"] and quad_iou(cand["quad"], o["quad"]) >= 0.40),
                    None,
                )
                inlier_margin = cand["ninl"] - (ru["ninl"] if ru else 0)
                sim_margin = cand["mncc"] - (ru["mncc"] if ru else 0.0)
                vf = cand["vis_frac"]
                vr = cand["vis_ratio"]
                ninl = cand["ninl"]
                mncc = cand["mncc"]

                # 露出割合・一致率・相関・2位マージンの総合ゲート
                if vf >= 0.35:
                    ok_gate = (ninl >= 10 and vr >= 0.08 and mncc >= min_sim) or (ninl >= 14 and vr >= 0.14 and mncc >= min_sim - 0.04)
                elif vf >= 0.25:
                    ok_gate = (ninl >= 9 and vr >= 0.11 and mncc >= min_sim) or (ninl >= 14 and vr >= 0.18 and mncc >= min_sim - 0.04)
                else:
                    ok_gate = (ninl >= 8 and vr >= 0.15 and mncc >= max(min_sim + 0.04, 0.64)) or (
                        ninl >= 11 and vr >= 0.18 and mncc >= min_sim
                    )
                if not ok_gate:
                    rejects["gate_vis_ratio_or_sim"] += 1
                    continue
                if ru is not None and not (inlier_margin >= 3 or sim_margin >= 0.07):
                    rejects["low_runner_up_margin"] += 1
                    continue

                cid = cand["cid"]
                score = float(np.clip(0.32 + mncc * 0.48 + min(ninl, 32) / 32 * 0.20, 0, 1))
                m_obj = Match(
                    ids[cid], cand["no"], label(cid), ninl, cand["votes"], round(mncc, 3), round(score, 3),
                    cand["H"], sources[cid],
                    runner_up=([{"no": ru["no"], "inliers": ru["ninl"], "sim": round(ru["mncc"], 3)}] if ru else []),
                )
                meta = {
                    "exact": cand["exact"], "occluded": True, "vis_frac": vf, "vis_ratio": vr,
                    "vis_kps": cand["vis_kps"], "inlier_margin": inlier_margin, "sim_margin": round(sim_margin, 3),
                }
                found_all.append((cand["quad"], m_obj, meta))
                occupied.append((cand["quad"], cand["no"]))
                found_round += 1
        if found_round == 0:
            break

    diag["found"] = len(found_all)
    diag["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
    diag["rejects"] = dict(rejects)
    return found_all, diag


def detect_unexplained_strips(
    bgr: np.ndarray,
    confirmed_quads: list[np.ndarray],
    det_last: dict,
    *,
    mask_expand: float = 1.03,
) -> list[tuple[np.ndarray, dict]]:
    """P1.4: クリーン背景上で確定カードに隣接し、どの確定カードでも説明できないカード前景帯を部分遮蔽 UNK として検出する。"""
    bg_ratio = float(det_last.get("bg_ratio", 0.0))
    bg_lab = det_last.get("bg_lab")
    thr = float(det_last.get("thr", 20.0))
    # 複雑背景 (チラシ等) では誤UNK防止のため無効化
    if not confirmed_quads or bg_ratio < 0.45 or bg_lab is None:
        return []
    H0, W0 = bgr.shape[:2]
    s = min(1.0, 640.0 / max(H0, W0))
    sm = cv2.resize(bgr, (max(1, round(W0 * s)), max(1, round(H0 * s))), interpolation=cv2.INTER_AREA) if s < 1 else bgr
    sh, sw = sm.shape[:2]
    lab = cv2.GaussianBlur(cv2.cvtColor(sm, cv2.COLOR_BGR2LAB), (0, 0), 1.4).astype(np.float32)
    f = (lab - np.float32(bg_lab)) * np.float32([0.6, 1.6, 1.6])
    dist = np.sqrt(np.einsum("ijk,ijk->ij", f, f))
    fg = (dist > thr * 1.05).astype(np.uint8) * 255
    k = max(3, round(max(sh, sw) / 160) | 1)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))

    # 確定カードの拡張マスクを除外し、隣接リングを作成
    known = np.zeros((sh, sw), np.uint8)
    areas = []
    for q in confirmed_quads:
        qs = expand_quad(q * s, mask_expand + 0.02)
        cv2.fillConvexPoly(known, np.round(qs).astype(np.int32), 255)
        areas.append(cv2.contourArea((q * s).astype(np.float32)))
    med_area = float(np.median(areas))
    if med_area < 400:
        return []
    rem = cv2.bitwise_and(fg, cv2.bitwise_not(known))
    rem = cv2.morphologyEx(rem, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    ring = cv2.dilate(known, np.ones((9, 9), np.uint8))
    gray = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 40, 120)

    out: list[tuple[np.ndarray, dict]] = []
    cs, _ = cv2.findContours(rem, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in cs:
        area = cv2.contourArea(c)
        if not (0.16 * med_area <= area <= 0.92 * med_area):
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        if x <= 1 or y <= 1 or x + bw >= sw - 1 or y + bh >= sh - 1:
            continue
        # 確定カードに接触している帯のみ対象
        blob = np.zeros((sh, sw), np.uint8)
        cv2.drawContours(blob, [c], -1, 255, cv2.FILLED)
        if int(cv2.bitwise_and(blob, ring).sum()) == 0:
            continue
        rect = cv2.minAreaRect(cv2.convexHull(c))
        rw, rh = max(rect[1]), min(rect[1])
        if rh < 10 or (area / max(rw * rh, 1.0)) < 0.70:
            continue
        patch_g = gray[y:y + bh, x:x + bw]
        if float(patch_g.std()) < 18.0 or float((edges[y:y + bh, x:x + bw] > 0).mean()) < 0.03:
            continue
        q_strip = order_quad((cv2.boxPoints(rect) / s).astype(np.float32))
        out.append((q_strip, {"area_ratio": round(area / med_area, 3), "rectness": round(area / max(rw * rh, 1.0), 3)}))
    return out


def _no_box_visible(exact_quad: np.ndarray, front_quads: list[np.ndarray]) -> bool:
    """下側カードの右下 No 印字領域 (NO_BOX) が上側カードで隠れていないか判定する。"""
    M = cv2.getPerspectiveTransform(exact_quad.astype(np.float32), _CARD_RECT)
    vis = np.full((CARD_H, CARD_W), 255, np.uint8)
    for fq in front_quads:
        pts = cv2.perspectiveTransform(expand_quad(fq, 1.03).reshape(-1, 1, 2), M).reshape(-1, 2)
        cv2.fillConvexPoly(vis, np.round(pts).astype(np.int32), 0)
    x0, y0, x1, y1 = int(0.76 * CARD_W), int(0.945 * CARD_H), int(0.965 * CARD_W), int(0.992 * CARD_H)
    return float((vis[y0:y1, x0:x1] > 0).mean()) >= 0.85


def rescue_still(
    eng,
    img: np.ndarray,
    dets: list[Detection],
    rs: list[dict],
    prof: dict,
    det_last: dict,
) -> tuple[list[Detection], list[dict], dict]:
    """静止画認識後の P0+P1 補完: タイル SIFT (locate_in_scene) -> 局所近傍再探索 (search_neighbors) -> OCR 検算 -> 未説明帯 UNK。"""
    img_area = float(img.shape[0] * img.shape[1])
    bg_ratio = float(det_last.get("bg_ratio", 1.0))
    has_giant = any(cv2.contourArea(d.quad) > 0.06 * img_area for d in dets)
    diag_out: dict = {}

    if "visual" not in prof["stages"]:
        return dets, rs, diag_out

    def _exact_of(d: Detection, r: dict) -> np.ndarray:
        return np.float32(r["exact"]) if r.get("exact") is not None else d.quad

    # 1) P1 局所近傍再探索を先行実行 (確定カードがある重なりシーンを 250ms 程度で高速解決)
    extra_entries: list[tuple[np.ndarray, Match, dict]] = []
    base_confirmed: list[tuple[np.ndarray, str]] = [(_exact_of(d, r), r["no"]) for d, r in zip(dets, rs) if r["no"]]
    if base_confirmed:
        neigh_hits, neigh_diag = search_neighbors(
            eng.catalog, img, base_confirmed, min_sim=max(eng.params["min_sim"] - 0.02, 0.58)
        )
        diag_out["neighbors"] = neigh_diag
        per_neigh_ms = round(neigh_diag["ms"] / max(len(neigh_hits), 1), 1)
        for eq, m, meta in neigh_hits:
            extra_entries.append((eq, m, {"stage": "visual_neighbor", "ms": per_neigh_ms, **meta}))

    # 2) 複雑背景・チラシ混入・大枠・未識別・0枚検出時はタイル SIFT (locate_in_scene) を実行
    #    ただしクリーン〜準クリーン背景(bg_ratio>=0.40・大枠なし・全既存枠識別済)で P1 が既に重なりカードを検出済みなら省略
    solved_overlap = bool(extra_entries) and not has_giant and bg_ratio >= 0.40 and all(r["no"] for r in rs)
    run_scene = (not solved_overlap) and (
        (not dets) or any(not r["no"] for r in rs) or has_giant or bg_ratio < 0.55 or (len(dets) < 6 and bg_ratio < 0.75)
    )
    if run_scene:
        id_quads = list(base_confirmed) + [(eq, m.no) for eq, m, _ in extra_entries]
        t_loc = time.perf_counter()
        scene_hits = eng.catalog.locate_in_scene(img, id_quads, min_sim=eng.params["min_sim"])
        loc_ms = round((time.perf_counter() - t_loc) * 1e3, 1)
        diag_out["locate"] = getattr(eng.catalog, "last_locate_diag", {"ms": loc_ms})
        per_loc_ms = round(loc_ms / max(len(scene_hits), 1), 1)
        new_from_scene: list[tuple[np.ndarray, str]] = []
        for eq, m in scene_hits:
            occl = bool(getattr(m, "occluded", False))
            exact = card_corners(m.H).astype(np.float32) if m.H is not None else eq
            extra_entries.append((eq, m, {"stage": "visual_scene", "occluded": occl, "ms": per_loc_ms, "exact": exact}))
            new_from_scene.append((eq, m.no))
        # locate_in_scene で新規カードが見つかり、かつ既存カードが 0 枚だった場合のみ近傍再探索を補完
        if new_from_scene and not base_confirmed:
            nh2, nd2 = search_neighbors(
                eng.catalog, img, new_from_scene, min_sim=max(eng.params["min_sim"] - 0.02, 0.58)
            )
            diag_out["neighbors"] = nd2
            p2_ms = round(nd2["ms"] / max(len(nh2), 1), 1)
            for eq, m, meta in nh2:
                extra_entries.append((eq, m, {"stage": "visual_neighbor", "ms": p2_ms, **meta}))

    # 3) 既存未識別枠・同一Noの非visual部分枠の整理 + 新規検出の統合 + OCR 検算 (P0.6)
    if extra_entries:
        extra_quads = [q for q, _, _ in extra_entries]
        kept_dets, kept_rs = [], []
        for d, r in zip(dets, rs):
            if not r["no"]:
                a = cv2.contourArea(d.quad)
                if any(quad_iou(d.quad, eq) >= 0.30 or _inside(eq, d.quad) for eq in extra_quads):
                    continue
                if a > 0.06 * img_area and any(
                    cv2.intersectConvexConvex(d.quad, eq)[0] > 0.25 * cv2.contourArea(eq) for eq in extra_quads
                ):
                    continue
            elif "visual" not in r["sources"]:
                # 🤖 AI 追記 (2026-12-30): 不完全枠で ocr/ocr_name 判定されたカードと同一 No を visual_scene が全面検出した場合、重複枠を除外
                da = max(float(cv2.contourArea(d.quad)), 1.0)
                if any(
                    m.no == r["no"] and (
                        quad_iou(d.quad, eq) >= 0.30
                        or cv2.intersectConvexConvex(d.quad, eq)[0] >= 0.65 * da
                    )
                    for eq, m, _ in extra_entries
                ):
                    continue
            kept_dets.append(d)
            kept_rs.append(r)

        front_quads = [_exact_of(d, r) for d, r in zip(kept_dets, kept_rs) if r["no"]]
        for eq, m, meta in extra_entries:
            occl = bool(meta.get("occluded", False))
            status = TENTATIVE if occl else IDENTIFIED
            sources = ["visual"]
            conf = m.score
            stages = [{
                "stage": meta["stage"], "no": m.no, "inliers": m.inliers, "votes": m.votes,
                "similarity": m.similarity, "occluded": occl, "ms": meta.get("ms", 0.0),
                **({k: meta[k] for k in ("vis_frac", "vis_ratio", "inlier_margin", "sim_margin") if k in meta}),
            }]
            # P0.6: 部分露出でも右下 No 帯が露出かつ十分高解像度なら OCR 検算 -> 一致で VERIFIED へ昇格
            ex_q = meta.get("exact")
            if occl and "ocr" in prof["stages"] and ex_q is not None:
                try:
                    o = eng.ocr()
                    if quad_dims(ex_q)[1] >= o.min_card_h and _no_box_visible(ex_q, front_quads):
                        r_ocr = o.read_region(img, ex_q, eng.catalog.set_codes, expect=m.no)
                        stages.append({"stage": "ocr_verify", **r_ocr})
                        if r_ocr.get("no") == m.no:
                            status = VERIFIED
                            sources = ["visual", "ocr"]
                            conf = min(1.0, max(conf, r_ocr["conf"]) + 0.05)
                except Exception:  # noqa: BLE001
                    pass
            kept_dets.append(Detection(eq, m.score, meta["stage"], False))
            kept_rs.append({
                "no": m.no, "name": m.name or eng.catalog.name_of(m.no), "conf": conf,
                "status": status, "sources": sources, "ms": meta.get("ms", 0.0), "occluded": occl,
                **({"exact": [[round(float(x), 1), round(float(y), 1)] for x, y in ex_q]} if ex_q is not None else {}),
                "stages": stages,
            })
        dets, rs = kept_dets, kept_rs

    # 4) P1.4: 未カタログ下側カード等の「説明できない隣接前景帯」があれば部分遮蔽 UNK を出力
    all_confirmed_quads = [_exact_of(d, r) for d, r in zip(dets, rs) if r["no"]]
    all_existing_quads = [d.quad for d in dets]
    strips = detect_unexplained_strips(img, all_confirmed_quads, det_last)
    for sq, smeta in strips:
        if any(quad_iou(sq, eq) >= 0.25 for eq in all_existing_quads):
            continue
        dets.append(Detection(sq, 0.5, "occluded_unk", False))
        rs.append({
            "no": None, "name": "", "conf": 0.0, "status": UNKNOWN, "sources": [], "ms": 0.0,
            "occluded": True, "stages": [{"stage": "occluded_unk", **smeta}],
        })
        all_existing_quads.append(sq)

    paired = reading_order(list(zip(dets, rs)), lambda dr: dr[0].quad)
    return [d for d, _ in paired], [r for _, r in paired], diag_out


def inject_still_occluded_tracks(cam, img: np.ndarray, dets: list[Detection], rs: list[dict], paired_idxs: set[int], min_hits: int) -> int:
    """P2.3: 静止画だけで見つかった下側カードをライブ追跡枠へ追加する (cam.lock 内で呼ぶ)。"""
    if cam.frame is None:
        return 0
    sh, sw = img.shape[:2]
    lh, lw = cam.frame.shape[:2]
    sx, sy = lw / max(sw, 1), lh / max(sh, 1)
    now = time.time()
    s_small = min(1.0, 320 / max(lh, lw))
    small = cv2.resize(cam.frame, None, fx=s_small, fy=s_small, interpolation=cv2.INTER_AREA) if s_small < 1 else cam.frame
    added = 0
    for i, (d, r) in enumerate(zip(dets, rs)):
        if i in paired_idxs or not r.get("no") or not r.get("occluded"):
            continue
        lq = (d.quad * np.float32([sx, sy])).astype(np.float32)
        if any(t.no == r["no"] and quad_iou(t.quad, lq) >= 0.35 for t in cam.trk.tracks):
            continue
        cam.trk.seq += 1
        t = Track(
            cam.trk.seq, lq, now, now, hits=min_hits, status=r["status"], no=r["no"],
            name=r["name"], conf=r["conf"], sources=list(r["sources"]),
            look=look_of(small, lq * s_small), occluded=True, occluded_since=now,
        )
        cam.trk.tracks.append(t)
        added += 1
    if added:
        cam.trk._slots()
    return added
