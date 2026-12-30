from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import numpy as np


# 🤖 識別不可カード番号をアプリ全体で "UNK" に統一
UNKNOWN_CARD_NO = "UNK"


def is_unknown_card_no(card_no: Optional[str]) -> bool:
    """Return True when card_no represents an unidentified card (UNK / UNKNOWN / empty)."""
    return not card_no or card_no.strip().upper() in (UNKNOWN_CARD_NO, "UNKNOWN")


@dataclass
class RecognitionResult:
    card_no: str = UNKNOWN_CARD_NO  # 🤖 既定値を UNK に統一
    card_name: str = ""
    confidence: float = 0.0
    method: str = "unknown"  # fast_feature / ocr_win / ocr_onnx / hybrid / local_vlm / track_cache / unknown
    match_source: str = "none"  # enrolled_feature / ocr_code / ocr_title_catalog / ocr_code_fuzzy / ocr_title_unregistered / vlm / none
    infer_ms: float = 0.0
    ocr_raw: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_identified(self) -> bool:
        return bool(not is_unknown_card_no(self.card_no) and self.confidence >= 0.45)


class BaseRecognizer(ABC):
    """Abstract interface for switchable BS card recognition backends."""

    name: str = "base"
    display_name: str = "Base"
    description: str = ""

    @abstractmethod
    def recognize(self, crop_bgr: np.ndarray, context: Optional[Dict[str, Any]] = None) -> RecognitionResult:
        raise NotImplementedError

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "available": True,
            "details": {},
        }

    def close(self) -> None:
        return None
