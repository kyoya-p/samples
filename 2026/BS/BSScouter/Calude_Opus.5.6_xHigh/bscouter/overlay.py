# 🤖 AI生成 (Claude Opus 5.6): 認識結果を画像へ重ねる描画
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .tracker import UNK      # 🤖 AI 追記 (2026-12-29)

# 色だけに頼らないよう、状態は記号でも示す (BGR)
# 🤖 AI 追記 (2026-12-29): 識別不可は app.md の表記 UNK に統一 (識別処理が終わるまでは「識別中」)
STYLE = {"confirmed": ((60, 170, 40), "★"), "verified": ((60, 170, 40), "◎"), "identified": ((200, 120, 20), "○"),
         "tentative": ((0, 110, 200), "△"), "unknown": ((30, 30, 210), "？"), "pending": ((110, 110, 110), "…")}
_FONTS = ["C:/Windows/Fonts/meiryob.ttc", "C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/msgothic.ttc",
          "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"]


@lru_cache(8)
def _font(size: int):
    for f in _FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


# 🤖 AI 修正 (2026-12-28): 隣のカードのラベルに隠れて No・カード名が読めない問題への対処。
#   幅は隣のカードまでの間隔に収め、カード名は省略せず折り返し、それでも重なる分は上下へずらす
_NO_HEAD = "ーぁぃぅぇぉっゃゅょァィゥェォッャュョ・、。）」』"      # 行頭に置かない文字


def wrap(text: str, limit: float, width) -> list[str]:
    """width(文字列) が limit 以下になるよう折り返す。文字は省略しない。"""
    lines = [""]
    for ch in text:
        if lines[-1] and width(lines[-1] + ch) > limit:
            head = ""
            while len(lines[-1]) > 1 and (head + ch)[0] in _NO_HEAD:
                head, lines[-1] = lines[-1][-1] + head, lines[-1][:-1]
            lines.append(head + ch)
        else:
            lines[-1] += ch
    return [x.strip() for x in lines]


@lru_cache(512)
def _label(text: str, sub: str, color: tuple, size: int, limit: int) -> np.ndarray:
    pad = size // 2
    while size > 10 and _font(size).getlength(text) + pad > limit:
        size -= 1
    f, n = _font(size), max(11, int(size * 0.82))
    g = _font(n)
    lines = wrap(sub, max(limit - pad, n * 2), g.getlength) if sub else []
    w = int(max([f.getlength(text), *map(g.getlength, lines)])) + pad
    top, step = int(size * 1.3), int(n * 1.25)
    im = Image.new("RGB", (w, top + step * len(lines) + (size // 5 if lines else 0)), color[::-1])
    d = ImageDraw.Draw(im)
    d.text((pad // 2, 0), text, font=f, fill=(255, 255, 255))
    for i, x in enumerate(lines):
        d.text((pad // 2, top + step * i), x, font=g, fill=(255, 255, 255))
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def room(quads: list[np.ndarray], W: int) -> list[float]:
    """カードごとのラベル幅の上限: 同じ段の隣のカードとの中心間隔 (隣が無ければカード幅の 1.7 倍)。"""
    out = []
    ctr = [q.mean(0) for q in quads]
    for i, q in enumerate(quads):
        wid, hgt = np.ptp(q[:, 0]), np.ptp(q[:, 1])
        gap = [abs(c[0] - ctr[i][0]) for k, c in enumerate(ctr) if k != i and abs(c[1] - ctr[i][1]) < 0.6 * hgt]
        gap = [g for g in gap if g > 0.5 * wid]
        edge = 2 * min(ctr[i][0], W - ctr[i][0])       # 画面端で内側へ寄せると隣に重なるため
        out.append(float(max(min([1.7 * wid, *[g - 4 for g in gap], max(edge, wid)]), 60)))
    return out


def place(centers, sizes, W: int, H: int) -> list[tuple[int, int]]:
    """ラベルをカード中央に置き、先に置いたものと重なる時は近い方の上下へずらす。戻り値: 左上座標"""
    done: list[tuple[int, int, int, int]] = []
    pos: dict[int, tuple[int, int]] = {}
    for i in sorted(range(len(sizes)), key=lambda i: (centers[i][1], centers[i][0])):
        w, h = sizes[i]
        x = int(np.clip(centers[i][0] - w / 2, 0, max(0, W - w))); y0 = int(np.clip(centers[i][1] - h / 2, 0, max(0, H - h)))
        near = [b for b in done if x < b[0] + b[2] and b[0] < x + w]
        ys = [y0] + [y for b in near for y in (b[1] + b[3] + 1, b[1] - h - 1) if 0 <= y <= H - h]
        free = [y for y in ys if not any(y < b[1] + b[3] and b[1] < y + h for b in near)]
        y = min(free or [y0], key=lambda y: abs(y - y0))
        done.append((x, y, w, h)); pos[i] = (x, y)
    return [pos[i] for i in range(len(sizes))]


def draw(img: np.ndarray, cards: list[dict], max_side: int = 1280, footer: str = "") -> np.ndarray:
    h, w = img.shape[:2]
    s = min(1.0, max_side / max(h, w))
    out = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img.copy()
    H, W = out.shape[:2]
    size = int(np.clip(max(H, W) / 46, 13, 40))
    quads = [np.float32(c["quad"]) * s for c in cards]
    labels = []
    for c, q, lim in zip(cards, quads, room(quads, W)):
        color, mark = STYLE.get(c["status"], STYLE["unknown"])
        cv2.polylines(out, [np.round(q).astype(np.int32)], True, (255, 255, 255), max(3, size // 5), cv2.LINE_AA)
        cv2.polylines(out, [np.round(q).astype(np.int32)], True, color, max(2, size // 8), cv2.LINE_AA)
        no = c["no"] or ("識別中" if c["status"] == "pending" else UNK)      # 🤖 AI 修正 (2026-12-29)
        labels.append(_label(f'{c["slot"]} {mark} {no}', c.get("name") or "", color, size, int(lim) // 8 * 8))
    for lab, (x, y) in zip(labels, place([q.mean(0) for q in quads], [x.shape[1::-1] for x in labels], W, H)):
        lab = lab[:H - y, :W - x]
        roi = out[y:y + lab.shape[0], x:x + lab.shape[1]]
        out[y:y + lab.shape[0], x:x + lab.shape[1]] = cv2.addWeighted(roi, 0.12, lab, 0.88, 0)
    if footer:
        lab = _label(footer, "", (40, 40, 40), max(12, int(size * 0.7)), W)[:H, :W]
        out[H - lab.shape[0]:, :lab.shape[1]] = lab
    return out
