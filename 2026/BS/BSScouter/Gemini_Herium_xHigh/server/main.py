from __future__ import annotations

import asyncio
import io
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Deque, Dict, Optional

import cv2
import numpy as np
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

from .catalog import CardCatalog
from .config import (
    BASE_DIR,
    POWER_PRESETS,
    RuntimeConfig,
    detect_lan_ips,
    ensure_dirs,
    ensure_self_signed_cert,
    load_or_create_tokens,
    load_raw_config,
)
from .pipeline import RecognitionPipeline
from .schemas import (
    BenchmarkRequest,
    CardCorrectionRequest,
    FeedbackRequest,
    FrameRecognitionResponse,
    ModelSwitchRequest,
)
from .telemetry import TelemetryStore

ensure_dirs()
RAW_CFG = load_raw_config()
Image.MAX_IMAGE_PIXELS = int(RAW_CFG["server"]["max_image_pixels"])

CONFIG = RuntimeConfig.from_raw(RAW_CFG)
TOKENS = load_or_create_tokens()
CATALOG = CardCatalog()
MEM_CFG = RAW_CFG["memory"]
TELEMETRY = TelemetryStore(
    rss_budget_mb=float(MEM_CFG["rss_budget_mb"]),
    max_events=int(MEM_CFG["max_events"]),
    max_metrics=int(MEM_CFG["max_metrics_samples"]),
    max_snapshots=int(MEM_CFG["max_snapshots"]),
    max_captures=int(MEM_CFG.get("max_captures", 20)),  # 🤖 自動採取上限
)
PIPELINE = RecognitionPipeline(CONFIG, CATALOG, TELEMETRY)
# 🤖 PC確認UIからのリモートスチル撮影要求フラグ（ライブ応答ヘッダ X-Request-Still: 1 でスマホへ通知）
_STILL_REQUESTED = False
_, _, CERT_SHA256 = ensure_self_signed_cert()
WEB_DIR = BASE_DIR / "web"

TELEMETRY.log_event(
    "server_init",
    f"BSCardScouter initialized (model={CONFIG.active_model}, power={CONFIG.power_mode}, catalog={len(CATALOG.by_no)})",
    data={"lan_ips": detect_lan_ips(), "http_port": RAW_CFG["server"]["http_port"], "https_port": RAW_CFG["server"]["https_port"]},
)

# Simple bounded per-IP sliding window rate limiter
_RATE_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)
_RATE_LIMIT_RPM = int(RAW_CFG["server"]["rate_limit_rpm"])

