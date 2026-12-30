from __future__ import annotations

import base64
import json
import re
import time
from typing import Any, Dict, Optional

import cv2
import httpx
import numpy as np

from ..catalog import CardCatalog, extract_card_codes
from .base import BaseRecognizer, RecognitionResult, UNKNOWN_CARD_NO, is_unknown_card_no  # 🤖 UNK統一

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


class LocalVLMRecognizer(BaseRecognizer):
    """
    OpenAI-compatible Local LLM/VLM recognizer (works with llama.cpp llama-server, Ollama, vLLM).
    Gracefully reports unavailable when no local VLM server is running — never fabricates output.
    """

    name = "local_vlm"
    display_name = "Local VLM (llama.cpp / Ollama)"
    description = "OpenAI互換ローカルVLMエンドポイント経由でカード番号・名称をJSON認識（要ローカルVLMサーバ起動）。"

    def __init__(
        self,
        catalog: CardCatalog,
        endpoint: str = "http://127.0.0.1:8180/v1/chat/completions",
        model: str = "qwen2.5-vl-3b-instruct",
        timeout_sec: float = 12.0,
        max_tokens: int = 128,
    ) -> None:
        self.catalog = catalog
        self.endpoint = endpoint
        self.model = model
        self.timeout_sec = timeout_sec
        self.max_tokens = max_tokens
        self._last_health_ok: Optional[bool] = None
        self._last_health_ts: float = 0.0
        self._last_error: str = ""

    def update_config(
        self,
        endpoint: Optional[str] = None,
        model: Optional[str] = None,
        timeout_sec: Optional[float] = None,
    ) -> None:
        if endpoint:
            self.endpoint = endpoint.strip()
        if model:
            self.model = model.strip()
        if timeout_sec is not None:
            self.timeout_sec = float(timeout_sec)
        self._last_health_ok = None
        self._last_health_ts = 0.0

    def _health_url(self) -> str:
        base = self.endpoint
        if "/v1/" in base:
            return base.split("/v1/")[0] + "/v1/models"
        return base.rstrip("/") + "/models"

    def check_health(self, force: bool = False) -> bool:
        now = time.time()
        if not force and self._last_health_ok is not None and (now - self._last_health_ts) < 10.0:
            return self._last_health_ok
        try:
            with httpx.Client(timeout=1.5) as client:
                r = client.get(self._health_url())
                ok = r.status_code < 500
                self._last_health_ok = ok
                self._last_error = "" if ok else f"HTTP {r.status_code}"
        except Exception as exc:
            self._last_health_ok = False
            self._last_error = str(exc)
        self._last_health_ts = now
        return bool(self._last_health_ok)

    def recognize(self, crop_bgr: np.ndarray, context: Optional[Dict[str, Any]] = None) -> RecognitionResult:
        t0 = time.perf_counter()
        if not self.check_health():
            return RecognitionResult(
                card_no=UNKNOWN_CARD_NO,  # 🤖 UNK統一
                confidence=0.0,
                method=self.name,
                match_source="none",
                infer_ms=(time.perf_counter() - t0) * 1000.0,
                ocr_raw="",
                metadata={"error": f"local_vlm_unavailable: {self._last_error}", "endpoint": self.endpoint, "reason": "local_vlm_unavailable"},
            )

        # Keep payload lightweight for CPU-bound llama-server latency
        h, w = crop_bgr.shape[:2]
        scale = min(1.0, 672.0 / float(max(h, w)))
        img = cv2.resize(crop_bgr, (int(w * scale), int(h * scale))) if scale < 1.0 else crop_bgr
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not ok:
            return RecognitionResult(method=self.name, infer_ms=(time.perf_counter() - t0) * 1000.0)
        b64 = base64.b64encode(buf.tobytes()).decode("ascii")

        prompt = (
            "これはバトルスピリッツ(BS)のカード画像です。"
            "右下のカード番号(例: BS72-063, BS72-CX03, 26RBS01-116)とカード名を読み取り、"
            'JSONのみで {"card_no":"...", "name":"...", "confidence":0.0} を返してください。'
            "読めない場合は card_no を UNK にしてください。"  # 🤖 識別不可表記をUNKに統一
        )
        payload = {
            "model": self.model,
            "temperature": 0.0,
            "max_tokens": self.max_tokens,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    ],
                }
            ],
        }

        try:
            with httpx.Client(timeout=self.timeout_sec) as client:
                resp = client.post(self.endpoint, json=payload)
                resp.raise_for_status()
                data = resp.json()
            text = data["choices"][0]["message"]["content"]
            elapsed = (time.perf_counter() - t0) * 1000.0
        except Exception as exc:
            self._last_health_ok = False
            self._last_error = str(exc)
            return RecognitionResult(
                card_no=UNKNOWN_CARD_NO,  # 🤖 UNK統一
                confidence=0.0,
                method=self.name,
                match_source="none",
                infer_ms=(time.perf_counter() - t0) * 1000.0,
                metadata={"error": str(exc), "reason": "local_vlm_request_error"},
            )

        card_no = UNKNOWN_CARD_NO  # 🤖 UNK統一
        card_name = ""
        conf = 0.0
        m = _JSON_BLOCK_RE.search(text)
        if m:
            try:
                parsed = json.loads(m.group(0))
                raw_no = str(parsed.get("card_no") or UNKNOWN_CARD_NO).strip().upper()
                card_no = UNKNOWN_CARD_NO if is_unknown_card_no(raw_no) else raw_no
                card_name = str(parsed.get("name") or "").strip()
                conf = float(parsed.get("confidence", 0.72 if not is_unknown_card_no(card_no) else 0.0))
            except (json.JSONDecodeError, ValueError, TypeError):
                pass

        if is_unknown_card_no(card_no):
            codes = extract_card_codes(text)
            if codes:
                card_no, conf = codes[0]
        if not is_unknown_card_no(card_no):
            entry = self.catalog.lookup_code(card_no)
            if entry and not card_name:
                card_name = entry.name
        elif card_name:
            hit = self.catalog.match_title([card_name])
            if hit:
                card_no = hit[0].card_no
                card_name = hit[0].name
                conf = hit[1] * 0.9

        return RecognitionResult(
            card_no=card_no,
            card_name=card_name,
            confidence=float(np.clip(conf, 0.0, 0.99)),
            method=self.name,
            match_source="vlm" if not is_unknown_card_no(card_no) else ("vlm_title_unregistered" if card_name else "none"),
            infer_ms=elapsed,
            ocr_raw=text[:240],
        )

    def status(self) -> Dict[str, Any]:
        avail = self.check_health()
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "available": avail,
            "details": {
                "endpoint": self.endpoint,
                "model": self.model,
                "last_error": self._last_error,
                "timeout_sec": self.timeout_sec,
            },
        }
