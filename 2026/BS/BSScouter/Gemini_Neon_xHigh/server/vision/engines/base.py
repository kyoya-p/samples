"""Base interfaces and data structures for BSCardScouter recognition engines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ..detector import WarpedCard


@dataclass
class CardRecognition:
    card_no: Optional[str] = None
    card_name: str = ""
    confidence: float = 0.0
    engine_id: str = ""
    engine_short: str = ""  # "OCR" | "DBN" | "VIS" | "VLM" | "TRK"
    infer_ms: float = 0.0
    raw_text: str = ""
    candidates: List[Tuple[str, float, str]] = field(default_factory=list)
    orientation_deg: int = 0
    needs_keyframe: bool = False
    roi_crop: Optional[np.ndarray] = None  # Small footer ROI for LLM diagnostics
    notes: str = ""


class RecognitionEngine(ABC):
    engine_id: str = "base"

    @abstractmethod
    def recognize_batch(self, cards: List[WarpedCard]) -> List[CardRecognition]:
        """Recognize a batch of warped cards in a single pass."""

    def health(self) -> Dict[str, Any]:
        return {"engine_id": self.engine_id, "available": True, "detail": "ready"}

    def unload(self) -> None:
        """Release model weights/buffers when switching models (low-memory resilience)."""
        return None
