"""End-to-end BSCardScouter recognition pipeline with hot-swappable models and backpressure."""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .config import MODEL_SPECS, RuntimeConfig
from .diagnostics import DiagnosticsStore, FrameTrace
from .memory_guard import MemoryGuard
from .storage import ScouterStorage
from .vision.detector import CardDetector, WarpedCard, compute_dhash
from .vision.engines.base import CardRecognition, RecognitionEngine
from .vision.engines.hybrid_engine import HybridScouterEngine
from .vision.engines.ocr_engine import FastBSOCREngine, FullRapidOCREngine, _extract_footer  # 🤖 AI 追記 (2026-12-28): 両向きROI採取用
from .vision.engines.visual_engine import VisualMemoryEngine
from .vision.engines.vlm_engine import LocalVLMEngine
from .vision.overlay import render_overlay
from .vision.title_ocr import JapaneseTitleExtractor  # 🤖 AI 追記 (2026-12-28): タイトルROI採取用
from .vision.tracker import CardTracker


class ScouterPipeline:
    """Thread-safe coordinator owning detector, tracker, switchable engines, overlay & latest frame."""

    def __init__(self, storage: ScouterStorage, memory_guard: MemoryGuard, diag: DiagnosticsStore):
        self.storage = storage
        self.memory_guard = memory_guard
        self.diag = diag
        self.config = RuntimeConfig()
        self._lock = threading.RLock()

        self.detector = CardDetector(max_side=self.config.detect_max_side)
        self.tracker = CardTracker(ttl_sec=self.config.tracker_ttl_sec)

        # Initialize engines lazily (weights load on demand; unloaded when switching away)
        self.ocr_fast = FastBSOCREngine(onnx_threads=self.config.onnx_threads)
        self.ocr_dbnet = FullRapidOCREngine(onnx_threads=max(1, self.config.onnx_threads // 2))
        self.visual_engine = VisualMemoryEngine(storage=self.storage)
        self.vlm_engine = LocalVLMEngine(
            base_url=self.config.vlm_base_url,
            model=self.config.vlm_model,
            api_key=self.config.vlm_api_key,
            timeout_sec=self.config.vlm_timeout_sec,
        )
        self.hybrid_engine = HybridScouterEngine(
            ocr_engine=self.ocr_fast,
            visual_engine=self.visual_engine,
            vlm_engine=self.vlm_engine,
            auto_learn=self.config.auto_learn_visual_index,
            use_vlm_fallback=self.config.use_vlm_fallback,
        )
        self._engines: Dict[str, RecognitionEngine] = {
            "hybrid_v2": self.hybrid_engine,
            "ocr_fast": self.ocr_fast,
            "ocr_dbnet": self.ocr_dbnet,
            "visual_hash": self.visual_engine,
            "local_vlm": self.vlm_engine,
        }

        # Latest rendered overlay + JSON payload for live viewers & MJPEG stream
        self._latest_lock = threading.Lock()
        self._latest_overlay_jpg: Optional[bytes] = None
        self._latest_result: Optional[Dict[str, Any]] = None
        self._latest_raw_jpg: Optional[bytes] = None  # 🤖 AI 追記 (2026-12-28): スチルフォールバック/採取用原画像
        self._latest_seq: int = 0
        # 🤖 AI 追記 (2026-12-28): 撮影モード (live / still) とスチル専用保持領域
        self._capture_mode: str = "live"
        self._still_overlay_jpg: Optional[bytes] = None
        self._still_result: Optional[Dict[str, Any]] = None
        self._still_seq: int = 0
        self._live_busy = False
        self._frame_counter: int = 0

        # Register low-memory eviction hooks
        self.memory_guard.register_eviction_hook(self.diag.evict_under_memory_pressure)
        self.memory_guard.register_eviction_hook(self._on_memory_pressure)

    def _on_memory_pressure(self, pressure: str) -> None:
        if pressure == "critical":
            if self.config.active_model_id != "ocr_dbnet":
                self.ocr_dbnet.unload()
            self.tracker.prune()

    @property
    def active_engine(self) -> RecognitionEngine:
        return self._engines[self.config.active_model_id]

    def list_models(self) -> List[Dict[str, Any]]:
        out = []
        for mid, spec in MODEL_SPECS.items():
            d = spec.to_dict()
            d["active"] = (mid == self.config.active_model_id)
            d["health"] = self._engines[mid].health()
            out.append(d)
        return out

    def select_model(self, model_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if model_id not in MODEL_SPECS:
            raise ValueError(f"Unknown model_id '{model_id}'. Available: {list(MODEL_SPECS.keys())}")
        with self._lock:
            prev = self.config.active_model_id
            if prev != model_id:
                # Release heavy unused model weights to preserve RAM
                if prev == "ocr_dbnet":
                    self.ocr_dbnet.unload()
                self.config.active_model_id = model_id
                self.tracker.reset()
            if params:
                self._apply_params_locked(params)
            self.diag.record_event(
                "model_switch",
                f"Switched model from '{prev}' to '{model_id}'",
                {"prev": prev, "active": model_id, "params": params or {}},
            )
            return {
                "previous_model_id": prev,
                "active_model_id": self.config.active_model_id,
                "config": self.config.to_public_dict(),
                "health": self.active_engine.health(),
            }

    def update_config(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._apply_params_locked(patch)
            self.diag.record_event("config_update", "Updated runtime config", patch)
            return self.config.to_public_dict()

    def _apply_params_locked(self, params: Dict[str, Any]) -> None:
        if "detect_max_side" in params and params["detect_max_side"] is not None:
            self.config.detect_max_side = max(320, min(1280, int(params["detect_max_side"])))
            self.detector.max_side = self.config.detect_max_side
        if "target_fps" in params and params["target_fps"] is not None:
            self.config.target_fps = max(1.0, min(30.0, float(params["target_fps"])))
        if "confidence_threshold" in params and params["confidence_threshold"] is not None:
            self.config.confidence_threshold = max(0.1, min(0.95, float(params["confidence_threshold"])))
        if "enable_tracker" in params and params["enable_tracker"] is not None:
            self.config.enable_tracker = bool(params["enable_tracker"])
        if "tracker_ttl_sec" in params and params["tracker_ttl_sec"] is not None:
            self.config.tracker_ttl_sec = max(1.0, min(120.0, float(params["tracker_ttl_sec"])))
            self.tracker.ttl_sec = self.config.tracker_ttl_sec
        if "auto_learn_visual_index" in params and params["auto_learn_visual_index"] is not None:
            self.config.auto_learn_visual_index = bool(params["auto_learn_visual_index"])
            self.hybrid_engine.auto_learn = self.config.auto_learn_visual_index
        if "use_vlm_fallback" in params and params["use_vlm_fallback"] is not None:
            self.config.use_vlm_fallback = bool(params["use_vlm_fallback"])
            self.hybrid_engine.use_vlm_fallback = self.config.use_vlm_fallback
        if "save_debug_crops" in params and params["save_debug_crops"] is not None:
            self.config.save_debug_crops = bool(params["save_debug_crops"])
        if "overlay_jpeg_quality" in params and params["overlay_jpeg_quality"] is not None:
            self.config.overlay_jpeg_quality = max(40, min(95, int(params["overlay_jpeg_quality"])))
        vlm_changed = False
        for k in ("vlm_base_url", "vlm_model", "vlm_api_key", "vlm_timeout_sec"):
            if k in params and params[k] is not None:
                setattr(self.config, k, float(params[k]) if k == "vlm_timeout_sec" else str(params[k]))
                vlm_changed = True
        if vlm_changed:
            self.vlm_engine.configure(
                base_url=self.config.vlm_base_url,
                model=self.config.vlm_model,
                timeout_sec=self.config.vlm_timeout_sec,
                api_key=self.config.vlm_api_key,
            )

    def process_bgr(
        self,
        image: np.ndarray,
        source: str = "still",
        use_tracker: Optional[bool] = None,
        render_jpeg: bool = True,
        decode_ms: float = 0.0,
        update_latest: bool = True,
        store_crops: Optional[bool] = None,
        raw_jpeg_bytes: Optional[bytes] = None,  # 🤖 AI 追記 (2026-12-28): 自動情報採取用 原画像バイト列
    ) -> Tuple[Dict[str, Any], Optional[bytes]]:
        """Full synchronous detection + tracking + recognition + overlay pipeline on a BGR image."""
        t_start = time.perf_counter()
        H, W = image.shape[:2]
        frame_id = f"f_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
        is_still_source = source in ("still", "still_capture")

        with self._lock:
            model_id = self.config.active_model_id
            engine = self.active_engine
            eff_tracker = (self.config.enable_tracker if use_tracker is None else use_tracker) and (not is_still_source)
            eff_store_crops = self.config.save_debug_crops if store_crops is None else store_crops
            conf_thr = self.config.confidence_threshold
            jpg_q = self.config.overlay_jpeg_quality

            # 1. Detect cards
            # 🤖 AI 修正 (2026-12-29): ライブ時は520px高速検出、スチル/キーフレーム時は960px高精細検出で遠景カード6枚を確実に捕捉
            if is_still_source:
                det_side = max(self.config.detect_max_side, 960)
            else:
                det_side = min(self.config.detect_max_side, 520)
            detections, detect_ms = self.detector.detect(image, max_side=det_side)

            # 2. Fast ROI dHash + Tracker association BEFORE warping so stationary tracked cards skip warpPerspective!
            t_w0 = time.perf_counter()
            recognitions: List[Optional[CardRecognition]] = [None] * len(detections)
            warped_cards: List[Optional[WarpedCard]] = [None] * len(detections)
            tracked_cached = 0
            to_infer_idx: List[int] = []
            track_matches = None

            if eff_tracker and detections:
                quick_hashes: List[int] = []
                for d in detections:
                    bx, by, bw, bh = d.bbox
                    sub = image[max(0, by):min(H, by + bh), max(0, bx):min(W, bx + bw)]
                    quick_hashes.append(compute_dhash(sub))
                track_matches = self.tracker.match(
                    detections,
                    quick_hashes,
                    ttl_sec=self.config.tracker_ttl_sec,
                )
                for i, (tr, should_infer) in enumerate(track_matches):
                    if not should_infer and tr.card_no:
                        tracked_cached += 1
                        recognitions[i] = CardRecognition(
                            card_no=tr.card_no,
                            card_name=tr.card_name,
                            confidence=tr.confidence,
                            engine_id=tr.engine_used or model_id,
                            engine_short="TRK",
                            infer_ms=0.05,
                            raw_text=tr.raw_text,
                            needs_keyframe=False,
                            notes=f"tracker_cache(tid={tr.track_id},stable={tr.stable_frames})",
                        )
                    else:
                        to_infer_idx.append(i)
            else:
                to_infer_idx = list(range(len(detections)))

            # Only warp cards that actually need recognition (or debug crops)
            # 🤖 AI 修正 (2026-12-29): ライブ＋hybrid_v2時は低解像度高速ワープ(180x262)に固定し重OCR/スリーブトリムを回避
            live_fast_mode = (not is_still_source) and isinstance(engine, HybridScouterEngine)
            for i in to_infer_idx:
                warped_cards[i] = self.detector.warp_card(image, detections[i], force_low_res=live_fast_mode)
            warp_ms = (time.perf_counter() - t_w0) * 1000.0

            # 3. Recognize unresolved / newly appeared cards
            t_inf0 = time.perf_counter()
            if to_infer_idx:
                batch_in = [warped_cards[i] for i in to_infer_idx if warped_cards[i] is not None]
                if isinstance(engine, HybridScouterEngine):
                    batch_out = engine.recognize_batch(batch_in, is_still=is_still_source)
                else:
                    batch_out = engine.recognize_batch(batch_in)
                for i, rec in zip(to_infer_idx, batch_out):
                    if rec.card_no and rec.confidence < conf_thr:
                        rec.notes = f"filtered_low_conf({rec.confidence:.2f}<{conf_thr:.2f}); " + rec.notes
                        rec.card_no = None
                    recognitions[i] = rec
                    if track_matches is not None:
                        tr, _ = track_matches[i]
                        self.tracker.update_recognition(
                            tr,
                            card_no=rec.card_no,
                            card_name=rec.card_name,
                            confidence=rec.confidence,
                            engine_used=rec.engine_id,
                            raw_text=rec.raw_text,
                            needs_keyframe=rec.needs_keyframe,
                        )

            infer_total_ms = (time.perf_counter() - t_inf0) * 1000.0
            infer_per_card = (infer_total_ms / float(len(detections))) if detections else 0.0

        # Build structured card list + collect debug crops
        cards_out: List[Dict[str, Any]] = []
        card_thumbs: Dict[int, np.ndarray] = {}
        roi_thumbs: Dict[int, np.ndarray] = {}
        any_needs_kf = False
        recognized_count = 0

        for i, (det, wc, rec) in enumerate(zip(detections, warped_cards, recognitions)):
            assert rec is not None
            if rec.card_no:
                recognized_count += 1
            if rec.needs_keyframe:
                any_needs_kf = True
            tid = track_matches[i][0].track_id if track_matches is not None else None
            cards_out.append(
                {
                    "index": det.index,
                    "track_id": tid,
                    "card_no": rec.card_no,
                    "cardNo": rec.card_no or "UNK",  # 🤖 AI 追記 (2026-12-28): app.md 要件の出力項目 cardNo (識別不可なら UNK)
                    "card_name": rec.card_name,
                    "cardName": rec.card_name,  # 🤖 AI 追記 (2026-12-28): app.md 要件の出力項目 カード名
                    "confidence": round(rec.confidence, 3),
                    "engine": rec.engine_id,
                    "engine_short": rec.engine_short,
                    "infer_ms": round(rec.infer_ms, 2),
                    "raw_text": rec.raw_text,
                    "candidates": [[c[0], round(c[1], 3), c[2]] for c in rec.candidates[:5]],
                    "orientation_deg": rec.orientation_deg,
                    "was_sleeved": wc.was_sleeved if wc is not None else False,
                    "is_high_res": wc.is_high_res if wc is not None else (det.long_side_px >= 380.0),
                    "needs_keyframe": rec.needs_keyframe,
                    "notes": rec.notes,
                    "bbox": list(det.bbox),
                    "polygon": [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in det.box],
                    "center": [round(det.center[0], 1), round(det.center[1], 1)],
                    "size_px": [round(det.short_side_px, 1), round(det.long_side_px, 1)],
                    "det_score": det.det_score,
                    "cue": det.cue,
                    "card_crop_url": f"/api/v1/diag/frames/{frame_id}/card/{det.index}.jpg",
                    "roi_crop_url": f"/api/v1/diag/frames/{frame_id}/roi/{det.index}.jpg",
                }
            )
            if eff_store_crops:
                if wc is not None:
                    card_thumbs[det.index] = wc.image if rec.orientation_deg == 0 else wc.image_180
                if rec.roi_crop is not None:
                    roi_thumbs[det.index] = rec.roi_crop

        live_fps = self.diag.rolling_live_fps()
        hud_info = {
            "fps": live_fps,
            "detect_ms": detect_ms,
            "infer_ms_per_card": infer_per_card,
            "model_id": model_id,
            "mode": "STILL" if is_still_source else "LIVE",  # 🤖 AI 追記 (2026-12-28): 撮影モードをHUD表示
        }

        overlay_jpg: Optional[bytes] = None
        overlay_ms = 0.0
        if render_jpeg:
            ov_img, ov_draw_ms = render_overlay(image, cards_out, hud_info, max_output_side=1280)
            t_enc = time.perf_counter()
            ok, buf = cv2.imencode(".jpg", ov_img, [int(cv2.IMWRITE_JPEG_QUALITY), jpg_q])
            overlay_ms = ov_draw_ms + (time.perf_counter() - t_enc) * 1000.0
            if ok:
                overlay_jpg = buf.tobytes()

        total_ms = decode_ms + (time.perf_counter() - t_start) * 1000.0
        self._frame_counter += 1
        if source == "still" or (self._frame_counter % 10 == 1):
            mem_snap = self.memory_guard.sample(enforce=True)
        else:
            mem_snap = self.memory_guard.last_snapshot
        pacing = self.memory_guard.recommended_client_hints(base_fps=self.config.target_fps)
        pacing["request_keyframe"] = any_needs_kf

        trace = FrameTrace(
            frame_id=frame_id,
            ts=time.time(),
            source=source,
            model_id=model_id,
            image_size=[W, H],
            detected_count=len(cards_out),
            recognized_count=recognized_count,
            tracked_cached_count=tracked_cached,
            needs_keyframe=any_needs_kf,
            decode_ms=round(decode_ms, 2),
            detect_ms=round(detect_ms, 2),
            warp_ms=round(warp_ms, 2),
            infer_ms_total=round(infer_total_ms, 2),
            infer_ms_per_card=round(infer_per_card, 2),
            overlay_ms=round(overlay_ms, 2),
            total_ms=round(total_ms, 2),
            cards=cards_out,
        )
        self.diag.record_frame(trace, card_thumbs, roi_thumbs, store_crops=eff_store_crops)

        result = {
            "frame_id": frame_id,
            "ts": trace.ts,
            "source": source,
            "capture_mode": "still" if source == "still_capture" else self._capture_mode,  # 🤖 AI 追記 (2026-12-28)
            "model_id": model_id,
            "image_size": [W, H],
            "detected_count": len(cards_out),
            "recognized_count": recognized_count,
            "tracked_cached_count": tracked_cached,
            "needs_keyframe": any_needs_kf,
            "rolling_live_fps": self.diag.rolling_live_fps(),
            "timings_ms": {
                "decode": trace.decode_ms,
                "detect": trace.detect_ms,
                "warp": trace.warp_ms,
                "infer_total": trace.infer_ms_total,
                "infer_per_card": trace.infer_ms_per_card,
                "overlay": trace.overlay_ms,
                "total": trace.total_ms,
            },
            "cards": cards_out,
            "client_hints": pacing,
            "memory": {"rss_mb": mem_snap.rss_mb, "pressure": mem_snap.pressure},
            "overlay_url": "/api/v1/still/overlay.jpg" if source == "still_capture" else "/api/v1/latest/overlay.jpg",
        }

        # 🤖 AI 追記 (2026-12-28): LLMデバッグ自動情報採取用アーティファクトを直近キャッシュへ登録 & スチル未認識時は data/snapshots/ へ自動保存
        should_cache_artifacts = is_still_source or eff_store_crops or (source in ("ws_camera", "http_frame") and update_latest)
        if should_cache_artifacts and source != "video":
            raw_b = raw_jpeg_bytes
            if raw_b is None and is_still_source:
                ok_raw, buf_raw = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
                if ok_raw:
                    raw_b = buf_raw.tobytes()

            card_arts: Dict[int, Dict[str, bytes]] = {}
            # 🤖 AI 修正 (2026-12-29): ライブ毎フレームでの5枚x6カードJPEG再圧縮を廃止し、スチル/デバッグ採取時のみ詳細クロップ生成
            if is_still_source or eff_store_crops:
                for det, wc, rec in zip(detections, warped_cards, recognitions):
                    if wc is None:
                        continue
                    cdict: Dict[str, bytes] = {}
                    for key, im in (
                        ("card_0deg", wc.image),
                        ("card_180deg", wc.image_180),
                        ("roi_0deg", _extract_footer(wc.image)),
                        ("roi_180deg", _extract_footer(wc.image_180)),
                        ("title_0deg", JapaneseTitleExtractor.extract_title_crop(wc.image, rec.card_no if rec else None)),
                    ):
                        if im is not None and im.size > 0:
                            ok_c, buf_c = cv2.imencode(".jpg", im, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
                            if ok_c:
                                cdict[key] = buf_c.tobytes()
                    if cdict:
                        card_arts[det.index] = cdict

            self.diag.cache_frame_artifacts(
                frame_id=frame_id,
                raw_jpg=raw_b,
                overlay_jpg=overlay_jpg,
                card_artifacts=card_arts,
                analysis_log=result,
            )

            # スチル撮影/静止画認識時に 0枚検出 または UNK が1枚でもあれば data/snapshots/ へ自動採取
            if is_still_source and (len(cards_out) == 0 or recognized_count < len(cards_out)):
                snap = self.diag.save_snapshot(
                    trigger="still_unresolved",
                    frame_id=frame_id,
                    extra_meta={"config": self.config.to_public_dict()},
                )
                if snap is not None:
                    result["snapshot_id"] = snap["snapshot_id"]
                    result["snapshot_url"] = f"/api/v1/diag/snapshots/{snap['snapshot_id']}"

        if update_latest and overlay_jpg is not None:
            with self._latest_lock:
                self._latest_overlay_jpg = overlay_jpg
                self._latest_result = result
                if raw_jpeg_bytes is not None:
                    self._latest_raw_jpg = raw_jpeg_bytes
                self._latest_seq += 1
                if source == "still_capture":
                    self._capture_mode = "still"
                    self._still_overlay_jpg = overlay_jpg
                    self._still_result = result
                    self._still_seq += 1

        return result, overlay_jpg

    def process_image_bytes(
        self,
        data: bytes,
        source: str = "still",
        use_tracker: Optional[bool] = None,
        render_jpeg: bool = True,
        update_latest: bool = True,
        store_crops: Optional[bool] = None,
    ) -> Tuple[Dict[str, Any], Optional[bytes]]:
        t0 = time.perf_counter()
        arr = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Failed to decode image bytes.")
        decode_ms = (time.perf_counter() - t0) * 1000.0
        return self.process_bgr(
            img,
            source=source,
            use_tracker=use_tracker,
            render_jpeg=render_jpeg,
            decode_ms=decode_ms,
            update_latest=update_latest,
            store_crops=store_crops,
            raw_jpeg_bytes=data,  # 🤖 AI 追記 (2026-12-28): 原画像JPEGをそのまま自動採取キャッシュへ渡す
        )

    def get_latest(self) -> Tuple[Optional[Dict[str, Any]], Optional[bytes], int]:
        with self._latest_lock:
            return self._latest_result, self._latest_overlay_jpg, self._latest_seq

    # 🤖 AI 追記 (2026-12-28): 撮影モード (live / still) 管理およびスチル専用結果取得
    def get_latest_raw_jpeg(self) -> Optional[bytes]:
        with self._latest_lock:
            return self._latest_raw_jpg

    def set_capture_mode(self, mode: str) -> str:
        if mode not in ("live", "still"):
            raise ValueError(f"Invalid capture mode '{mode}'. Must be 'live' or 'still'.")
        with self._latest_lock:
            self._capture_mode = mode
        self.diag.record_event("mode_change", f"Capture mode switched to '{mode}'")
        return mode

    def get_capture_mode(self) -> str:
        with self._latest_lock:
            return self._capture_mode

    def get_still(self) -> Tuple[Optional[Dict[str, Any]], Optional[bytes], int]:
        with self._latest_lock:
            return self._still_result, self._still_overlay_jpg, self._still_seq

    def analyze_video_path(
        self,
        video_path: str,
        max_frames: int = 180,
        render_every: int = 5,
        reset_tracker: bool = True,
    ) -> Dict[str, Any]:
        """Run realistic live-stream simulation over a video file and return full FPS/accuracy metrics."""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Could not open video file: {video_path}")
        if reset_tracker:
            self.tracker.reset()

        t_wall0 = time.perf_counter()
        frame_idx = 0
        det_ms_list: List[float] = []
        inf_pc_list: List[float] = []
        tot_ms_list: List[float] = []
        det_counts: List[int] = []
        rec_counts: List[int] = []
        card_hits: Dict[str, int] = {}
        last_result: Optional[Dict[str, Any]] = None

        try:
            while frame_idx < max_frames:
                ret, frame = cap.read()
                if not ret:
                    break
                do_render = (frame_idx % max(1, render_every) == 0)
                res, _ = self.process_bgr(
                    frame,
                    source="video",
                    use_tracker=True,
                    render_jpeg=do_render,
                    update_latest=do_render,
                    store_crops=(frame_idx == 0),
                )
                last_result = res
                det_ms_list.append(res["timings_ms"]["detect"])
                if res["detected_count"] > 0:
                    inf_pc_list.append(res["timings_ms"]["infer_per_card"])
                tot_ms_list.append(res["timings_ms"]["total"])
                det_counts.append(res["detected_count"])
                rec_counts.append(res["recognized_count"])
                for c in res["cards"]:
                    if c.get("card_no"):
                        card_hits[c["card_no"]] = card_hits.get(c["card_no"], 0) + 1
                frame_idx += 1
        finally:
            cap.release()

        wall_sec = max(1e-6, time.perf_counter() - t_wall0)
        eff_fps = frame_idx / wall_sec
        return {
            "frames_processed": frame_idx,
            "wall_time_sec": round(wall_sec, 3),
            "achieved_fps": round(eff_fps, 2),
            "avg_detected_cards": round(sum(det_counts) / max(1, len(det_counts)), 2),
            "avg_recognized_cards": round(sum(rec_counts) / max(1, len(rec_counts)), 2),
            "detect_ms_avg": round(sum(det_ms_list) / max(1, len(det_ms_list)), 2),
            "infer_ms_per_card_avg": round(sum(inf_pc_list) / max(1, len(inf_pc_list)), 2),
            "total_ms_avg": round(sum(tot_ms_list) / max(1, len(tot_ms_list)), 2),
            "recognized_card_frequencies": dict(sorted(card_hits.items(), key=lambda kv: kv[1], reverse=True)),
            "last_frame": last_result,
        }
