# 🤖[AI 生成 (Claude)]
"""認識結果を画像に重ねて描く。"""

from __future__ import annotations

import cv2
import numpy as np

COLORS = {  # BGR
    "confirmed": (80, 220, 60),    # 緑: 利用者が確認済み
    "recognized": (230, 190, 40),  # 水色: 自動認識
    "tentative": (0, 210, 255),    # 黄: 要確認
    "pending": (170, 170, 170),    # 灰: 読み取り中
    "unknown": (60, 60, 235),      # 赤: 未識別
}


def label_of(card: dict) -> str:
    head = f"{card['index']}"
    if card["status"] == "pending" and not card.get("card_no"):
        return f"{head} ..."
    if not card.get("card_no"):
        return f"{head} ?"
    mark = "?" if card["status"] == "tentative" else ""
    return f"{head} {card['card_no']}{mark}"


def render(image: np.ndarray, cards: list[dict]) -> np.ndarray:
    """cards の quad は 0〜1 の正規化座標。"""
    out = image.copy()
    h, w = out.shape[:2]
    thick = max(2, round(max(h, w) / 400))
    size = max(h, w) / 1500
    font = cv2.FONT_HERSHEY_SIMPLEX
    for card in cards:
        pts = (np.array(card["quad"], np.float32) * (w, h)).astype(np.int32)
        color = COLORS.get(card["status"], COLORS["unknown"])
        cv2.polylines(out, [pts], True, color, thick, cv2.LINE_AA)
        text = label_of(card)
        cx, cy = pts.mean(axis=0).astype(int)
        box_w = int(pts[:, 0].max() - pts[:, 0].min())
        s = size
        (tw, th), base = cv2.getTextSize(text, font, s, thick)
        if tw > box_w * 0.98 and tw > 0:  # カード幅に収まる大きさへ
            s = size * box_w * 0.98 / tw
            (tw, th), base = cv2.getTextSize(text, font, s, thick)
        x = int(np.clip(cx - tw // 2, 2, max(2, w - tw - 2)))
        y = int(np.clip(cy + th // 2, th + 4, h - base - 4))
        cv2.rectangle(out, (x - 4, y - th - 6), (x + tw + 4, y + base + 2), (0, 0, 0), -1)
        cv2.putText(out, text, (x, y), font, s, color, max(1, int(round(thick * s / size))), cv2.LINE_AA)
    return out
