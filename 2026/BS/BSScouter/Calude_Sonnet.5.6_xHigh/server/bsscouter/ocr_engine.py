# 🤖[AI 生成 (Claude)]
"""カード下部の番号欄を OCR (RapidOCR / PP-OCRv6, ONNX Runtime) で読む。

番号は小さく単発の読み取りは不安定なため、切り出し位置と前処理を変えて
複数回読み、位置の制約付き正規化 (cardno) の結果を多数決する。
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .cardno import Vote
from .rectify import flip180

OCR_CARD_HEIGHT = 2000  # OCR 用に矯正するカード画像の高さ


def _none(x: np.ndarray) -> np.ndarray:
    return x


def _unsharp(x: np.ndarray, amount: float = 1.7, sigma: float = 2.0) -> np.ndarray:
    g = cv2.GaussianBlur(x, (0, 0), sigma)
    return cv2.addWeighted(x, amount, g, 1 - amount, 0)


def _soften(x: np.ndarray) -> np.ndarray:
    return _unsharp(cv2.GaussianBlur(x, (0, 0), 1.2), 2.0, 3.0)


def _denoise(x: np.ndarray) -> np.ndarray:
    return _unsharp(cv2.bilateralFilter(x, 5, 30, 5), 2.2, 1.5)


# (上, 下, 左, 右: カードに対する比率), 出力幅, 前処理
# 同梱サンプル静止画の 6 枚で選定した値。上から順に試し、読みが一致した時点で打ち切る。
VARIANTS = (
    ((0.86, 0.985, 0.50, 1.00), 960, _none),
    ((0.86, 0.985, 0.50, 1.00), 640, _soften),
    ((0.93, 0.985, 0.38, 0.98), 640, _unsharp),
    ((0.86, 0.985, 0.50, 1.00), 640, _none),
    ((0.93, 0.985, 0.38, 0.98), 960, _soften),
    ((0.90, 0.985, 0.55, 1.00), 640, _none),
    ((0.83, 0.945, 0.50, 0.97), 900, _denoise),
)


def strip_of(card: np.ndarray, roi, width: int) -> np.ndarray:
    h, w = card.shape[:2]
    y0, y1, x0, x1 = roi
    strip = card[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]
    s = width / strip.shape[1]
    return cv2.resize(strip, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)


@dataclass
class Reading:
    card_no: str | None
    confidence: float
    orientation: int
    votes: int
    ms: float
    passes: int
    texts: list[str] = field(default_factory=list)


class OcrEngine:
    name = "ocr"

    def __init__(self, model: str = "small", model_dir: Path | None = None, threads: int = 0) -> None:
        self.model = model
        self.model_dir = Path(model_dir) if model_dir else None
        # ライブ処理の遅延を抑えるため、既定では論理コアの 1/3 だけを使う
        self.threads = threads or max(1, (os.cpu_count() or 4) // 3)
        self._engine = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        if self.model == "small":
            return True
        d = self.model_dir
        return bool(d and all((d / f"PP-OCRv6_{k}_medium.onnx").is_file() for k in ("det", "rec")))

    def _load(self):
        if self._engine is None:
            from rapidocr import ModelType, OCRVersion, RapidOCR

            logging.getLogger("RapidOCR").setLevel(logging.ERROR)
            params = {
                "Global.log_level": "error",
                "Det.box_thresh": 0.3,
                "Det.thresh": 0.2,
                "Det.unclip_ratio": 1.8,
                "Det.limit_type": "max",
                "Det.limit_side_len": 640,
                "EngineConfig.onnxruntime.intra_op_num_threads": self.threads,
            }
            if self.model == "medium":
                if not self.available():
                    raise RuntimeError("medium モデルがありません (tools/fetch_models.py ocr-medium)")
                params.update({
                    "Global.model_root_dir": str(self.model_dir),
                    "Det.ocr_version": OCRVersion.PPOCRV6,
                    "Rec.ocr_version": OCRVersion.PPOCRV6,
                    "Det.model_type": ModelType.MEDIUM,
                    "Rec.model_type": ModelType.MEDIUM,
                })
            self._engine = RapidOCR(params=params)
        return self._engine

    def read(self, card: np.ndarray, max_ms: float = 8000) -> Reading:
        """card は縦向きに矯正した高解像度画像 (上下は不明でよい)。"""
        t0 = time.perf_counter()
        faces = {0: card, 180: flip180(card)}
        votes = {0: Vote(), 180: Vote()}
        hits = {0: 0, 180: 0}
        texts: list[str] = []
        passes = 0
        locked: int | None = None
        with self._lock:
            engine = self._load()
            for roi, width, pre in VARIANTS:
                for angle in ((locked,) if locked is not None else (0, 180)):
                    if passes and (time.perf_counter() - t0) * 1000 > max_ms:
                        break
                    out = engine(pre(strip_of(faces[angle], roi, width)), use_cls=False)
                    passes += 1
                    for text, score in zip(out.txts or (), out.scores or ()):
                        found = votes[angle].add(text, float(score))
                        if found:
                            hits[angle] += 1
                            texts.append(text)
                            if found.substitutions <= 1:
                                locked = angle
                if locked is not None and votes[locked].settled():
                    break
        angle = locked if locked is not None else max(hits, key=hits.get)
        result = votes[angle].result()
        ms = (time.perf_counter() - t0) * 1000
        if result is None:
            return Reading(None, 0.0, angle, 0, ms, passes, texts)
        card_no, confidence, count = result
        return Reading(card_no, confidence, angle, count, ms, passes, texts)