app = FastAPI(
    title="BSCardScouter Recognition Server",
    version="0.1.0",
    description="Battle Spirits Card Scouter: Detection, Tracking, Switchable Recognition, Overlay, and LLM Diagnostic API",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=RAW_CFG["server"]["cors_origins"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "X-API-Key", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = req_id
    client_ip = request.client.host if request.client else "unknown"

    # Rate limit API calls (protect against runaway camera loops or floods)
    if request.url.path.startswith("/api/"):
        now = time.time()
        # Bound IP dictionary size against memory exhaustion
        if len(_RATE_BUCKETS) > 512:
            _RATE_BUCKETS.clear()
        dq = _RATE_BUCKETS[client_ip]
        while dq and (now - dq[0]) > 60.0:
            dq.popleft()
        if len(dq) >= _RATE_LIMIT_RPM:
            return JSONResponse(
                status_code=429,
                content={"error": "rate_limit_exceeded", "request_id": req_id},
                headers={"Retry-After": "5", "X-Request-ID": req_id},
            )
        dq.append(now)

    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def _is_loopback(ip: str) -> bool:
    return ip in ("127.0.0.1", "::1", "localhost", "testclient")


def _extract_token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    x_key = request.headers.get("X-API-Key")
    if x_key:
        return x_key.strip()
    q_tok = request.query_params.get("token")
    if q_tok:
        return q_tok.strip()
    return None


def _require_role(*allowed_roles: str):
    async def _checker(request: Request) -> str:
        enforce = bool(RAW_CFG["security"]["enforce_auth"])
        if not enforce:
            return "admin"

        # Allow strict auth tests even from loopback via explicit header
        strict_header = request.headers.get("X-Strict-Auth", "").lower() == "true"
        client_ip = request.client.host if request.client else ""
        token = _extract_token(request)
        role = TOKENS.role_for(token)

        if role is not None:
            if role in allowed_roles or role == "admin":
                return role
            raise HTTPException(
                status_code=403,
                detail=f"Role '{role}' is not permitted for this endpoint. Required: {list(allowed_roles)}",
            )

        if not strict_header and _is_loopback(client_ip):
            if "viewer" in allowed_roles and RAW_CFG["security"].get("allow_localhost_viewer", True):
                return "viewer"
            if RAW_CFG["security"].get("allow_localhost_admin", True):
                return "admin"

        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide Bearer token or X-API-Key header.",
        )

    return _checker


def _decode_image_bytes(data: bytes) -> np.ndarray:
    max_bytes = int(RAW_CFG["server"]["max_upload_bytes"])
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"Image exceeds max upload size ({max_bytes} bytes)")
    if not data:
        raise HTTPException(status_code=400, detail="Empty upload payload")
    try:
        with Image.open(io.BytesIO(data)) as pil_img:
            pil_img = ImageOps.exif_transpose(pil_img)
            if pil_img.mode != "RGB":
                pil_img = pil_img.convert("RGB")
            rgb = np.array(pil_img, dtype=np.uint8)
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except Image.DecompressionBombError as exc:
        raise HTTPException(status_code=413, detail="Image pixel dimensions exceed safety cap") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image payload: {exc}") from exc


def _make_synthetic_6card_frame() -> np.ndarray:
    """Create a deterministic offline synthetic 6-card frame for API smoke benchmarking."""
    canvas = np.full((960, 720, 3), (82, 92, 85), dtype=np.uint8)
    colors = [(40, 95, 55), (50, 50, 65), (95, 70, 45), (140, 130, 155), (45, 85, 70), (140, 115, 70)]
    positions = [(40, 60), (380, 60), (40, 355), (380, 355), (40, 650), (380, 650)]
    for i, ((x, y), col) in enumerate(zip(positions, colors), start=1):
        cv2.rectangle(canvas, (x, y), (x + 290, y + 200), (22, 22, 22), -1)
        cv2.rectangle(canvas, (x + 12, y + 12), (x + 278, y + 188), col, -1)
        cv2.circle(canvas, (x + 36, y + 40), 20, (220, 210, 150), -1)
        cv2.putText(canvas, f"CARD {i}", (x + 70, y + 110), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (240, 240, 240), 2)
        cv2.putText(canvas, f"BS72-00{i}", (x + 120, y + 170), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return canvas


# ----------------- Public health & web UI routes -----------------

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "service": "BSCardScouter",
        "active_model": PIPELINE.registry.active_name,
        "power_mode": CONFIG.power_mode,
        "enrolled_cards": PIPELINE.registry.fast_feature.count(),
        "catalog_cards": len(CATALOG.by_no),
        "memory": TELEMETRY.memory_stats(),
        "tls_sha256": CERT_SHA256,
        "ports": {
            "http": RAW_CFG["server"]["http_port"],
            "https": RAW_CFG["server"]["https_port"],
        },
        "lan_ips": detect_lan_ips(),
    }


@app.get("/", include_in_schema=False)
async def ui_index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/camera", include_in_schema=False)
async def ui_camera():
    return FileResponse(WEB_DIR / "camera.html")


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


# ----------------- Recognition endpoints -----------------

