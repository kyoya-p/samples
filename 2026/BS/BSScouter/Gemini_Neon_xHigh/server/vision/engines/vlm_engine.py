"""Local VLM / LLM Vision engine (OpenAI-compatible API: llama.cpp llama-server, Ollama, LM Studio)."""

from __future__ import annotations

import base64
import json
import re
import time
from typing import Any, Dict, List, Optional

import cv2
import httpx
import numpy as np

from ..bs_parser import lookup_known_title, parse_bs_card_no
from ..detector import WarpedCard
from .base import CardRecognition, RecognitionEngine
from .ocr_engine import _extract_footer


def _compose_vlm_card_image(wc: WarpedCard) -> bytes:
    """
    Build a compact composite JPEG combining:
      - Left: resized upright card (240x350)
      - Right: zoomed bottom-right card-number footer (240x120) stacked cleanly
    This lets small 2B-4B Local VLMs read tiny BS card numbers reliably with minimal vision tokens.
    """
    card_small = cv2.resize(wc.image, (240, 350), interpolation=cv2.INTER_AREA)
    f0 = _extract_footer(wc.image)
    f0_rs = cv2.resize(f0, (240, 110), interpolation=cv2.INTER_CUBIC)
    f180 = _extract_footer(wc.image_180)
    f180_rs = cv2.resize(f180, (240, 110), interpolation=cv2.INTER_CUBIC)

    panel = np.full((350, 240, 3), 24, dtype=np.uint8)
    cv2.putText(panel, "FOOTER (0 deg)", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (230, 240, 255), 1, cv2.LINE_AA)
    panel[30:140, 0:240] = f0_rs
    cv2.putText(panel, "FOOTER (180 deg)", (8, 178), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (230, 240, 255), 1, cv2.LINE_AA)
    panel[188:298, 0:240] = f180_rs

    comp = np.hstack([card_small, panel])
    ok, buf = cv2.imencode(".jpg", comp, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return buf.tobytes() if ok else b""


VLM_SYSTEM_PROMPT = (
    "You are a Battle Spirits trading card OCR specialist. "
    "Read the BS Card Number printed in the bottom-right footer of the card "
    "(formats like BS72-063, BS72-CX03, 26RBS01-116, 26RSD03-002, SD55-011). "
    "Reply ONLY with strict JSON: {\"card_no\": \"<CODE or null>\", \"card_name\": \"<Japanese title or empty>\"}."
)


class LocalVLMEngine(RecognitionEngine):
    """
    Local LLM/VLM engine speaking OpenAI-compatible /v1/chat/completions Vision API.
    Works completely offline with llama.cpp `llama-server`, `Ollama`, or `LM Studio`.
    """

    engine_id = "local_vlm"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8080/v1",
        model: str = "qwen2.5-vl-3b",
        api_key: str = "local-no-key",
        timeout_sec: float = 8.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_sec = timeout_sec
        self._last_probe_ts = 0.0
        self._last_health: Dict[str, Any] = {
            "engine_id": self.engine_id,
            "available": False,
            "detail": "not_probed",
        }

    def configure(self, base_url: str, model: str, timeout_sec: float, api_key: Optional[str] = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_sec = float(timeout_sec)
        if api_key is not None:
            self.api_key = api_key
        self._last_probe_ts = 0.0

    def health(self, force_probe: bool = False) -> Dict[str, Any]:
        now = time.time()
        if not force_probe and (now - self._last_probe_ts) < 5.0:
            return dict(self._last_health)
        self._last_probe_ts = now
        try:
            with httpx.Client(timeout=1.2) as client:
                resp = client.get(
                    f"{self.base_url}/models",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
            if resp.status_code == 200:
                data = resp.json()
                models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict)]
                self._last_health = {
                    "engine_id": self.engine_id,
                    "available": True,
                    "base_url": self.base_url,
                    "model": self.model,
                    "server_models": models[:8],
                    "detail": "reachable",
                }
            else:
                self._last_health = {
                    "engine_id": self.engine_id,
                    "available": False,
                    "base_url": self.base_url,
                    "model": self.model,
                    "detail": f"http_{resp.status_code}",
                }
        except Exception as exc:
            self._last_health = {
                "engine_id": self.engine_id,
                "available": False,
                "base_url": self.base_url,
                "model": self.model,
                "detail": f"unreachable ({type(exc).__name__}): start llama-server or Ollama on {self.base_url}",
            }
        return dict(self._last_health)

    def _recognize_one(self, wc: WarpedCard) -> CardRecognition:
        t0 = time.perf_counter()
        jpg = _compose_vlm_card_image(wc)
        b64 = base64.b64encode(jpg).decode("ascii")
        payload = {
            "model": self.model,
            "temperature": 0.0,
            "max_tokens": 96,
            "messages": [
                {"role": "system", "content": VLM_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Extract the Battle Spirits card number and card name as JSON."},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    ],
                },
            ],
        }
        roi = _extract_footer(wc.image)
        try:
            with httpx.Client(timeout=self.timeout_sec) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            raw_str = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        except Exception as exc:
            dt_ms = (time.perf_counter() - t0) * 1000.0
            return CardRecognition(
                card_no=None,
                confidence=0.0,
                engine_id=self.engine_id,
                engine_short="VLM",
                infer_ms=round(dt_ms, 2),
                raw_text="",
                needs_keyframe=(not wc.is_high_res),
                roi_crop=roi,
                notes=f"vlm_error: {type(exc).__name__}: {exc}",
            )

        dt_ms = (time.perf_counter() - t0) * 1000.0
        card_no_raw = ""
        card_name = ""
        # Extract JSON block if present
        jm = re.search(r"\{.*\}", raw_str, flags=re.DOTALL)
        if jm:
            try:
                obj = json.loads(jm.group(0))
                card_no_raw = str(obj.get("card_no") or "")
                card_name = str(obj.get("card_name") or "").strip()
            except Exception:
                card_no_raw = raw_str
        else:
            card_no_raw = raw_str

        parsed = parse_bs_card_no(card_no_raw, ocr_conf=0.88) or parse_bs_card_no(raw_str, ocr_conf=0.82)
        if parsed is not None:
            return CardRecognition(
                card_no=parsed.card_no,
                card_name=card_name or lookup_known_title(parsed.card_no),
                confidence=round(parsed.parse_score, 3),
                engine_id=self.engine_id,
                engine_short="VLM",
                infer_ms=round(dt_ms, 2),
                raw_text=raw_str[:200],
                roi_crop=roi,
                notes=f"vlm_model={self.model}",
            )

        return CardRecognition(
            card_no=None,
            card_name=card_name,
            confidence=0.0,
            engine_id=self.engine_id,
            engine_short="VLM",
            infer_ms=round(dt_ms, 2),
            raw_text=raw_str[:200],
            needs_keyframe=(not wc.is_high_res),
            roi_crop=roi,
            notes="vlm_no_valid_bs_code",
        )

    def recognize_batch(self, cards: List[WarpedCard]) -> List[CardRecognition]:
        return [self._recognize_one(c) for c in cards]
