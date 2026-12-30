from __future__ import annotations

import time
from typing import Any, Dict, Optional

import numpy as np

from .base import BaseRecognizer, RecognitionResult, UNKNOWN_CARD_NO  # 🤖 UNK統一
from .fast_feature import FastFeatureRecognizer
from .local_vlm import LocalVLMRecognizer
from .ocr_engine import RapidOCRRecognizer, WinOCRRecognizer


class HybridRecognizer(BaseRecognizer):
    """
    Recommended multi-stage recognizer:
      1. FastFeature (<5ms/card): instant re-identification for enrolled/tracked cards (10+ fps video!).
      2. WinOCR ja (15-90ms/card): fast Japanese title & code OCR offline.
      3. Deep fallback (optional on high-res crops): RapidOCR code strip (reads 26RBS01-116 etc.)
         and Local VLM if explicitly enabled & reachable.
      4. Auto-enrolls confident results into FastFeature so subsequent frames skip OCR completely.
    """

    name = "hybrid"
    display_name = "Hybrid (Fast Feature + WinOCR + ONNX/VLM)"
    description = "推奨構成。登録済み特徴量(<5ms)→日本語OCR(15-90ms)→高解像度のみONNX番号読取/VLM→自動学習。"

    def __init__(
        self,
        fast_feature: FastFeatureRecognizer,
        win_ocr: WinOCRRecognizer,
        rapid_ocr: RapidOCRRecognizer,
        local_vlm: LocalVLMRecognizer,
        auto_enroll: bool = True,
        vlm_enabled: bool = False,
    ) -> None:
        self.fast_feature = fast_feature
        self.win_ocr = win_ocr
        self.rapid_ocr = rapid_ocr
        self.local_vlm = local_vlm
        self.auto_enroll = auto_enroll
        self.vlm_enabled = vlm_enabled

    def recognize(self, crop_bgr: np.ndarray, context: Optional[Dict[str, Any]] = None) -> RecognitionResult:
        t0 = time.perf_counter()
        ctx = context or {}
        is_still = bool(ctx.get("is_still", False))
        allow_deep_fallback = bool(ctx.get("allow_deep_fallback", is_still))

        # Stage 1: Fast feature lookup (<5ms) — skip only when user forces fresh OCR on still
        if not ctx.get("force_ocr", False):
            fres = self.fast_feature.recognize(crop_bgr, ctx)
            if fres.is_identified:
                fres.metadata["stage"] = "fast_feature"
                return fres

        best: Optional[RecognitionResult] = None

        # Stage 2: Fast Japanese OCR (WinOCR on Windows)
        if self.win_ocr.status()["available"]:
            wres = self.win_ocr.recognize(crop_bgr, ctx)
            best = wres
            if wres.is_identified and wres.confidence >= 0.62:
                if self.auto_enroll:
                    self.fast_feature.enroll(
                        card_no=wres.card_no,
                        crop_bgr=crop_bgr,
                        card_name=wres.card_name,
                        source=wres.method,
                        confidence=wres.confidence,
                    )
                wres.infer_ms = (time.perf_counter() - t0) * 1000.0
                wres.metadata["stage"] = "ocr_win"
                return wres

        # Stage 3: High-res deep OCR fallback (RapidOCR code strip) on still images or explicit deep scan
        h, w = crop_bgr.shape[:2]
        if allow_deep_fallback and min(h, w) >= 360 and self.rapid_ocr.status()["available"]:
            rres = self.rapid_ocr.recognize(crop_bgr, ctx)
            # 🤖 Stage 2(WinOCR)が抽出したカード名候補をフォールバック結果へ引き継ぐ
            if best is not None and best.card_name and not rres.card_name:
                rres.card_name = best.card_name
            if best is None or rres.confidence > best.confidence:
                best = rres
            if rres.is_identified:
                if self.auto_enroll:
                    self.fast_feature.enroll(
                        card_no=rres.card_no,
                        crop_bgr=crop_bgr,
                        card_name=rres.card_name,
                        source=rres.method,
                        confidence=rres.confidence,
                    )
                rres.infer_ms = (time.perf_counter() - t0) * 1000.0
                rres.metadata["stage"] = "ocr_onnx"
                return rres

        # Stage 4: Optional Local VLM fallback when explicitly enabled & server reachable
        if allow_deep_fallback and self.vlm_enabled and self.local_vlm.check_health():
            vres = self.local_vlm.recognize(crop_bgr, ctx)
            if best is not None and best.card_name and not vres.card_name:
                vres.card_name = best.card_name
            if best is None or vres.confidence > best.confidence:
                best = vres
            if vres.is_identified and self.auto_enroll:
                self.fast_feature.enroll(
                    card_no=vres.card_no,
                    crop_bgr=crop_bgr,
                    card_name=vres.card_name,
                    source=vres.method,
                    confidence=vres.confidence,
                )
            vres.infer_ms = (time.perf_counter() - t0) * 1000.0
            vres.metadata["stage"] = "local_vlm"
            return vres

        out = best or RecognitionResult(card_no=UNKNOWN_CARD_NO, method=self.name, match_source="none")
        out.infer_ms = (time.perf_counter() - t0) * 1000.0
        out.metadata.setdefault("stage", "unresolved")
        return out

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "available": True,
            "details": {
                "auto_enroll": self.auto_enroll,
                "vlm_enabled": self.vlm_enabled,
                "enrolled_cards": self.fast_feature.count(),
                "win_ocr_available": self.win_ocr.status()["available"],
                "rapid_ocr_available": self.rapid_ocr.status()["available"],
                "local_vlm_available": self.local_vlm.check_health() if self.vlm_enabled else False,
            },
        }
