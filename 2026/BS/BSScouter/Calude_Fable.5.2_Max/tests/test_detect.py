# 🤖 AI 作成 (Claude Fable 5.2): カード検出と正面化の単体試験 (合成画像 + 標本の静止画)
from __future__ import annotations

import cv2
import numpy as np
import pytest

from bscs.detect import CARD_ASPECT, align_corners, detect_cards, order_quad, quad_metrics, warp_card
from scenes import card_corners, paint_card, table


def corner_error(found: np.ndarray, expected: np.ndarray) -> float:
    """対応する角どうしの距離の最大値 (角の並びの始点と上下の違いは無視)。"""
    aligned = align_corners(order_quad(found), order_quad(expected))
    return float(np.linalg.norm(aligned - order_quad(expected), axis=1).max())


def test_finds_cards_on_a_table_with_tight_quads():
    img = table()
    cards = [card_corners(190, 250, 150, 4), card_corners(520, 280, 150, -12), card_corners(360, 680, 170, 85)]
    for c in cards:
        paint_card(img, c)
    found = detect_cards(img)
    assert len(found) == 3
    for expected in cards:
        errors = [corner_error(f.quad, expected) for f in found]
        assert min(errors) < 6.0, f"角のずれ {min(errors):.1f} px"          # カード短辺 150 px に対して 4% 以内
    for f in found:
        area, aspect, short = quad_metrics(f.quad)
        assert abs(aspect - CARD_ASPECT) < 0.08 and f.kind == "plain" and area > 20000 and short > 140
    # 表示順: 上の段が先、同じ段は左から
    assert [round(f.center[0]) // 100 for f in found] == [1, 5, 3]


def test_empty_table_has_no_cards():
    assert detect_cards(table(seed=3)) == []
    assert detect_cards(np.full((480, 640, 3), 128, np.uint8)) == []


def test_non_card_shapes_are_ignored():
    img = table(seed=5)
    cv2.circle(img, (200, 300), 90, (30, 30, 180), -1, cv2.LINE_AA)                 # 円 (コイン・コア)
    cv2.rectangle(img, (380, 100), (700, 160), (30, 160, 30), -1)                   # 細長い帯
    cv2.rectangle(img, (420, 600), (450, 640), (160, 30, 30), -1)                   # 小さすぎる四角
    assert detect_cards(img) == []


def test_card_cut_by_the_frame_edge_is_not_reported():
    """画面の端で切れたカードは出さない (一部しか見えないカードを誤って識別しないため)。"""
    img = table(seed=7)
    whole = card_corners(380, 500, 160, 0)
    paint_card(img, whole)
    paint_card(img, card_corners(40, 200, 160, 0))        # 左端にはみ出す
    found = detect_cards(img)
    assert len(found) == 1 and corner_error(found[0].quad, whole) < 6.0


def test_sleeved_card_gets_inner_quad():
    """黒いスリーブに入ったカード: 外枠 (スリーブ) と内側 (カード本体) の両方を得る。"""
    img = table(seed=9)
    outer = card_corners(360, 480, 230, 3)
    inner = card_corners(360, 480, 200, 3)
    cv2.fillConvexPoly(img, np.round(outer).astype(np.int32), (18, 18, 18), cv2.LINE_AA)
    paint_card(img, inner, top=(60, 180, 230), bottom=(230, 200, 90))
    found = detect_cards(img)
    assert len(found) == 1 and found[0].kind == "sleeved"
    assert corner_error(found[0].inner, inner) < 8.0
    assert corner_error(found[0].outer, outer) < 8.0
    assert found[0].alternates and corner_error(found[0].quad, inner) < 8.0


def _sleeved(img: np.ndarray, cx: float, cy: float) -> tuple[np.ndarray, np.ndarray]:
    """黒いスリーブ (短辺 230) に入ったカード (短辺 200) を描き、(スリーブ, カード本体) の四隅を返す。"""
    outer, inner = card_corners(cx, cy, 230, 0), card_corners(cx, cy, 200, 0)
    cv2.fillConvexPoly(img, np.round(outer).astype(np.int32), (18, 18, 18), cv2.LINE_AA)
    paint_card(img, inner, top=(60, 180, 230), bottom=(230, 200, 90))
    return outer, inner


def test_sleeve_cut_by_the_frame_edge_still_reports_the_card_inside():
    """スリーブの端だけが画面の外に出ていて、カード本体は全部写っているなら出す (標本動画で実際に起きた場面)。"""
    img = table(seed=11)
    _outer, inner = _sleeved(img, 112, 480)               # スリーブの左端は画面の外 (-3 px)、カード本体の左端は画面内 (12 px)
    found = detect_cards(img)
    assert len(found) == 1 and found[0].kind == "sleeved"
    assert corner_error(found[0].quad, inner) < 8.0


def test_sleeved_card_whose_body_is_cut_is_not_reported():
    img = table(seed=11)
    _sleeved(img, 90, 480)                                # カード本体の左端も画面の外 (-10 px)
    assert detect_cards(img) == []


def test_order_quad_is_clockwise_with_short_side_first():
    expected = card_corners(300, 300, 100, 20)
    shuffled = expected[[2, 0, 3, 1]]
    q = order_quad(shuffled)
    assert np.allclose(q, expected, atol=1e-3)
    d01 = np.linalg.norm(q[1] - q[0])
    d12 = np.linalg.norm(q[2] - q[1])
    assert d01 < d12
    a, b = q[1] - q[0], q[2] - q[1]
    assert a[0] * b[1] - a[1] * b[0] > 0                   # 画像座標 (y 下向き) で時計回り
    # 横向きのカードは左側の短辺が先頭
    side = order_quad(card_corners(300, 300, 100, 90))
    assert side[0][0] < 300 and side[1][0] < 300


def test_warp_card_makes_an_upright_view_and_flip_turns_it():
    img = table(seed=11)
    corners = card_corners(360, 480, 260, 17)
    paint_card(img, corners, top=(40, 60, 200), bottom=(200, 80, 40))
    quad = order_quad(corners)
    up = warp_card(img, quad, 252, 352)
    assert up.shape == (352, 252, 3)
    assert np.allclose(up[60, 126], (40, 60, 200), atol=12)       # 上半分
    assert np.allclose(up[290, 126], (200, 80, 40), atol=12)      # 下半分
    assert np.allclose(up[4, 4], (40, 60, 200), atol=30)          # 角まで机が入り込んでいない
    down = warp_card(img, quad, 252, 352, flip=True)
    assert np.allclose(down[60, 126], (200, 80, 40), atol=12)
    assert np.allclose(down, cv2.rotate(up, cv2.ROTATE_180), atol=40)


def test_warp_card_downscales_large_cards_without_aliasing():
    """大きく写ったカードの細かい模様は、縮小しても平均の明るさを保つ (雑音にならない)。"""
    img = np.full((2400, 1800, 3), 120, np.uint8)
    corners = card_corners(900, 1200, 1400, 0)
    x0, y0 = int(corners[0][0]), int(corners[0][1])
    x1, y1 = int(corners[2][0]), int(corners[2][1])
    stripes = ((np.arange(x1 - x0) // 2) % 2 * 255).astype(np.uint8)                 # 2 px 幅の白黒の縞
    img[y0:y1, x0:x1] = stripes[None, :, None]
    quad = order_quad(corners)
    crop = warp_card(img, quad, 252, 352)
    center = crop[40:310, 30:220].astype(np.float32)
    # 比較: 大きさを考えずに直接変換した場合 (縞がそのまま雑音になる)
    dst = np.array([[0, 0], [251, 0], [251, 351], [0, 351]], np.float32)
    naive = cv2.warpPerspective(img, cv2.getPerspectiveTransform(quad, dst), (252, 352), flags=cv2.INTER_LINEAR)
    naive_center = naive[40:310, 30:220].astype(np.float32)
    assert abs(center.mean() - 127.5) < 6
    assert center.std() < 40 and center.std() < naive_center.std() * 0.5, (center.std(), naive_center.std())


def test_sample_still_has_six_cards(sample_still):
    data = np.fromfile(str(sample_still), np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_REDUCED_COLOR_2)
    found = detect_cards(img)
    assert len(found) == 6
    h, w = img.shape[:2]
    for f in found:
        _area, aspect, short = quad_metrics(f.quad)
        assert 1.25 < aspect < 1.55 and short > w * 0.15
        assert (f.quad[:, 0] > 0).all() and (f.quad[:, 0] < w).all() and (f.quad[:, 1] > 0).all() and (f.quad[:, 1] < h).all()
    rows = sorted(f.center[1] for f in found)
    assert rows[1] - rows[0] < h * 0.1 and rows[2] - rows[1] > h * 0.15           # 2 枚ずつ 3 段


# 🤖 AI 追記 (2026-12-30): 机+白チラシ混在の非一様背景でもカードを検出できることの回帰テスト
def test_cluttered_background_with_flyer_still_detects_cards():
    img = table(seed=21)
    # 上半分に大きな白紙(チラシ模擬)を敷き、単一背景の sigma を意図的に膨張させる
    cv2.rectangle(img, (80, 60), (640, 460), (240, 240, 242), -1)
    for y in range(90, 450, 35):
        cv2.line(img, (100, y), (620, y), (180, 185, 220), 2)
    outer1, inner1 = _sleeved(img, 240, 260)
    outer2, inner2 = _sleeved(img, 480, 720)
    found = detect_cards(img)
    assert len(found) >= 2
    for target in (inner1, inner2):
        assert min(corner_error(f.quad, target) for f in found) < 25.0