@app.post("/api/recognize/image")
async def recognize_image(
    request: Request,
    file: UploadFile = File(...),
    include_overlay: bool = Query(default=True),
    format: str = Query(default="json", pattern="^(json|image)$"),
    force_ocr: bool = Query(default=False),
    role: str = Depends(_require_role("camera", "admin")),
):
    raw = await file.read()
    img_bgr = _decode_image_bytes(raw)
    client_ip = request.client.host if request.client else ""
    resp = await asyncio.to_thread(
        PIPELINE.process_frame,
        image_bgr=img_bgr,
        is_still=True,
        include_overlay_b64=(include_overlay or format == "image"),
        save_snapshot=True,
        force_ocr=force_ocr,
        client_ip=client_ip,
        from_camera=False,
        allow_skip=False,
        request_id=request.state.request_id,
    )
    if format == "image":
        _, ov_bytes = PIPELINE.get_latest()
        if not ov_bytes:
            raise HTTPException(status_code=500, detail="Overlay image generation failed")
        return Response(content=ov_bytes, media_type="image/jpeg")
    return resp


@app.post("/api/recognize/frame", response_model=FrameRecognitionResponse)
async def recognize_frame(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    include_overlay: bool = Query(default=False),
    allow_skip: bool = Query(default=True),
    from_camera: bool = Query(default=True),
    role: str = Depends(_require_role("camera", "admin")),
):
    global _STILL_REQUESTED
    raw = await file.read()
    img_bgr = _decode_image_bytes(raw)
    client_ip = request.client.host if request.client else ""
    res = await asyncio.to_thread(
        PIPELINE.process_frame,
        image_bgr=img_bgr,
        is_still=False,
        include_overlay_b64=include_overlay,
        save_snapshot=True,
        force_ocr=False,
        client_ip=client_ip,
        from_camera=from_camera,
        allow_skip=allow_skip,
        request_id=request.state.request_id,
    )
    # 🤖 リモートスチル要求があればスマホ側カメラへ応答ヘッダで通知（追加ポーリング不要・省電力）
    if _STILL_REQUESTED and from_camera:
        response.headers["X-Request-Still"] = "1"
        _STILL_REQUESTED = False
    return res


@app.post("/api/still/request")
async def request_remote_still(role: str = Depends(_require_role("viewer", "admin"))):
    """🤖 PC確認UIのスチルボタンから接続中カメラへ1回分の高解像度スチル撮影を指示."""
    global _STILL_REQUESTED
    _STILL_REQUESTED = True
    TELEMETRY.log_event("still_request", "Remote still capture requested from UI")
    return {"status": "requested", "still_requested": True}


@app.get("/api/still/status")
async def still_status(role: str = Depends(_require_role("viewer", "camera", "admin"))):
    return {"still_requested": _STILL_REQUESTED}


@app.get("/api/latest")
async def get_latest(role: str = Depends(_require_role("viewer", "camera", "admin"))):
    resp, ov = PIPELINE.get_latest()
    if resp is None:
        return {"has_frame": False, "result": None}
    return {
        "has_frame": True,
        "has_overlay": ov is not None,
        "overlay_url": "/api/latest/overlay.jpg" if ov is not None else None,
        "result": resp.model_dump(exclude={"overlay_image_b64"}),
    }


@app.get("/api/latest/overlay.jpg")
async def get_latest_overlay(role: str = Depends(_require_role("viewer", "camera", "admin"))):
    _, ov = PIPELINE.get_latest()
    if ov is None:
        raise HTTPException(status_code=404, detail="No frame processed yet")
    return Response(content=ov, media_type="image/jpeg")


# ----------------- Model & config management -----------------

@app.get("/api/config")
async def get_config(role: str = Depends(_require_role("viewer", "camera", "admin"))):
    return {
        "config": CONFIG.public_dict(),
        "models": PIPELINE.registry.list_models(),
        "power_presets": POWER_PRESETS,
        "enrolled_cards": PIPELINE.registry.fast_feature.enrolled_cards(),
        "catalog_count": len(CATALOG.by_no),
    }


@app.get("/api/models")
async def list_models(role: str = Depends(_require_role("viewer", "camera", "admin"))):
    return {
        "active_model": PIPELINE.registry.active_name,
        "models": PIPELINE.registry.list_models(),
    }


