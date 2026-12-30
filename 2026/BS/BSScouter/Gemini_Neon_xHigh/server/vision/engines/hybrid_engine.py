"""Hybrid BS Scouter engine combining Fast Constrained-CTC ONNX OCR, Visual Memory, and optional Local VLM."""

from __future__ import annotations

import time
from typing import Any, Dict, List

from ..detector import WarpedCard
from .base import CardRecognition, RecognitionEngine
from .ocr_engine import FastBSOCREngine
from .visual_engine import VisualMemoryEngine
from .vlm_engine import LocalVLMEngine


class HybridScouterEngine(RecognitionEngine):
    """
    Recommended default BSCardScouter engine:
    - High-res cards (still / keyframe): batched FastBSOCREngine -> auto-learns visual signature ->
      VisualMemory fallback -> optional Local VLM fallback.
    - Low-res video cards (e.g. 540x960 live stream): VisualMemoryEngine (<3 ms/card!) ->
      if unknown, requests a single high-res keyframe from the camera app!
    """

    engine_id = "hybrid_v2"

    def __init__(
        self,
        ocr_engine: FastBSOCREngine,
        visual_engine: VisualMemoryEngine,
        vlm_engine: LocalVLMEngine,
        auto_learn: bool = True,
        use_vlm_fallback: bool = False,
    ):
        self.ocr_engine = ocr_engine
        self.visual_engine = visual_engine
        self.vlm_engine = vlm_engine
        self.auto_learn = auto_learn
        self.use_vlm_fallback = use_vlm_fallback

    def health(self) -> Dict[str, Any]:
        return {
            "engine_id": self.engine_id,
            "available": True,
            "auto_learn": self.auto_learn,
            "use_vlm_fallback": self.use_vlm_fallback,
            "ocr": self.ocr_engine.health(),
            "visual": self.visual_engine.health(),
            "vlm": self.vlm_engine.health(),
        }

    def recognize_batch(self, cards: List[WarpedCard], is_still: bool = True) -> List[CardRecognition]:
        # 🤖 AI 修正 (2026-12-29): ライブ(is_still=False)とスチル(is_still=True)を明確分離。
        # ライブ時は重OCR・タイトルOCRを実行せず VisualMemory のみ(<3ms/枚)で10fps/0.1s目標を維持し、
        # スチル/キーフレーム時のみ高精度OCR(フッター+日本語タイトル辞書照合)＋VisualMemory学習を実行する。
        if not cards:
            return []
        results: List[CardRecognition | None] = [None] * len(cards)

        if is_still:
            hi_indices = [i for i, c in enumerate(cards) if c.is_high_res]
            lo_indices = [i for i, c in enumerate(cards) if not c.is_high_res]
        else:
            hi_indices = []
            lo_indices = list(range(len(cards)))

        # 1. High-resolution cards: run fast batched ONNX OCR
        if hi_indices:
            hi_cards = [cards[i] for i in hi_indices]
            hi_recs = self.ocr_engine.recognize_batch(hi_cards)
            for idx, wc, rec in zip(hi_indices, hi_cards, hi_recs):
                if rec.card_no and rec.confidence >= 0.55 and self.auto_learn:
                    oriented_img = wc.image if rec.orientation_deg == 0 else wc.image_180
                    self.visual_engine.learn(
                        card_no=rec.card_no,
                        card_img=oriented_img,
                        card_name=rec.card_name,
                        confidence=rec.confidence,
                        source="hybrid_ocr_learn",
                    )
                elif not rec.card_no:
                    # Fallback A: visual index match
                    vis_rec = self.visual_engine.match_one(wc)
                    if vis_rec.card_no:
                        vis_rec.infer_ms = round(rec.infer_ms + vis_rec.infer_ms, 2)
                        vis_rec.roi_crop = rec.roi_crop
                        # 🤖 AI 追記 (2026-12-28): 視覚照合ヒット時にカード名が空なら高画質タイトルOCR結果を補完して保持
                        if not vis_rec.card_name and rec.card_name:
                            vis_rec.card_name = rec.card_name
                            if self.auto_learn:
                                oriented_v = wc.image if vis_rec.orientation_deg == 0 else wc.image_180
                                self.visual_engine.learn(
                                    card_no=vis_rec.card_no,
                                    card_img=oriented_v,
                                    card_name=vis_rec.card_name,
                                    confidence=vis_rec.confidence,
                                    source="hybrid_title_enrich",
                                )
                        vis_rec.notes = f"ocr_miss->visual_hit({vis_rec.notes})"
                        rec = vis_rec
                    # Fallback B: optional Local VLM if enabled & reachable
                    elif self.use_vlm_fallback and self.vlm_engine.health().get("available"):
                        vlm_rec = self.vlm_engine.recognize_batch([wc])[0]
                        vlm_rec.infer_ms = round(rec.infer_ms + vlm_rec.infer_ms, 2)
                        if vlm_rec.card_no and self.auto_learn:
                            self.visual_engine.learn(
                                card_no=vlm_rec.card_no,
                                card_img=wc.image,
                                card_name=vlm_rec.card_name,
                                confidence=vlm_rec.confidence,
                                source="hybrid_vlm_learn",
                            )
                        rec = vlm_rec
                results[idx] = rec

        # 2. Low-resolution live video cards: query Visual Memory first (<3 ms/card!)
        if lo_indices:
            for idx in lo_indices:
                wc = cards[idx]
                t0 = time.perf_counter()
                vis_rec = self.visual_engine.match_one(wc)
                if vis_rec.card_no:
                    results[idx] = vis_rec
                else:
                    # Optional VLM fallback if explicitly enabled & reachable
                    if self.use_vlm_fallback and self.vlm_engine.health().get("available"):
                        vlm_rec = self.vlm_engine.recognize_batch([wc])[0]
                        if vlm_rec.card_no:
                            results[idx] = vlm_rec
                            continue
                    # Honestly report low-res limitation and signal Camera App to send a high-res keyframe!
                    vis_rec.infer_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    vis_rec.needs_keyframe = True
                    vis_rec.notes = (
                        f"low_res({int(wc.detection.short_side_px)}x{int(wc.detection.long_side_px)}px); "
                        f"footer_text~4px_unreadable; {vis_rec.notes}; requesting_keyframe"
                    )
                    results[idx] = vis_rec

        return [r for r in results if r is not None]
