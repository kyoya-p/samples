# 🤖 AI 作成 (Claude Fable 5.2): OCR によるカード名・カード番号の読み取り (RapidOCR / ONNX Runtime, CPU)
"""正面に直したカード画像から文字を読む。

RapidOCR に同梱の PP-OCR 検出・認識モデルを使う (追加ダウンロード不要 = オフラインで動く)。
全行を読むと遅いので、文字領域を検出した後、カード名らしい大きな行と
下端のカード番号らしい行だけを認識する。
"""
from __future__ import annotations

import threading
import time

import cv2
import numpy as np

OCR_CARD_W = 756
OCR_CARD_H = 1056


class OcrReader:
    def __init__(self, threads: int = 4, max_name_lines: int = 5, max_number_lines: int = 4):
        from rapidocr import RapidOCR

        self._ocr = RapidOCR(params={
            "Global.log_level": "error",
            "EngineConfig.onnxruntime.intra_op_num_threads": max(1, int(threads)),
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })
        self._lock = threading.Lock()
        self.max_name_lines = max_name_lines
        self.max_number_lines = max_number_lines

    def _rec(self, crop: np.ndarray, use_cls: bool) -> tuple[str, float]:
        res = self._ocr(crop, use_det=False, use_cls=use_cls, use_rec=True)
        if res is None or not getattr(res, "txts", None):
            return "", 0.0
        return str(res.txts[0]), float(res.scores[0])

    def read_card(self, card_bgr: np.ndarray, upright: bool = True) -> tuple[list[dict], float]:
        """カード画像 (正面) から行を読む。戻り値: ([{text, score, h, y, role}], 所要 ms)。

        upright=False のときは上下が不明として、行ごとの向き判定 (0/180 度) を使う。
        """
        t0 = time.perf_counter()
        h, w = card_bgr.shape[:2]
        lines: list[dict] = []
        with self._lock:
            det = self._ocr(card_bgr, use_det=True, use_cls=False, use_rec=False)
            boxes = getattr(det, "boxes", None)
            if boxes is None or len(boxes) == 0:
                return [], (time.perf_counter() - t0) * 1000
            items = []
            for b in np.asarray(boxes, np.float32):
                x0, y0 = b.min(axis=0)
                x1, y1 = b.max(axis=0)
                bw, bh = float(x1 - x0), float(y1 - y0)
                # 行の高さは四角形の辺の長さから (傾いた行でも安定)
                side_a = float(np.linalg.norm(b[1] - b[0]))
                side_b = float(np.linalg.norm(b[3] - b[0]))
                items.append({"x0": float(x0), "y0": float(y0), "x1": float(x1), "y1": float(y1),
                              "h": min(side_a, side_b), "w": max(side_a, side_b), "horizontal": bw >= bh})
            # カード名の候補: 横書きで、高さが大きく、幅が高さの 2 倍以上
            name_c = [it for it in items if it["horizontal"] and it["w"] >= 2.0 * it["h"] and it["h"] >= 0.022 * h]
            name_c.sort(key=lambda it: -it["h"])
            name_c = name_c[: self.max_name_lines]
            # カード番号の候補: 上下どちらかの端に近い小さな行 (上下が不明な場合に備えて両端を見る)
            def near_edge(it: dict) -> bool:
                cy = (it["y0"] + it["y1"]) / 2
                return cy > 0.90 * h or (not upright and cy < 0.10 * h)

            num_c = [it for it in items if it["horizontal"] and near_edge(it) and it not in name_c]
            num_c.sort(key=lambda it: -(it["x1"] if upright else it["w"]))
            num_c = num_c[: self.max_number_lines]
            for role, group in (("name", name_c), ("number", num_c)):
                for it in group:
                    pad = int(max(3, it["h"] * 0.18))
                    ya, yb = max(0, int(it["y0"]) - pad), min(h, int(it["y1"]) + pad)
                    xa, xb = max(0, int(it["x0"]) - pad), min(w, int(it["x1"]) + pad)
                    crop = card_bgr[ya:yb, xa:xb]
                    if crop.size == 0:
                        continue
                    if role == "number" and it["h"] < 28:
                        scale = 28.0 / max(it["h"], 1.0)
                        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
                    text, score = self._rec(crop, use_cls=not upright)
                    if text:
                        lines.append({"text": text, "score": round(score, 3), "h": round(it["h"], 1),
                                      "y": round((it["y0"] + it["y1"]) / 2 / h, 3), "role": role})
        return lines, (time.perf_counter() - t0) * 1000

    def close(self) -> None:
        with self._lock:
            self._ocr = None
