# 🤖 AI 作成 (Claude Fable 5.2): 色配置記述子 (学習モデルを使わない高速な照合用特徴)
"""カード画像の「大まかな色の配置」を小さなベクトルにする。

カードを 8x11 マスに縮め、Lab 色空間でチャネルごとに平均 0・分散 1 に正規化する。
明るさ・コントラスト・色かぶりの変化 (印刷物の撮影で起きる) に強く、1 枚あたり 0.1 ms 程度で計算できる。
"""
from __future__ import annotations

import cv2
import numpy as np

GRID_W = 8
GRID_H = 11
CHROMA_WEIGHT = 1.5   # 色度 (a, b) を明度より重視する。全カタログの合成劣化テストで決めた値
_BASE_W = 64
_BASE_H = 88
DIM = GRID_W * GRID_H * 3
SPEC_KEY = f"layout-lab-{GRID_W}x{GRID_H}-c{CHROMA_WEIGHT}"


def describe(bgr: np.ndarray) -> np.ndarray:
    """BGR のカード画像 (正面・正立) を記述子 (DIM,) float32 にする。L2 正規化済み。"""
    if bgr.shape[0] != _BASE_H or bgr.shape[1] != _BASE_W:
        bgr = cv2.resize(bgr, (_BASE_W, _BASE_H), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    grid = cv2.resize(lab, (GRID_W, GRID_H), interpolation=cv2.INTER_AREA)
    mean = grid.mean(axis=(0, 1), keepdims=True)
    std = grid.std(axis=(0, 1), keepdims=True)
    grid = (grid - mean) / (std + 1.0)
    grid[..., 1:] *= CHROMA_WEIGHT
    vec = grid.reshape(-1)
    return vec / (np.linalg.norm(vec) + 1e-9)


def describe_many(images: list[np.ndarray]) -> np.ndarray:
    if not images:
        return np.zeros((0, DIM), np.float32)
    return np.stack([describe(im) for im in images]).astype(np.float32)


def flip_descriptor(vec: np.ndarray) -> np.ndarray:
    """180 度回した画像の記述子 (再計算せずに並べ替えで得る)。"""
    return np.ascontiguousarray(vec.reshape(GRID_H, GRID_W, 3)[::-1, ::-1].reshape(-1))
