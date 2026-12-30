from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class RecognizedCardOut(BaseModel):
    index: int
    track_id: int
    bbox: List[int]  # [x, y, w, h]
    quad: List[List[float]]  # 4 x [x, y]
    detect_score: float
    card_no: str
    card_name: str = ""
    confidence: float
    method: str  # ocr_win / ocr_onnx / feature_match / local_vlm / track_cache / unknown
    match_source: str = ""  # ocr_code / ocr_title_catalog / enrolled_feature / vlm / none
    infer_ms: float
    ocr_raw: str = ""
    rotation_deg: int = 0
    stable_votes: int = 1
    crop_url: Optional[str] = None
    # 🤖 診断用解析ログ（候補・理由）をレスポンス/自動採取へ連携
    candidates: List[Dict[str, Any]] = Field(default_factory=list)
    reason: str = ""


class FrameRecognitionResponse(BaseModel):
    request_id: str
    frame_id: int
    timestamp: str
    image_width: int
    image_height: int
    active_model: str
    power_mode: str
    mode: Literal["live", "still"] = "live"  # 🤖 撮影モード (live / still) を明示
    skipped: bool = False
    frame_diff: float = 0.0
    detect_ms: float
    infer_ms_total: float
    infer_ms_per_card: float
    track_ms: float
    overlay_ms: float = 0.0
    total_ms: float
    estimated_fps: float
    card_count: int
    cards: List[RecognizedCardOut]
    overlay_image_b64: Optional[str] = None
    snapshot_id: Optional[str] = None
    capture_id: Optional[str] = None  # 🤖 未認識スチル等の自動採取バンドルID
    warnings: List[str] = Field(default_factory=list)


class ModelSwitchRequest(BaseModel):
    model: str
    power_mode: Optional[Literal["performance", "balanced", "eco"]] = None
    vlm_endpoint: Optional[str] = None
    vlm_model: Optional[str] = None
    vlm_enabled: Optional[bool] = None
    auto_enroll: Optional[bool] = None
    frame_diff_threshold: Optional[float] = Field(default=None, ge=0.0, le=50.0)


class CardCorrectionRequest(BaseModel):
    track_id: int
    card_no: str = Field(min_length=2, max_length=32)
    card_name: Optional[str] = Field(default="", max_length=80)
    enroll_feature: bool = True


class FeedbackRequest(BaseModel):
    verdict: Literal["pass", "fail"]
    comment: str = Field(default="", max_length=1000)
    expected_cards: List[str] = Field(default_factory=list)
    source: str = Field(default="ui", max_length=40)
    snapshot_id: Optional[str] = None
    mode: Optional[Literal["live", "still"]] = None  # 🤖 判定時の撮影モード記録用


class BenchmarkRequest(BaseModel):
    model: Optional[str] = None
    repeats: int = Field(default=1, ge=1, le=20)
    source: Literal["latest_frame", "synthetic_6cards"] = "synthetic_6cards"
    reset_cache: bool = False