@app.post("/api/config/model")
async def switch_model(req: ModelSwitchRequest, role: str = Depends(_require_role("admin"))):
    try:
        PIPELINE.registry.switch(req.model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if req.power_mode is not None:
        CONFIG.apply_power_mode(req.power_mode)
    if req.vlm_endpoint is not None:
        CONFIG.vlm_endpoint = req.vlm_endpoint.strip()
    if req.vlm_model is not None:
        CONFIG.vlm_model = req.vlm_model.strip()
    if req.vlm_enabled is not None:
        CONFIG.vlm_enabled = req.vlm_enabled
    if req.auto_enroll is not None:
        CONFIG.auto_enroll = req.auto_enroll
    if req.frame_diff_threshold is not None:
        CONFIG.frame_diff_threshold = req.frame_diff_threshold

    PIPELINE.sync_settings()
    TELEMETRY.log_event(
        "model_switch",
        f"Switched active model to '{PIPELINE.registry.active_name}' (power={CONFIG.power_mode})",
        data=CONFIG.public_dict(),
    )
    return {
        "status": "updated",
        "config": CONFIG.public_dict(),
        "models": PIPELINE.registry.list_models(),
    }


@app.post("/api/cache/clear")
async def clear_cache(clear_enrolled: bool = Query(default=True), role: str = Depends(_require_role("admin"))):
    PIPELINE.reset_state(clear_enrolled=clear_enrolled)
    TELEMETRY.log_event("cache_clear", f"Cleared tracker state (clear_enrolled={clear_enrolled})")
    return {
        "status": "cleared",
        "enrolled_cards": PIPELINE.registry.fast_feature.count(),
    }


@app.post("/api/tracks/correct")
async def correct_track(req: CardCorrectionRequest, role: str = Depends(_require_role("admin"))):
    return PIPELINE.correct_card(
        track_id=req.track_id,
        card_no=req.card_no,
        card_name=req.card_name or "",
        enroll_feature=req.enroll_feature,
    )


@app.get("/api/catalog")
async def get_catalog(role: str = Depends(_require_role("viewer", "admin"))):
    return {
        "count": len(CATALOG.by_no),
        "cards": [
            {
                "card_no": e.card_no,
                "name": e.name,
                "card_type": e.card_type,
                "color": e.color,
                "cost": e.cost,
                "rarity": e.rarity,
            }
            for e in CATALOG.by_no.values()
        ],
    }


# ----------------- LLM-friendly Diagnostics API -----------------

@app.get("/api/diagnostics/summary")
async def diagnostics_summary(role: str = Depends(_require_role("viewer", "admin"))):
    return TELEMETRY.build_summary(
        active_model=PIPELINE.registry.active_name,
        power_mode=CONFIG.power_mode,
        target_fps=CONFIG.target_fps,
        target_infer_ms=CONFIG.target_infer_ms,
        models_status=PIPELINE.registry.list_models(),
        enrolled_count=PIPELINE.registry.fast_feature.count(),
    )


@app.get("/api/diagnostics/report", response_class=PlainTextResponse)
async def diagnostics_report(role: str = Depends(_require_role("viewer", "admin"))):
    summary = TELEMETRY.build_summary(
        active_model=PIPELINE.registry.active_name,
        power_mode=CONFIG.power_mode,
        target_fps=CONFIG.target_fps,
        target_infer_ms=CONFIG.target_infer_ms,
        models_status=PIPELINE.registry.list_models(),
        enrolled_count=PIPELINE.registry.fast_feature.count(),
    )
    return TELEMETRY.build_markdown_report(summary)


@app.get("/api/diagnostics/events")
async def diagnostics_events(
    limit: int = Query(default=50, ge=1, le=400),
    level: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None, alias="type"),
    role: str = Depends(_require_role("viewer", "admin")),
):
    with TELEMETRY._lock:
        rows = list(reversed(TELEMETRY.events))
    if level:
        rows = [r for r in rows if r["level"] == level]
    if event_type:
        rows = [r for r in rows if r["type"] == event_type]
    return {"count": len(rows[:limit]), "events": rows[:limit]}


