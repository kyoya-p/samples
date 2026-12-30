from __future__ import annotations

import base64
import datetime as dt
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .catalog import CardCatalog
from .config import RuntimeConfig
from .detector import CardDetector
from .overlay import render_overlay
from .recognizers.base import is_unknown_card_no  # 🤖 UNK判定統一
from .recognizers.registry import RecognizerRegistry
from .schemas import FrameRecognitionResponse, RecognizedCardOut
from .telemetry import TelemetryStore
from .tracker import CardTracker, FrameDiffer


def _encode_jpeg(img_bgr: np.ndarray, quality: int = 80, max_long: int = 0) -> bytes:
    out = img_bgr
    if max_long > 0:
        h, w = img_bgr.shape[:2]
        long_s = max(h, w)
        if long_s > max_long:
            s = max_long / float(long_s)
            out = cv2.resize(img_bgr, (int(round(w * s)), int(round(h * s))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return buf.tobytes() if ok else b""


def _encode_png(img_gray: np.ndarray) -> bytes:
    # 🤖 診断マスク画像（2値）のPNG可逆エンコード
    ok, buf = cv2.imencode(".png", img_gray)
    return buf.tobytes() if ok else b""


def _extract_card_rois_jpeg(crop_bgr: np.ndarray) -> Tuple[bytes, bytes, bytes]:
    """🤖 診断自動採取用: カード切出・右下カード番号ROI・タイトル帯ROIをJPEG化."""
    h, w = crop_bgr.shape[:2]
    crop_jpg = _encode_jpeg(crop_bgr, quality=84, max_long=800)
    code_roi = crop_bgr[int(h * 0.84) : int(h * 0.99), int(w * 0.40) : int(w * 0.99)]
    title_roi = crop_bgr[int(h * 0.44) : int(h * 0.72), int(w * 0.05) : int(w * 0.95)]
    code_jpg = _encode_jpeg(code_roi, quality=88) if code_roi.size else b""
    title_jpg = _encode_jpeg(title_roi, quality=88) if title_roi.size else b""
    return crop_jpg, code_jpg, title_jpg


class RecognitionPipeline:
    """Thread-safe end-to-end BS card detection, tracking, recognition, overlay, and telemetry pipeline."""

    def __init__(self, config: RuntimeConfig, catalog: CardCatalog, telemetry: TelemetryStore) -> None:
        self.config = config
        self.catalog = catalog
        self.telemetry = telemetry
        mem_cfg = config.raw["memory"]
        self.detector = CardDetector(
            working_max_dim=config.working_max_dim,
            max_crop_long=config.max_crop_long,
            max_cards=config.max_cards,
        )
        self.tracker = CardTracker(max_tracks=int(mem_cfg["max_tracks"]))
        self.differ = FrameDiffer()
        self.registry = RecognizerRegistry(
            config=config,
            catalog=catalog,
            max_enrolled_cards=int(mem_cfg["max_enrolled_cards"]),
        )
        self._lock = threading.Lock()
        self._frame_id = 0
        self._last_response: Optional[FrameRecognitionResponse] = None
        self._last_frame_bgr: Optional[np.ndarray] = None
        self._last_overlay_jpeg: Optional[bytes] = None
        self._last_debug_bundle: Optional[Dict[str, Any]] = None  # 🤖 直近フレームの自動採取用バンドル保持
        self._fps_ema: float = 0.0

    def sync_settings(self) -> None:
        with self._lock:
            self.detector.working_max_dim = self.config.working_max_dim
            self.detector.max_crop_long = self.config.max_crop_long
            self.detector.max_cards = self.config.max_cards
            self.registry.sync_config()

    def reset_state(self, clear_enrolled: bool = False) -> None:
        with self._lock:
            self.tracker.reset()
            self.differ.reset()
            if clear_enrolled:
                self.registry.fast_feature.clear()

    def get_latest(self) -> Tuple[Optional[FrameRecognitionResponse], Optional[bytes]]:
        with self._lock:
            return self._last_response, self._last_overlay_jpeg

    def get_latest_raw_frame(self) -> Optional[np.ndarray]:
        with self._lock:
            return None if self._last_frame_bgr is None else self._last_frame_bgr.copy()

    def get_track_crop(self, track_id: int) -> Optional[bytes]:
        with self._lock:
            tr = self.tracker.tracks.get(track_id)
            return tr.last_crop_jpeg if tr else None

    def correct_card(self, track_id: int, card_no: str, card_name: str = "", enroll_feature: bool = True) -> Dict[str, Any]:
        code_u = card_no.strip().upper()
        with self._lock:
            tr = self.tracker.tracks.get(track_id)
            entry = self.catalog.upsert_entry(code_u, card_name.strip())
            resolved_name = card_name.strip() or entry.name
            if tr is not None:
                tr.card_no = code_u
                tr.card_name = resolved_name
                tr.confidence = 1.0
                tr.method = "manual_correction"
                tr.match_source = "human_override"
                tr.manual_override = True
                tr.votes.clear()
                tr.votes.append((code_u, resolved_name, 1.0))
                if enroll_feature and tr.last_crop_jpeg:
                    arr = np.frombuffer(tr.last_crop_jpeg, dtype=np.uint8)
                    crop = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    if crop is not None:
                        self.registry.fast_feature.enroll(
                            card_no=code_u,
                            crop_bgr=crop,
                            card_name=resolved_name,
                            source="human_override",
                            confidence=1.0,
                        )
            self.telemetry.log_event(
                "manual_correction",
                f"Track #{track_id} corrected to {code_u} ({resolved_name})",
                data={"track_id": track_id, "card_no": code_u, "enrolled": enroll_feature},
            )
            return {
                "track_id": track_id,
                "found_track": tr is not None,
                "card_no": code_u,
                "card_name": resolved_name,
                "enrolled_cards": self.registry.fast_feature.count(),
            }

    def persist_capture(self, trigger: str, extra_meta: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """🤖 不合格判定時等に、保持中の直近原画像・マスク・オーバーレイ・ROI・解析ログをディスク保存する."""
        with self._lock:
            bundle = self._last_debug_bundle
            resp = self._last_response
            ov_jpeg = self._last_overlay_jpeg
        if bundle is None and resp is None:
            return None
        meta = dict((bundle or {}).get("meta", {}))
        if extra_meta:
            meta.update(extra_meta)
        meta.setdefault("card_count", resp.card_count if resp else 0)
        meta.setdefault("unk_count", sum(1 for c in (resp.cards if resp else []) if is_unknown_card_no(c.card_no)))
        return self.telemetry.save_capture_bundle(
            trigger=trigger,
            meta=meta,
            original_jpeg=(bundle or {}).get("original_jpeg"),
            overlay_jpeg=(bundle or {}).get("overlay_jpeg") or ov_jpeg,
            masks_png=(bundle or {}).get("masks_png"),
            card_artifacts=(bundle or {}).get("card_artifacts"),
        )

    def process_frame(
        self,
        image_bgr: np.ndarray,
        is_still: bool = False,
        include_overlay_b64: bool = False,
        save_snapshot: bool = True,
        force_ocr: bool = False,
        client_ip: str = "",
        from_camera: bool = False,
        allow_skip: bool = True,
        request_id: Optional[str] = None,
    ) -> FrameRecognitionResponse:
        t_start = time.perf_counter()
        req_id = request_id or uuid.uuid4().hex[:12]
        orig_h, orig_w = image_bgr.shape[:2]
        warnings: List[str] = []

        with self._lock:
            self._frame_id += 1
            fid = self._frame_id
            active_model = self.registry.active_name
            power_mode = self.config.power_mode
            mode = "still" if is_still else "live"  # 🤖 撮影モード明示
            diff_val = self.differ.diff(image_bgr) if not is_still else 999.0

            # Thermal / battery / CPU saving: skip full CV/OCR when scene is virtually static
            if (
                allow_skip
                and not is_still
                and not force_ocr
                and self._last_response is not None
                and self._last_response.active_model == active_model
                and diff_val < self.config.frame_diff_threshold
                and self._last_response.card_count > 0
                and all(not is_unknown_card_no(c.card_no) for c in self._last_response.cards)
            ):
                total_ms = (time.perf_counter() - t_start) * 1000.0
                self._fps_ema = self._update_fps(total_ms)
                resp = self._last_response.model_copy(
                    update={
                        "request_id": req_id,
                        "frame_id": fid,
                        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "mode": mode,
                        "skipped": True,
                        "frame_diff": round(diff_val, 3),
                        "detect_ms": 0.0,
                        "infer_ms_total": 0.0,
                        "infer_ms_per_card": 0.0,
                        "track_ms": 0.0,
                        "overlay_ms": 0.0,
                        "total_ms": round(total_ms, 2),
                        "estimated_fps": round(self._fps_ema, 2),
                        "overlay_image_b64": (
                            base64.b64encode(self._last_overlay_jpeg).decode("ascii")
                            if include_overlay_b64 and self._last_overlay_jpeg
                            else None
                        ),
                    }
                )
                self._last_response = resp
                self.telemetry.record_frame(
                    active_model=active_model,
                    power_mode=power_mode,
                    detect_ms=0.0,
                    infer_ms_per_card=0.0,
                    infer_ms_total=0.0,
                    total_ms=total_ms,
                    card_count=resp.card_count,
                    unknown_count=sum(1 for c in resp.cards if is_unknown_card_no(c.card_no)),
                    skipped=True,
                    client_ip=client_ip,
                    from_camera=from_camera,
                )
                return resp

            # 1. Card Detection (full mode + debug masks on stills; fast mode on live video frames)
            # 🤖 スチル時のみマスク・候補詳細を採取（ライブFPSへの悪影響を回避）
            detections, detect_ms, det_debug = self.detector.detect_with_debug(
                image_bgr,
                fast_mode=not is_still,
                collect_debug=is_still,
            )
            self.differ.commit(image_bgr)

            # 2. Temporal Tracking
            t_tr0 = time.perf_counter()
            assigned = self.tracker.update(detections, fid, orig_w, orig_h, is_still=is_still)
            track_ms = (time.perf_counter() - t_tr0) * 1000.0

            # 3. Recognition per card
            recognizer = self.registry.active
            infer_total_ms = 0.0
            inferred_cards = 0
            out_cards: List[RecognizedCardOut] = []
            card_artifacts: List[Dict[str, Any]] = []

            for idx, (tr, det, needs_infer) in enumerate(assigned, start=1):
                # Store compact crop thumbnail for UI & LLM diagnostic endpoint
                if is_still or tr.last_crop_jpeg is None or needs_infer:
                    tr.last_crop_jpeg = _encode_jpeg(det.crop_bgr, quality=78, max_long=420)

                if needs_infer or force_ocr:
                    ctx = {
                        "is_still": is_still,
                        "force_ocr": force_ocr,
                        "allow_deep_fallback": is_still or force_ocr,
                        "track_id": tr.track_id,
                    }
                    rres = recognizer.recognize(det.crop_bgr, ctx)
                    tr.record_vote(rres)
                    tr.last_infer_frame = fid
                    infer_total_ms += rres.infer_ms
                    inferred_cards += 1
                    if "error" in rres.metadata and rres.metadata["error"]:
                        warnings.append(f"#{idx}: {rres.metadata['error']}")
                else:
                    # Reused stable track result (0ms extra inference)
                    pass

                # 🤖 スチル時は各カードの切出/番号ROI/タイトルROIを自動採取用にエンコード
                if is_still:
                    crop_j, code_j, title_j = _extract_card_rois_jpeg(det.crop_bgr)
                    card_artifacts.append(
                        {
                            "index": idx,
                            "crop_jpeg": crop_j,
                            "code_roi_jpeg": code_j,
                            "title_roi_jpeg": title_j,
                        }
                    )

                out_cards.append(
                    RecognizedCardOut(
                        index=idx,
                        track_id=tr.track_id,
                        bbox=[int(v) for v in tr.bbox],
                        quad=[[round(float(p[0]), 1), round(float(p[1]), 1)] for p in tr.quad],
                        detect_score=round(float(tr.detect_score), 3),
                        card_no=tr.card_no,
                        card_name=tr.card_name,
                        confidence=round(float(tr.confidence), 3),
                        method=tr.method if needs_infer or force_ocr else "track_cache",
                        match_source=tr.match_source,
                        infer_ms=round(float(tr.last_infer_ms if (needs_infer or force_ocr) else 0.0), 2),
                        ocr_raw=tr.ocr_raw,
                        rotation_deg=int(tr.rotation_deg),
                        stable_votes=tr.stable_vote_count(),
                        crop_url=f"/api/diagnostics/crops/{tr.track_id}",
                        candidates=tr.last_candidates,  # 🤖 解析ログ候補
                        reason=tr.last_reason,  # 🤖 判定理由
                    )
                )

            infer_per_card = (infer_total_ms / inferred_cards) if inferred_cards > 0 else 0.0
            core_ms = detect_ms + track_ms + infer_total_ms

            # 4. Overlay rendering (skip heavy PIL drawing on live frames unless requested/needed)
            overlay_ms = 0.0
            overlay_jpeg: Optional[bytes] = None
            need_overlay_bytes = include_overlay_b64 or is_still or save_snapshot
            if need_overlay_bytes:
                fps_est_pre = 1000.0 / max(1.0, core_ms)
                ov_bgr, overlay_ms = render_overlay(
                    image_bgr=image_bgr,
                    cards=out_cards,
                    fps=fps_est_pre,
                    active_model=active_model,
                    detect_ms=detect_ms,
                    infer_ms_per_card=infer_per_card,
                    max_output_long=1440 if is_still else 960,
                    mode=mode,  # 🤖 オーバーレイHUDへ撮影モード表示
                )
                overlay_jpeg = _encode_jpeg(ov_bgr, quality=82 if is_still else 74)
                self._last_overlay_jpeg = overlay_jpeg

            total_ms = (time.perf_counter() - t_start) * 1000.0
            # Report core pipeline FPS (excluding optional JPEG encoding) when overlay wasn't explicitly requested
            fps_basis = core_ms if not include_overlay_b64 else total_ms
            self._fps_ema = self._update_fps(fps_basis)

            # Save bounded raw frame for benchmark/diagnostics
            if is_still or self._last_frame_bgr is None or (fid % 5 == 0):
                # Downscale cached raw frame for low-memory footprint
                h0, w0 = image_bgr.shape[:2]
                if max(h0, w0) > 1600:
                    s0 = 1600.0 / float(max(h0, w0))
                    self._last_frame_bgr = cv2.resize(image_bgr, (int(w0 * s0), int(h0 * s0)), interpolation=cv2.INTER_AREA)
                else:
                    self._last_frame_bgr = image_bgr.copy()

            unknown_count = sum(1 for c in out_cards if is_unknown_card_no(c.card_no))

            # 🤖 直近フレームの診断バンドルをメモリ保持（fail判定時・未認識スチル時の即時自動採取用）
            capture_id: Optional[str] = None
            if is_still or self._last_debug_bundle is None or unknown_count > 0 or (fid % 15 == 1):
                orig_jpg = _encode_jpeg(image_bgr, quality=82, max_long=1440)
                masks_png: Dict[str, bytes] = {}
                if det_debug and "masks" in det_debug:
                    masks_png = {k: _encode_png(v) for k, v in det_debug["masks"].items()}
                # ライブ時の簡易採取では必要時にcropを確保
                if not is_still and not card_artifacts:
                    for idx, (tr, det, _) in enumerate(assigned, start=1):
                        crop_j, code_j, title_j = _extract_card_rois_jpeg(det.crop_bgr)
                        card_artifacts.append(
                            {
                                "index": idx,
                                "crop_jpeg": crop_j,
                                "code_roi_jpeg": code_j,
                                "title_roi_jpeg": title_j,
                            }
                        )
                bundle_meta = {
                    "frame_id": fid,
                    "mode": mode,
                    "active_model": active_model,
                    "power_mode": power_mode,
                    "image_size": [orig_w, orig_h],
                    "detect_ms": round(detect_ms, 2),
                    "infer_ms_per_card": round(infer_per_card, 2),
                    "total_ms": round(total_ms, 2),
                    "card_count": len(out_cards),
                    "unk_count": unknown_count,
                    "detector": {k: v for k, v in det_debug.items() if k != "masks"} if det_debug else {},
                    "cards": [c.model_dump() for c in out_cards],
                    "warnings": warnings[:5],
                }
                self._last_debug_bundle = {
                    "meta": bundle_meta,
                    "original_jpeg": orig_jpg,
                    "overlay_jpeg": overlay_jpeg,
                    "masks_png": masks_png,
                    "card_artifacts": card_artifacts,
                }
                # 🤖 未認識スチル（検出0枚 または UNK を1枚以上含む）を自動保存
                if save_snapshot and is_still and (len(out_cards) == 0 or unknown_count > 0):
                    capture_id = self.telemetry.save_capture_bundle(
                        trigger="unrecognized_still",
                        meta=bundle_meta,
                        original_jpeg=orig_jpg,
                        overlay_jpeg=overlay_jpeg,
                        masks_png=masks_png,
                        card_artifacts=card_artifacts,
                    )

            snapshot_id: Optional[str] = None
            if save_snapshot and overlay_jpeg is not None and (is_still or unknown_count > 0 or fid % 15 == 1):
                snapshot_id = self.telemetry.add_snapshot(
                    active_model=active_model,
                    detect_ms=detect_ms,
                    infer_ms_per_card=infer_per_card,
                    total_ms=total_ms,
                    cards=[c.model_dump() for c in out_cards],
                    overlay_jpeg=overlay_jpeg,
                )

            resp = FrameRecognitionResponse(
                request_id=req_id,
                frame_id=fid,
                timestamp=dt.datetime.now(dt.timezone.utc).isoformat(),
                image_width=orig_w,
                image_height=orig_h,
                active_model=active_model,
                power_mode=power_mode,
                mode=mode,  # 🤖 撮影モード
                skipped=False,
                frame_diff=round(diff_val, 3),
                detect_ms=round(detect_ms, 2),
                infer_ms_total=round(infer_total_ms, 2),
                infer_ms_per_card=round(infer_per_card, 2),
                track_ms=round(track_ms, 2),
                overlay_ms=round(overlay_ms, 2),
                total_ms=round(total_ms, 2),
                estimated_fps=round(self._fps_ema, 2),
                card_count=len(out_cards),
                cards=out_cards,
                overlay_image_b64=(
                    base64.b64encode(overlay_jpeg).decode("ascii")
                    if include_overlay_b64 and overlay_jpeg is not None
                    else None
                ),
                snapshot_id=snapshot_id,
                capture_id=capture_id,  # 🤖 未認識スチル自動採取ID
                warnings=warnings[:5],
            )
            self._last_response = resp

        self.telemetry.record_frame(
            active_model=active_model,
            power_mode=power_mode,
            detect_ms=detect_ms,
            infer_ms_per_card=infer_per_card,
            infer_ms_total=infer_total_ms,
            total_ms=core_ms,
            card_count=len(out_cards),
            unknown_count=unknown_count,
            skipped=False,
            client_ip=client_ip,
            from_camera=from_camera,
        )
        return resp

    def _update_fps(self, frame_ms: float) -> float:
        inst = 1000.0 / max(1.0, frame_ms)
        if self._fps_ema <= 0.0:
            return inst
        return 0.35 * inst + 0.65 * self._fps_ema
