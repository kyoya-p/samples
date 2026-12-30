"""Configuration, model specifications, and runtime settings for BSCardScouter."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("BS_DATA_DIR", str(BASE_DIR / "data")))
CERTS_DIR = Path(os.environ.get("BS_CERTS_DIR", str(BASE_DIR / "certs")))
WEB_DIR = Path(__file__).resolve().parent / "web"

HTTP_HOST = os.environ.get("BS_HOST", "0.0.0.0")
HTTP_PORT = int(os.environ.get("BS_HTTP_PORT", "8104"))
HTTPS_PORT = int(os.environ.get("BS_HTTPS_PORT", "8504"))

# Access control mode:
# - "token": requires valid role token for protected endpoints (default secure mode)
# - "lan_open": permits local LAN viewer/camera without header while still honoring explicit tokens & admin checks
AUTH_MODE = os.environ.get("BS_AUTH_MODE", "token").strip().lower()
MAX_UPLOAD_BYTES = int(os.environ.get("BS_MAX_UPLOAD_BYTES", str(16 * 1024 * 1024)))
RATE_LIMIT_RPS = float(os.environ.get("BS_RATE_LIMIT_RPS", "45.0"))
RATE_LIMIT_BURST = int(os.environ.get("BS_RATE_LIMIT_BURST", "90"))

# Low-memory resilience guardrails
MEM_SOFT_LIMIT_MB = float(os.environ.get("BS_MEM_SOFT_LIMIT_MB", "768"))
MEM_HARD_LIMIT_MB = float(os.environ.get("BS_MEM_HARD_LIMIT_MB", "1280"))
DIAG_RING_SIZE = int(os.environ.get("BS_DIAG_RING_SIZE", "40"))
DIAG_EVENT_SIZE = int(os.environ.get("BS_DIAG_EVENT_SIZE", "200"))


@dataclass
class ModelSpec:
    id: str
    name: str
    kind: str  # "hybrid" | "ocr" | "visual" | "vlm"
    description: str
    offline_capable: bool
    target_infer_ms: float
    supports_low_res: bool
    default_params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


MODEL_SPECS: Dict[str, ModelSpec] = {
    "hybrid_v2": ModelSpec(
        id="hybrid_v2",
        name="Hybrid BS Scouter (Constrained ONNX OCR + Visual Memory + Optional VLM)",
        kind="hybrid",
        description=(
            "Fast multi-cue card detector + IoU/dHash live tracker + single-batch "
            "constrained-vocabulary PP-OCRv4 ONNX on tight BS card-number ROIs + "
            "auto-learned visual memory for 10+ FPS low-res video + optional Local VLM fallback."
        ),
        offline_capable=True,
        target_infer_ms=75.0,
        supports_low_res=True,
        default_params={"use_vlm_fallback": False, "auto_learn_visual_index": True},
    ),
    "ocr_fast": ModelSpec(
        id="ocr_fast",
        name="Fast Constrained-CTC ONNX OCR (PP-OCRv4 Rec)",
        kind="ocr",
        description=(
            "Pure local ONNX CRNN recognition restricted strictly to the 38-char Battle Spirits "
            "card-number alphabet (0-9, A-Z, -). Zero prior catalog needed; fast CPU batching."
        ),
        offline_capable=True,
        target_infer_ms=75.0,
        supports_low_res=False,
        default_params={"onnx_threads": 4, "enable_pass2_fallback": True},
    ),
    "ocr_dbnet": ModelSpec(
        id="ocr_dbnet",
        name="Full RapidOCR (DBNet Text Det + PP-OCRv4 Rec)",
        kind="ocr",
        description=(
            "General-purpose DBNet text detection + full Japanese/Alphanumeric recognition on "
            "footer and title bands. Higher latency, useful for non-standard layouts or titles."
        ),
        offline_capable=True,
        target_infer_ms=450.0,
        supports_low_res=False,
        default_params={"onnx_threads": 2, "read_title": True},
    ),
    "visual_hash": ModelSpec(
        id="visual_hash",
        name="Ultra-Fast Visual Signature Matcher (LAB + HSV + dHash + ORB)",
        kind="visual",
        description=(
            "Pure OpenCV artwork descriptor matcher against locally registered high-res card "
            "signatures. Runs <3 ms/card even on 540p video; zero neural network RAM."
        ),
        offline_capable=True,
        target_infer_ms=3.0,
        supports_low_res=True,
        default_params={"min_similarity": 0.62},
    ),
    "local_vlm": ModelSpec(
        id="local_vlm",
        name="Local VLM (OpenAI-Compatible Vision: llama.cpp / Ollama)",
        kind="vlm",
        description=(
            "Queries a locally hosted Vision-Language Model (e.g. llama-server with Qwen2.5-VL "
            "or SmolVLM2, or Ollama) via OpenAI-compatible Vision HTTP API on LAN/localhost."
        ),
        offline_capable=True,
        target_infer_ms=1500.0,
        supports_low_res=True,
        default_params={
            "vlm_base_url": os.environ.get("BS_VLM_BASE_URL", "http://127.0.0.1:8080/v1"),
            "vlm_model": os.environ.get("BS_VLM_MODEL", "qwen2.5-vl-3b"),
            "vlm_timeout_sec": float(os.environ.get("BS_VLM_TIMEOUT_SEC", "8.0")),
        },
    ),
}


@dataclass
class RuntimeConfig:
    active_model_id: str = os.environ.get("BS_DEFAULT_MODEL", "hybrid_v2")
    detect_max_side: int = 640
    target_fps: float = 10.0
    confidence_threshold: float = 0.45
    enable_tracker: bool = True
    tracker_ttl_sec: float = 15.0
    auto_learn_visual_index: bool = True
    onnx_threads: int = 4
    vlm_base_url: str = os.environ.get("BS_VLM_BASE_URL", "http://127.0.0.1:8080/v1")
    vlm_model: str = os.environ.get("BS_VLM_MODEL", "qwen2.5-vl-3b")
    vlm_api_key: str = os.environ.get("BS_VLM_API_KEY", "local-no-key")
    vlm_timeout_sec: float = float(os.environ.get("BS_VLM_TIMEOUT_SEC", "8.0"))
    use_vlm_fallback: bool = False
    save_debug_crops: bool = True
    overlay_jpeg_quality: int = 82

    def to_public_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("vlm_api_key", None)
        return d


def load_or_create_tokens() -> Dict[str, str]:
    """Load persisted role tokens or generate cryptographically random tokens on first boot."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tok_file = DATA_DIR / "tokens.json"

    env_admin = os.environ.get("BS_ADMIN_TOKEN")
    env_camera = os.environ.get("BS_CAMERA_TOKEN")
    env_viewer = os.environ.get("BS_VIEWER_TOKEN")
    if env_admin and env_camera and env_viewer:
        return {"admin": env_admin, "camera": env_camera, "viewer": env_viewer}

    if tok_file.exists():
        try:
            data = json.loads(tok_file.read_text(encoding="utf-8"))
            if all(k in data and isinstance(data[k], str) and len(data[k]) >= 12 for k in ("admin", "camera", "viewer")):
                return {
                    "admin": env_admin or data["admin"],
                    "camera": env_camera or data["camera"],
                    "viewer": env_viewer or data["viewer"],
                }
        except Exception:
            pass

    tokens = {
        "admin": env_admin or f"bsa_{secrets.token_urlsafe(18)}",
        "camera": env_camera or f"bsc_{secrets.token_urlsafe(18)}",
        "viewer": env_viewer or f"bsv_{secrets.token_urlsafe(18)}",
    }
    tok_file.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
    return tokens
