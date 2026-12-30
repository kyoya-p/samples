# 🤖 AI 作成 (Claude Fable 5.2): 画像埋め込み (ONNX Runtime, CPU)
"""カード画像を特徴ベクトルにする。モデル仕様 (config/models.json) を切り替えて使う。"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np


@dataclass
class EmbedSpec:
    """埋め込みモデル 1 種の仕様。"""

    key: str
    path: str                       # モデルファイル (models/ からの相対パスまたは絶対パス)
    input_size: tuple[int, int] = (224, 224)   # (高さ, 幅)
    mean: tuple[float, float, float] = (0.485, 0.456, 0.406)
    std: tuple[float, float, float] = (0.229, 0.224, 0.225)
    pooling: str = "grid4c"         # grid4c (パッチを 4x4 セルで平均し位置を保つ) / cls / mean / cls+mean / raw
    pca_dim: int = 256              # 索引作成時に PCA 白色化で圧縮する次元 (0 で圧縮なし)
    input_name: str | None = None
    output_index: int = 0
    description: str = ""
    files: list[dict] = field(default_factory=list)  # 取得元 (tools/fetch_models.py が使う)


class OnnxEmbedder:
    """ONNX Runtime でカード画像を埋め込む。スレッド安全 (推論は内部でロック)。"""

    def __init__(self, spec: EmbedSpec, models_dir: Path, threads: int = 4, allow_spinning: bool = False):
        import onnxruntime as ort

        ort.set_default_logger_severity(3)
        self.spec = spec
        path = Path(spec.path)
        if not path.is_absolute():
            path = models_dir / path
        if not path.exists():
            raise FileNotFoundError(f"モデルファイルがありません: {path} (tools/fetch_models.py で取得)")
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, int(threads))
        so.inter_op_num_threads = 1
        # 待機中にスレッドを空回りさせない (発熱・他プロセスへの影響を抑える)
        so.add_session_config_entry("session.intra_op.allow_spinning", "1" if allow_spinning else "0")
        t0 = time.perf_counter()
        self._sess = ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])
        self.load_ms = (time.perf_counter() - t0) * 1000
        self._input = spec.input_name or self._sess.get_inputs()[0].name
        self._lock = threading.Lock()
        self._mean = np.array(spec.mean, np.float32).reshape(1, 1, 3) * 255.0
        self._std = np.array(spec.std, np.float32).reshape(1, 1, 3) * 255.0
        self._proj_mean: np.ndarray | None = None
        self._proj: np.ndarray | None = None
        self.raw_dim = int(self.embed([np.zeros((8, 8, 3), np.uint8)]).shape[1])
        self.dim = self.raw_dim

    def set_projection(self, mean: np.ndarray | None, proj: np.ndarray | None) -> None:
        """索引と同じ射影 (PCA 白色化) を問い合わせ側にも適用する。"""
        self._proj_mean = None if mean is None else np.asarray(mean, np.float32)
        self._proj = None if proj is None else np.asarray(proj, np.float32)
        self.dim = self.raw_dim if self._proj is None else int(self._proj.shape[1])

    def preprocess(self, bgr: np.ndarray) -> np.ndarray:
        """BGR 画像をモデル入力 (3, H, W) に変換する。縦横比は無視して入力サイズへ合わせる。"""
        h, w = self.spec.input_size
        if bgr.shape[0] != h or bgr.shape[1] != w:
            shrink = bgr.shape[0] > h or bgr.shape[1] > w
            bgr = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_CUBIC)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
        return ((rgb - self._mean) / self._std).transpose(2, 0, 1)

    def embed(self, images: list[np.ndarray]) -> np.ndarray:
        """BGR 画像のリストを L2 正規化済みの特徴 (N, D) float32 にする。"""
        if not images:
            return np.zeros((0, getattr(self, "dim", 0)), np.float32)
        batch = np.stack([self.preprocess(im) for im in images]).astype(np.float32)
        with self._lock:
            out = self._sess.run(None, {self._input: batch})[self.spec.output_index]
        feat = self._pool(np.asarray(out, dtype=np.float32))
        if self._proj is not None:
            feat = (feat - self._proj_mean) @ self._proj
            feat = feat / np.maximum(np.linalg.norm(feat, axis=1, keepdims=True), 1e-9)
        return feat

    def _pool(self, out: np.ndarray) -> np.ndarray:
        pooling = self.spec.pooling
        if out.ndim == 3 and pooling == "grid4c":
            # パッチ特徴 (CLS を除く) を 4x4 セルで平均し、セル間の平均を引いてからセルごとに正規化する。
            # 全体を 1 本に平均する方式より「どこに何があるか」が残り、低解像度・ぼけに強い
            n, tokens, dim = out.shape
            side = int(round((tokens - 1) ** 0.5))
            grid = out[:, 1:1 + side * side].reshape(n, side, side, dim)
            cell = side // 4
            grid = grid[:, :cell * 4, :cell * 4].reshape(n, 4, cell, 4, cell, dim).mean(axis=(2, 4)).reshape(n, 16, dim)
            grid = grid - grid.mean(axis=1, keepdims=True)
            grid = grid / np.maximum(np.linalg.norm(grid, axis=2, keepdims=True), 1e-6)
            feat = grid.reshape(n, -1)
        elif out.ndim == 3 and pooling != "raw":
            cls = out[:, 0]
            mean = out[:, 1:].mean(axis=1)
            cls = cls / np.maximum(np.linalg.norm(cls, axis=1, keepdims=True), 1e-9)
            mean = mean / np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-9)
            if pooling == "cls":
                feat = cls
            elif pooling == "mean":
                feat = mean
            else:
                feat = np.concatenate([cls, mean], axis=1)
        else:
            feat = out.reshape(out.shape[0], -1)
        return feat / np.maximum(np.linalg.norm(feat, axis=1, keepdims=True), 1e-9)

    def close(self) -> None:
        with self._lock:
            self._sess = None  # type: ignore[assignment]
