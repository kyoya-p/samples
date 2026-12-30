# 🤖 AI 作成 (Claude Fable 5.2): 画像による照合器 (色配置 / 埋め込み) と索引の作成
"""カードの切り出し画像をカタログの公式画像と照合する。

- LayoutMatcher: 色配置記述子 (学習モデルなし)。ライブ向けの最速経路
- EmbedMatcher : 画像埋め込みモデル (ONNX)。モデル仕様で切り替える
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import descriptor
from .catalog import Catalog, FeatureIndex, index_path
from .embedder import EmbedSpec, OnnxEmbedder

Progress = Callable[[int, int], None]


@dataclass
class Match:
    """照合結果 1 件 (cardNo 単位にまとめた後)。"""

    no: str
    score: float
    image_id: str


def soften(bgr: np.ndarray) -> np.ndarray:
    """公式画像を撮影条件へ寄せる (縮小 → ぼかし → コントラスト低下)。埋め込み索引用。"""
    h, w = bgr.shape[:2]
    small = cv2.resize(bgr, (140, 195), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), 0.8)
    out = np.clip(small.astype(np.float32) * 0.75 + 30.0, 0, 255).astype(np.uint8)
    return cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)


class _GalleryMatcher:
    """索引 (画像単位) を cardNo 単位の順位へまとめる共通処理。"""

    def __init__(self, catalog: Catalog, index: FeatureIndex):
        self.catalog = catalog
        self.index = index
        # カードの並びはカタログ全体で共通 (照合器どうしでスコアをそのまま足し合わせるため)
        self.card_nos: list[str] = sorted(catalog.cards.keys())
        lookup = {no: i for i, no in enumerate(self.card_nos)}
        image_card = []
        keep = []
        for row, image_id in enumerate(index.image_ids):
            no = catalog.image_to_no.get(image_id.split("#")[0])
            if no is not None and no in lookup:
                image_card.append(lookup[no])
                keep.append(row)
        self._rows = np.array(keep, dtype=np.int64)
        cards = np.array(image_card, dtype=np.int64)
        # 同じカードの画像 (絵違い・複数ビュー) は最大値でまとめる。reduceat 用に並べ替える
        order = np.argsort(cards, kind="stable")
        self._order = self._rows[order] if len(order) else self._rows
        sorted_cards = cards[order] if len(order) else cards
        self._starts = np.flatnonzero(np.r_[True, sorted_cards[1:] != sorted_cards[:-1]]) if len(order) else np.zeros(0, np.int64)
        self._present = sorted_cards[self._starts] if len(order) else np.zeros(0, np.int64)
        self._feats_sorted = np.ascontiguousarray(index.feats[self._order]) if len(order) else index.feats[:0]

    def __len__(self) -> int:
        return len(self.index)

    @property
    def card_count(self) -> int:
        return len(self.card_nos)

    @property
    def covered_cards(self) -> int:
        return int(len(self._present))

    def card_scores(self, feats: np.ndarray) -> np.ndarray:
        """特徴 (M, D) → カード単位の類似度 (M, 全カード数)。索引にないカードは -1。"""
        feats = np.asarray(feats, np.float32)
        out = np.full((feats.shape[0], len(self.card_nos)), -1.0, np.float32)
        if len(self._starts):
            sims = feats @ self._feats_sorted.T
            out[:, self._present] = np.maximum.reduceat(sims, self._starts, axis=1)
        return out

    def top(self, card_sims: np.ndarray, k: int = 5) -> list[Match]:
        """カード単位の類似度 (全カード数,) から上位 k 件。"""
        k = min(k, len(card_sims))
        if k <= 0:
            return []
        part = np.argpartition(-card_sims, k - 1)[:k]
        part = part[np.argsort(-card_sims[part])]
        return [Match(no=self.card_nos[i], score=float(card_sims[i]), image_id=self._image_of(i)) for i in part]

    def _image_of(self, card_index: int) -> str:
        no = self.card_nos[card_index]
        card = self.catalog.get(no)
        return card.images[0] if card and card.images else no


class LayoutMatcher(_GalleryMatcher):
    """色配置記述子による照合。"""

    key = descriptor.SPEC_KEY

    @staticmethod
    def build(catalog: Catalog, progress: Progress | None = None) -> FeatureIndex:
        ids, feats = [], []
        all_ids = catalog.image_ids()
        for n, image_id in enumerate(all_ids, 1):
            im = catalog.load_image(image_id, size=(64, 88))
            if im is not None:
                ids.append(image_id)
                feats.append(descriptor.describe(im))
            if progress and (n % 200 == 0 or n == len(all_ids)):
                progress(n, len(all_ids))
        arr = np.stack(feats) if feats else np.zeros((0, descriptor.DIM), np.float32)
        return FeatureIndex(arr, ids, LayoutMatcher.key, {"builtAt": time.time(), "images": len(ids)})

    @staticmethod
    def load(catalog: Catalog) -> "LayoutMatcher":
        path = index_path(catalog.root, LayoutMatcher.key)
        if not path.exists():
            raise FileNotFoundError(f"色配置の索引がありません: {path} (python -m bscs index で作成)")
        return LayoutMatcher(catalog, FeatureIndex.load(path))

    def describe(self, crops: list[np.ndarray]) -> np.ndarray:
        return descriptor.describe_many(crops)


class EmbedMatcher(_GalleryMatcher):
    """画像埋め込みによる照合。

    索引は公式画像を撮影条件へ寄せた (縮小・ぼかし・コントラスト低下) ビューから作り、
    PCA 白色化で圧縮する。全カタログの合成劣化テストでこの組み合わせが最も良かった。
    """

    def __init__(self, catalog: Catalog, index: FeatureIndex, embedder: OnnxEmbedder):
        super().__init__(catalog, index)
        self.embedder = embedder
        embedder.set_projection(index.arrays.get("mean"), index.arrays.get("proj"))

    @staticmethod
    def index_key(spec: EmbedSpec) -> str:
        return f"embed-{spec.key}-{spec.pooling}-pca{spec.pca_dim}"

    @staticmethod
    def build(catalog: Catalog, embedder: OnnxEmbedder, progress: Progress | None = None,
              batch: int = 8) -> FeatureIndex:
        embedder.set_projection(None, None)
        ids: list[str] = []
        feats: list[np.ndarray] = []
        all_ids = catalog.image_ids()
        for start in range(0, len(all_ids), batch):
            chunk_ids, images = [], []
            for image_id in all_ids[start:start + batch]:
                im = catalog.load_image(image_id, size=(224, 312))
                if im is None:
                    continue
                chunk_ids.append(image_id)
                images.append(soften(im))
            if images:
                feats.append(embedder.embed(images))
                ids += chunk_ids
            if progress:
                progress(min(start + batch, len(all_ids)), len(all_ids))
        raw = np.vstack(feats) if feats else np.zeros((0, embedder.raw_dim), np.float32)
        arrays: dict[str, np.ndarray] = {}
        dim = int(embedder.spec.pca_dim)
        if dim > 0 and len(raw) > dim:
            mean = raw.mean(axis=0)
            _u, sing, vt = np.linalg.svd(raw - mean, full_matrices=False)
            var = sing[:dim] ** 2 / len(raw)
            eps = 1e-4 * float(sing[0] ** 2) / len(raw)
            proj = (vt[:dim].T / np.sqrt(var + eps)).astype(np.float32)
            out = (raw - mean) @ proj
            out = out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
            arrays = {"mean": mean.astype(np.float32), "proj": proj}
        else:
            out = raw
        return FeatureIndex(out, ids, EmbedMatcher.index_key(embedder.spec),
                            {"builtAt": time.time(), "images": len(ids), "model": embedder.spec.path,
                             "rawDim": int(raw.shape[1]) if raw.size else 0}, arrays)

    @staticmethod
    def load(catalog: Catalog, spec: EmbedSpec, models_dir: Path, threads: int) -> "EmbedMatcher":
        path = index_path(catalog.root, EmbedMatcher.index_key(spec))
        if not path.exists():
            raise FileNotFoundError(f"埋め込みの索引がありません: {path} (python -m bscs index --spec embed で作成)")
        embedder = OnnxEmbedder(spec, models_dir, threads=threads)
        return EmbedMatcher(catalog, FeatureIndex.load(path), embedder)

    def describe(self, crops: list[np.ndarray]) -> np.ndarray:
        return self.embedder.embed(crops)
