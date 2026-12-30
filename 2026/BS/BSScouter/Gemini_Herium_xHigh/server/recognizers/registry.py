from __future__ import annotations

from typing import Dict, List

from ..catalog import CardCatalog
from ..config import RuntimeConfig
from .base import BaseRecognizer
from .fast_feature import FastFeatureRecognizer
from .hybrid import HybridRecognizer
from .local_vlm import LocalVLMRecognizer
from .ocr_engine import RapidOCRRecognizer, WinOCRRecognizer


class RecognizerRegistry:
    """Manages runtime-switchable BS card recognition backends."""

    def __init__(self, config: RuntimeConfig, catalog: CardCatalog, max_enrolled_cards: int = 128) -> None:
        self.config = config
        self.catalog = catalog
        self.fast_feature = FastFeatureRecognizer(
            match_threshold=config.feature_match_threshold,
            max_entries=max_enrolled_cards * 2,
        )
        self.win_ocr = WinOCRRecognizer(catalog)
        self.rapid_ocr = RapidOCRRecognizer(catalog)
        self.local_vlm = LocalVLMRecognizer(
            catalog=catalog,
            endpoint=config.vlm_endpoint,
            model=config.vlm_model,
            timeout_sec=config.vlm_timeout_sec,
            max_tokens=config.vlm_max_tokens,
        )
        self.hybrid = HybridRecognizer(
            fast_feature=self.fast_feature,
            win_ocr=self.win_ocr,
            rapid_ocr=self.rapid_ocr,
            local_vlm=self.local_vlm,
            auto_enroll=config.auto_enroll,
            vlm_enabled=config.vlm_enabled,
        )
        self._backends: Dict[str, BaseRecognizer] = {
            "hybrid": self.hybrid,
            "fast_feature": self.fast_feature,
            "ocr_win": self.win_ocr,
            "ocr_onnx": self.rapid_ocr,
            "local_vlm": self.local_vlm,
        }
        self.active_name: str = config.active_model if config.active_model in self._backends else "hybrid"

    @property
    def active(self) -> BaseRecognizer:
        return self._backends[self.active_name]

    def switch(self, name: str) -> BaseRecognizer:
        if name not in self._backends:
            raise ValueError(f"Unknown model '{name}'. Available: {sorted(self._backends.keys())}")
        self.active_name = name
        self.config.active_model = name
        return self._backends[name]

    def sync_config(self) -> None:
        self.fast_feature.match_threshold = self.config.feature_match_threshold
        self.hybrid.auto_enroll = self.config.auto_enroll
        self.hybrid.vlm_enabled = self.config.vlm_enabled
        self.local_vlm.update_config(
            endpoint=self.config.vlm_endpoint,
            model=self.config.vlm_model,
            timeout_sec=self.config.vlm_timeout_sec,
        )

    def list_models(self) -> List[Dict]:
        out = []
        for name, backend in self._backends.items():
            st = backend.status()
            st["active"] = (name == self.active_name)
            out.append(st)
        return out