@app.get("/api/diagnostics/snapshots")
async def diagnostics_snapshots(role: str = Depends(_require_role("viewer", "admin"))):
    items = TELEMETRY.list_snapshots()
    for it in items:
        it["image_url"] = f"/api/diagnostics/snapshots/{it['snapshot_id']}"
    return {"count": len(items), "snapshots": items}


@app.get("/api/diagnostics/snapshots/{snapshot_id}")
async def diagnostics_snapshot_image(snapshot_id: str, role: str = Depends(_require_role("viewer", "admin"))):
    item = TELEMETRY.get_snapshot(snapshot_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return Response(content=item.overlay_jpeg, media_type="image/jpeg")


@app.get("/api/diagnostics/crops/{track_id}")
async def diagnostics_crop(track_id: int, role: str = Depends(_require_role("viewer", "admin"))):
    jpeg = PIPELINE.get_track_crop(track_id)
    if jpeg is None:
        raise HTTPException(status_code=404, detail="Track crop not found")
    return Response(content=jpeg, media_type="image/jpeg")


@app.post("/api/diagnostics/benchmark")
async def diagnostics_benchmark(req: BenchmarkRequest, role: str = Depends(_require_role("admin"))):
    prev_model = PIPELINE.registry.active_name
    if req.model:
        try:
            PIPELINE.registry.switch(req.model)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if req.reset_cache:
        PIPELINE.reset_state(clear_enrolled=True)

    img = PIPELINE.get_latest_raw_frame() if req.source == "latest_frame" else _make_synthetic_6card_frame()
    if img is None:
        img = _make_synthetic_6card_frame()

    runs = []
    try:
        for i in range(req.repeats):
            r = PIPELINE.process_frame(
                image_bgr=img,
                is_still=False,
                include_overlay_b64=False,
                save_snapshot=False,
                allow_skip=False,
            )
            runs.append(
                {
                    "run": i + 1,
                    "detect_ms": r.detect_ms,
                    "infer_ms_per_card": r.infer_ms_per_card,
                    "total_ms": r.total_ms,
                    "card_count": r.card_count,
                }
            )
    finally:
        if req.model and prev_model != PIPELINE.registry.active_name:
            PIPELINE.registry.switch(prev_model)

    mean_det = float(np.mean([x["detect_ms"] for x in runs]))
    mean_inf = float(np.mean([x["infer_ms_per_card"] for x in runs]))
    mean_tot = float(np.mean([x["total_ms"] for x in runs]))
    return {
        "model": req.model or prev_model,
        "source": req.source,
        "repeats": req.repeats,
        "mean_detect_ms": round(mean_det, 2),
        "mean_infer_ms_per_card": round(mean_inf, 2),
        "mean_total_ms": round(mean_tot, 2),
        "est_fps": round(1000.0 / max(1.0, mean_tot), 2),
        "runs": runs,
    }


# 🤖 自動採取バンドル参照API（原画像/マスク/オーバーレイ/切出/番号ROI/解析ログ）
@app.get("/api/diagnostics/captures")
async def diagnostics_captures(
    limit: int = Query(default=30, ge=1, le=100),
    role: str = Depends(_require_role("viewer", "admin")),
):
    items = TELEMETRY.list_captures(limit=limit)
    for it in items:
        cid = it.get("capture_id", "")
        it["detail_url"] = f"/api/diagnostics/captures/{cid}"
        it["overlay_url"] = f"/api/diagnostics/captures/{cid}/files/overlay.jpg" if it.get("files", {}).get("overlay") else None
        it["original_url"] = f"/api/diagnostics/captures/{cid}/files/original.jpg" if it.get("files", {}).get("original") else None
    return {"count": len(items), "captures": items}


@app.get("/api/diagnostics/captures/{capture_id}")
async def diagnostics_capture_detail(capture_id: str, role: str = Depends(_require_role("viewer", "admin"))):
    meta = TELEMETRY.get_capture(capture_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Capture bundle not found")
    files = meta.get("files", {})
    base_url = f"/api/diagnostics/captures/{capture_id}/files"
    file_urls: Dict[str, Any] = {
        "original": f"{base_url}/{files['original']}" if files.get("original") else None,
        "overlay": f"{base_url}/{files['overlay']}" if files.get("overlay") else None,
        "masks": {Path(m).stem: f"{base_url}/{m}" for m in files.get("masks", [])},
        "cards": [
            {
                "index": c.get("index"),
                "crop": f"{base_url}/{c['crop']}" if c.get("crop") else None,
                "code_roi": f"{base_url}/{c['code_roi']}" if c.get("code_roi") else None,
                "title_roi": f"{base_url}/{c['title_roi']}" if c.get("title_roi") else None,
            }
            for c in files.get("cards", [])
        ],
    }
    return {**meta, "file_urls": file_urls}


@app.get("/api/diagnostics/captures/{capture_id}/files/{rel_path:path}")
async def diagnostics_capture_file(capture_id: str, rel_path: str, role: str = Depends(_require_role("viewer", "admin"))):
    fp = TELEMETRY.resolve_capture_file(capture_id, rel_path)
    if fp is None:
        raise HTTPException(status_code=404, detail="Capture file not found")
    media = "image/png" if fp.suffix.lower() == ".png" else "image/jpeg" if fp.suffix.lower() in (".jpg", ".jpeg") else "application/json"
    return FileResponse(fp, media_type=media)


@app.post("/api/diagnostics/feedback")
async def submit_feedback(req: FeedbackRequest, role: str = Depends(_require_role("admin", "viewer"))):
    latest, _ = PIPELINE.get_latest()
    capture_id: Optional[str] = None
    # 🤖 不合格(fail)判定時は原画像・マスク・オーバーレイ・切出/番号ROI・解析ログを自動保存
    if req.verdict == "fail":
        capture_id = PIPELINE.persist_capture(
            trigger="fail_verdict",
            extra_meta={
                "verdict": req.verdict,
                "comment": req.comment,
                "expected_cards": req.expected_cards,
                "source": req.source,
            },
        )
    record = {
        "verdict": req.verdict,
        "comment": req.comment,
        "expected_cards": req.expected_cards,
        "source": req.source,
        "mode": req.mode or (latest.mode if latest else None),  # 🤖 モード記録
        "snapshot_id": req.snapshot_id or (latest.snapshot_id if latest else None),
        "capture_id": capture_id,  # 🤖 自動採取バンドルIDをフィードバックへ紐付け
        "active_model": PIPELINE.registry.active_name,
        "power_mode": CONFIG.power_mode,
        "observed_cards": [c.card_no for c in latest.cards] if latest else [],
        "observed_names": [c.card_name for c in latest.cards] if latest else [],  # 🤖 カード名も記録
        "observed_fps": latest.estimated_fps if latest else 0.0,
    }
    saved = TELEMETRY.save_feedback(record)
    return {"status": "saved", "feedback": saved, "capture_id": capture_id}


@app.get("/api/diagnostics/feedback")
async def list_feedback(limit: int = Query(default=50, ge=1, le=200), role: str = Depends(_require_role("viewer", "admin"))):
    rows = TELEMETRY.list_feedback(limit=limit)
    return {"count": len(rows), "feedback": rows}


@app.get("/api/auth/info")
async def auth_info(request: Request, role: str = Depends(_require_role("admin"))):
    """Loopback/admin helper showing LAN URLs and camera token for easy mobile pairing."""
    ips = detect_lan_ips()
    lan_ip = next((ip for ip in ips if ip != "127.0.0.1"), "127.0.0.1")
    http_p = RAW_CFG["server"]["http_port"]
    https_p = RAW_CFG["server"]["https_port"]
    return {
        "role": role,
        "camera_token": TOKENS.camera,
        "viewer_token": TOKENS.viewer,
        "urls": {
            "ui_http": f"http://127.0.0.1:{http_p}/",
            "ui_https": f"https://{lan_ip}:{https_p}/",
            "camera_https": f"https://{lan_ip}:{https_p}/camera?token={TOKENS.camera}",
        },
        "tls_sha256": CERT_SHA256,
    }
