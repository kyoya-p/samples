"""BSCardScouter FastAPI HTTP/HTTPS Server (HTTP 8104 / HTTPS 8504)."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import socket
import tempfile
import time
import uuid  # 🤖 AI 追記 (2026-12-28): スチル撮影リモートシャッター要求ID生成用
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import uvicorn
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse  # 🤖 AI 追記 (2026-12-28): スナップショットファイル配信用 FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import (
    AUTH_MODE,
    CERTS_DIR,
    HTTP_HOST,
    HTTP_PORT,
    HTTPS_PORT,
    MAX_UPLOAD_BYTES,
    WEB_DIR,
    load_or_create_tokens,
)
from .diagnostics import DiagnosticsStore
from .memory_guard import MemoryGuard
from .pipeline import ScouterPipeline
from .security import (
    AuthContext,
    SecurityHeadersMiddleware,
    TokenAuthenticator,
    TokenBucketRateLimiter,
    validate_image_bytes,
)
from .storage import ScouterStorage


# --- Pydantic Request Schemas ---

class ModelSelectRequest(BaseModel):
    model_id: str
    params: Optional[Dict[str, Any]] = None


class ConfigPatchRequest(BaseModel):
    detect_max_side: Optional[int] = Field(default=None, ge=320, le=1280)
    target_fps: Optional[float] = Field(default=None, ge=1.0, le=30.0)
    confidence_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    enable_tracker: Optional[bool] = None
    tracker_ttl_sec: Optional[float] = Field(default=None, ge=1.0, le=120.0)
    auto_learn_visual_index: Optional[bool] = None
    use_vlm_fallback: Optional[bool] = None
    save_debug_crops: Optional[bool] = None
    overlay_jpeg_quality: Optional[int] = Field(default=None, ge=40, le=95)
    vlm_base_url: Optional[str] = None
    vlm_model: Optional[str] = None
    vlm_api_key: Optional[str] = None
    vlm_timeout_sec: Optional[float] = Field(default=None, ge=1.0, le=60.0)


class ClientTelemetryRequest(BaseModel):
    device_id: str = "android-camera-1"
    platform: str = "android"
    battery_pct: Optional[float] = None
    is_charging: Optional[bool] = None
    temperature_c: Optional[float] = None
    thermal_status: Optional[str] = None  # NONE | LIGHT | MODERATE | SEVERE | CRITICAL
    camera_fps: Optional[float] = None
    dropped_frames: Optional[int] = None
    resolution: Optional[str] = None
    rtt_ms: Optional[float] = None
    motion_skipped_frames: Optional[int] = None
    notes: Optional[str] = None


class HumanJudgmentRequest(BaseModel):
    verdict: str = Field(..., pattern="^(pass|fail)$")
    comment: str = Field(default="", max_length=2000)
    frame_id: Optional[str] = None
    expected_cards: Optional[List[str]] = None
    reviewer: str = Field(default="human", max_length=80)


# 🤖 AI 追記 (2026-12-28): 撮影モード切替 & 手動スナップショット採取スキーマ
class CaptureModeRequest(BaseModel):
    mode: str = Field(..., pattern="^(live|still)$")


class SnapshotCaptureRequest(BaseModel):
    frame_id: Optional[str] = None
    trigger: str = Field(default="manual", max_length=32)
    note: str = Field(default="", max_length=500)


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def create_app(
    storage: Optional[ScouterStorage] = None,
    auth_mode: Optional[str] = None,
    tokens: Optional[Dict[str, str]] = None,
    snapshots_dir: Optional[Path] = None,  # 🤖 AI 追記 (2026-12-28): テスト分離用 snapshots_dir
) -> FastAPI:
    tokens_map = tokens or load_or_create_tokens()
    eff_auth_mode = auth_mode or AUTH_MODE
    authenticator = TokenAuthenticator(tokens_map, auth_mode=eff_auth_mode)
    rate_limiter = TokenBucketRateLimiter()

    sc_storage = storage or ScouterStorage()
    mem_guard = MemoryGuard()
    diag_store = DiagnosticsStore(snapshots_dir=snapshots_dir)
    pipeline = ScouterPipeline(storage=sc_storage, memory_guard=mem_guard, diag=diag_store)

    viewer_sockets: Set[WebSocket] = set()
    # 🤖 AI 追記 (2026-12-28): 接続中カメラWS管理 & PC側からのリモートスチルシャッター待機マップ
    camera_sockets: Set[WebSocket] = set()
    pending_still_waiters: Dict[str, asyncio.Future] = {}

    async def broadcast_viewer_event(event_type: str, data: Any) -> None:
        if not viewer_sockets:
            return
        msg = json.dumps({"type": event_type, "data": data}, ensure_ascii=False)
        dead: List[WebSocket] = []
        for ws in list(viewer_sockets):
            try:
                await asyncio.wait_for(ws.send_text(msg), timeout=0.5)
            except Exception:
                dead.append(ws)
        for ws in dead:
            viewer_sockets.discard(ws)

    async def broadcast_viewer_result(result: Dict[str, Any]) -> None:
        await broadcast_viewer_event("frame_result", result)

    async def broadcast_camera_command(payload: Dict[str, Any]) -> int:
        if not camera_sockets:
            return 0
        msg = json.dumps(payload, ensure_ascii=False)
        dead: List[WebSocket] = []
        sent = 0
        for ws in list(camera_sockets):
            try:
                await asyncio.wait_for(ws.send_text(msg), timeout=0.5)
                sent += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            camera_sockets.discard(ws)
        return sent

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        diag_store.record_event(
            "startup",
            f"BSCardScouter v{__version__} started (model={pipeline.config.active_model_id}, auth={eff_auth_mode})",
            {"http_port": HTTP_PORT, "https_port": HTTPS_PORT},
        )
        yield
        diag_store.record_event("shutdown", "BSCardScouter shutting down")

    app = FastAPI(
        title="BSCardScouter",
        version=__version__,
        description="Battle Spirits Card Detection & Recognition Server with Fixed-Point Camera App, Overlay UI, Switchable Models, and LLM Diagnostics",
        lifespan=lifespan,
    )
    app.add_middleware(SecurityHeadersMiddleware, limiter=rate_limiter)

    # Expose internals on app.state for tests and introspection
    app.state.pipeline = pipeline
    app.state.diag = diag_store
    app.state.storage = sc_storage
    app.state.memory_guard = mem_guard
    app.state.authenticator = authenticator
    app.state.tokens = tokens_map

    # Role dependencies
    def require_viewer(request: Request) -> AuthContext:
        return authenticator.verify_http(request, "viewer")

    def require_camera(request: Request) -> AuthContext:
        return authenticator.verify_http(request, "camera")

    def require_admin(request: Request) -> AuthContext:
        return authenticator.verify_http(request, "admin")

    # 🤖 AI 追記 (2026-12-28): スマホカメラページ(cameraロール)からもスチルオーバーレイ画像を表示できるよう許可
    def require_camera_or_viewer(request: Request) -> AuthContext:
        try:
            return authenticator.verify_http(request, "viewer")
        except HTTPException:
            return authenticator.verify_http(request, "camera")

    # Static offline assets (zero CDN)
    assets_dir = WEB_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    # --- Web UI Pages ---

    @app.get("/", response_class=HTMLResponse)
    async def index_page() -> HTMLResponse:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(content=html)

    @app.get("/camera", response_class=HTMLResponse)
    async def camera_page() -> HTMLResponse:
        html = (WEB_DIR / "camera.html").read_text(encoding="utf-8")
        return HTMLResponse(content=html)

    # --- Public Health & Localhost Bootstrap ---

    @app.get("/health")
    async def health() -> Dict[str, Any]:
        mem = mem_guard.sample(enforce=False)
        return {
            "status": "ok",
            "version": __version__,
            "active_model": pipeline.config.active_model_id,
            "auth_mode": eff_auth_mode,
            "rss_mb": mem.rss_mb,
            "pressure": mem.pressure,
            "rolling_live_fps": diag_store.rolling_live_fps(),
        }

    @app.get("/api/v1/auth/local-bootstrap")
    async def local_bootstrap(request: Request) -> Dict[str, Any]:
        """
        Loopback-only convenience endpoint so a developer opening http://127.0.0.1:8104
        gets role tokens & smartphone pairing URL automatically. Blocked from non-loopback IPs.
        """
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(status_code=403, detail="Local bootstrap is only allowed from loopback (127.0.0.1).")
        lan_ip = _get_lan_ip()
        has_tls = (CERTS_DIR / "server.crt").exists() and (CERTS_DIR / "server.key").exists()
        cam_scheme = "https" if has_tls else "http"
        cam_port = HTTPS_PORT if has_tls else HTTP_PORT
        return {
            "auth_mode": eff_auth_mode,
            "tokens": tokens_map,
            "lan_ip": lan_ip,
            "http_port": HTTP_PORT,
            "https_port": HTTPS_PORT,
            "https_enabled": has_tls,
            "camera_pairing_url": f"{cam_scheme}://{lan_ip}:{cam_port}/camera?token={tokens_map['camera']}",
            "camera_pairing_qr_url": "/api/v1/pairing/qr.png",
        }

    # 🤖 AI 追記 (2026-12-29): スマホカメラ接続URLのQRコードPNG生成API (admin権限・完全オフライン生成)
    @app.get("/api/v1/pairing/qr.png")
    async def pairing_qr_png(_ctx: AuthContext = Depends(require_admin)) -> Response:
        import cv2
        lan_ip = _get_lan_ip()
        has_tls = (CERTS_DIR / "server.crt").exists() and (CERTS_DIR / "server.key").exists()
        cam_scheme = "https" if has_tls else "http"
        cam_port = HTTPS_PORT if has_tls else HTTP_PORT
        url = f"{cam_scheme}://{lan_ip}:{cam_port}/camera?token={tokens_map['camera']}"
        m = cv2.QRCodeEncoder_create().encode(url)
        m = cv2.copyMakeBorder(m, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
        m = cv2.resize(m, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST)
        ok, buf = cv2.imencode(".png", m)
        if not ok:
            raise HTTPException(status_code=500, detail="Failed to encode QR PNG.")
        return Response(content=buf.tobytes(), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/auth/whoami")
    async def whoami(ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        return {"role": ctx.role, "via": ctx.via, "client_ip": ctx.client_ip}

    # --- Models & Configuration ---

    @app.get("/api/v1/models")
    async def get_models(_ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        return {
            "active_model_id": pipeline.config.active_model_id,
            "config": pipeline.config.to_public_dict(),
            "models": pipeline.list_models(),
        }

    @app.post("/api/v1/models/select")
    async def select_model(req: ModelSelectRequest, _ctx: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
        try:
            return pipeline.select_model(req.model_id, req.params)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.patch("/api/v1/config")
    async def patch_config(req: ConfigPatchRequest, _ctx: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
        patch = {k: v for k, v in req.model_dump().items() if v is not None}
        return {"config": pipeline.update_config(patch)}

    # --- Visual Reference Index ---

    @app.get("/api/v1/index")
    async def list_visual_index(_ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        entries = pipeline.visual_engine.list_entries()
        return {"count": len(entries), "entries": entries}

    @app.delete("/api/v1/index")
    async def clear_visual_index(_ctx: AuthContext = Depends(require_admin)) -> Dict[str, Any]:
        removed = pipeline.visual_engine.clear()
        pipeline.tracker.reset()
        diag_store.record_event("index_cleared", f"Cleared {removed} visual reference entries")
        return {"cleared": removed}

    # --- Recognition APIs (Still / Single Frame / Video Upload) ---

    @app.post("/api/v1/recognize")
    async def recognize_still(
        file: UploadFile = File(...),
        include_overlay_base64: bool = Query(default=True),
        _ctx: AuthContext = Depends(require_viewer),
    ) -> Dict[str, Any]:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        validate_image_bytes(data)
        try:
            result, ov_jpg = await asyncio.to_thread(
                pipeline.process_image_bytes,
                data,
                "still",
                False,
                True,
                True,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        await broadcast_viewer_result(result)
        if include_overlay_base64 and ov_jpg is not None:
            result = dict(result)
            result["overlay_jpeg_base64"] = base64.b64encode(ov_jpg).decode("ascii")
        return result

    @app.post("/api/v1/frames")
    async def ingest_http_frame(
        request: Request,
        file: Optional[UploadFile] = File(default=None),
        is_keyframe: bool = Query(default=False),
        _ctx: AuthContext = Depends(require_camera),
    ) -> Dict[str, Any]:
        """HTTP frame upload endpoint for camera clients (raw JPEG body or multipart file)."""
        if file is not None:
            data = await file.read(MAX_UPLOAD_BYTES + 1)
        else:
            data = await request.body()
        validate_image_bytes(data)

        source = "still" if is_keyframe else "http_frame"
        use_trk = not is_keyframe
        try:
            result, _ = await asyncio.to_thread(
                pipeline.process_image_bytes,
                data,
                source,
                use_trk,
                True,
                True,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        await broadcast_viewer_result(result)
        return result

    @app.post("/api/v1/video/analyze")
    async def analyze_video_upload(
        file: UploadFile = File(...),
        max_frames: int = Query(default=180, ge=1, le=600),
        _ctx: AuthContext = Depends(require_viewer),
    ) -> Dict[str, Any]:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if not data or len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Video missing or exceeds upload limit.")
        suffix = Path(file.filename or "clip.mp4").suffix or ".mp4"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        try:
            summary = await asyncio.to_thread(pipeline.analyze_video_path, tmp_path, max_frames, 4, True)
            if summary.get("last_frame"):
                await broadcast_viewer_result(summary["last_frame"])
            return summary
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    # --- Live Overlay Output (Latest JPEG + MJPEG Stream + WebSockets) ---

    @app.get("/api/v1/latest/result")
    async def latest_result(_ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        res, _jpg, seq = pipeline.get_latest()
        if res is None:
            return {"seq": 0, "result": None}
        return {"seq": seq, "result": res}

    @app.get("/api/v1/latest/overlay.jpg")
    async def latest_overlay_jpg(_ctx: AuthContext = Depends(require_viewer)) -> Response:
        _res, jpg, _seq = pipeline.get_latest()
        if jpg is None:
            raise HTTPException(status_code=404, detail="No frame processed yet.")
        return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    # 🤖 AI 追記 (2026-12-28): 撮影モード (ライブ / スチル) 切替・スチル撮影トリガ・スチル結果取得API
    @app.get("/api/v1/capture/mode")
    async def get_capture_mode(_ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        still_res, still_jpg, still_seq = pipeline.get_still()
        return {
            "mode": pipeline.get_capture_mode(),
            "camera_connected_count": len(camera_sockets),
            "still_seq": still_seq,
            "has_still": still_jpg is not None,
            "still_result": still_res,
        }

    @app.post("/api/v1/capture/mode")
    async def set_capture_mode(req: CaptureModeRequest, _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        mode = pipeline.set_capture_mode(req.mode)
        still_res, _sjpg, _sseq = pipeline.get_still()
        await broadcast_viewer_event("mode_changed", {"mode": mode, "still_result": still_res if mode == "still" else None})
        await broadcast_camera_command({"type": "mode_changed", "mode": mode})
        return {"mode": mode, "camera_connected_count": len(camera_sockets)}

    @app.get("/api/v1/still/result")
    async def get_still_result(_ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        res, _jpg, seq = pipeline.get_still()
        return {"seq": seq, "mode": pipeline.get_capture_mode(), "result": res}

    @app.get("/api/v1/still/overlay.jpg")
    async def get_still_overlay_jpg(_ctx: AuthContext = Depends(require_camera_or_viewer)) -> Response:
        _res, jpg, _seq = pipeline.get_still()
        if jpg is None:
            raise HTTPException(status_code=404, detail="No still capture processed yet.")
        return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.post("/api/v1/capture/still")
    async def trigger_still_capture(
        file: Optional[UploadFile] = File(default=None),
        include_overlay_base64: bool = Query(default=True),
        timeout_sec: float = Query(default=6.0, ge=1.0, le=20.0),
        _ctx: AuthContext = Depends(require_viewer),
    ) -> Dict[str, Any]:
        """
        スチルボタン押下時の撮影・認識API:
        1. ファイルが渡された場合はその高解像度画像をスチル認識
        2. ファイル未指定かつスマホカメラWS接続中なら、カメラへ高解像度シャッター指示 (ImageCapture.takePhoto等) を送信して結果を待機
        3. カメラ未接続時は直近フレームの原画像をスチル再認識
        """
        if file is not None:
            data = await file.read(MAX_UPLOAD_BYTES + 1)
            validate_image_bytes(data)
            result, ov_jpg = await asyncio.to_thread(
                pipeline.process_image_bytes,
                data,
                "still_capture",
                False,
                True,
                True,
                True,
            )
            await broadcast_viewer_event("still_result", result)
            out = dict(result)
            if include_overlay_base64 and ov_jpg is not None:
                out["overlay_jpeg_base64"] = base64.b64encode(ov_jpg).decode("ascii")
            return out

        # 接続中カメラへリモートシャッター指示
        if camera_sockets:
            req_id = uuid.uuid4().hex[:8]
            loop = asyncio.get_running_loop()
            fut: asyncio.Future = loop.create_future()
            pending_still_waiters[req_id] = fut
            try:
                sent = await broadcast_camera_command({"type": "capture_still", "request_id": req_id})
                if sent > 0:
                    result, ov_jpg = await asyncio.wait_for(fut, timeout=timeout_sec)
                    out = dict(result)
                    if include_overlay_base64 and ov_jpg is not None:
                        out["overlay_jpeg_base64"] = base64.b64encode(ov_jpg).decode("ascii")
                    return out
            except asyncio.TimeoutError:
                diag_store.record_event("still_timeout", f"Remote camera still capture timed out ({timeout_sec}s)")
            finally:
                pending_still_waiters.pop(req_id, None)

        # フォールバック: サーバが保持する直近原画像をスチルモードで高精度認識
        raw_latest = pipeline.get_latest_raw_jpeg()
        if raw_latest is None:
            raise HTTPException(
                status_code=409,
                detail="No connected camera and no recent frame available. Connect camera or upload an image.",
            )
        result, ov_jpg = await asyncio.to_thread(
            pipeline.process_image_bytes,
            raw_latest,
            "still_capture",
            False,
            True,
            True,
            True,
        )
        await broadcast_viewer_event("still_result", result)
        out = dict(result)
        if include_overlay_base64 and ov_jpg is not None:
            out["overlay_jpeg_base64"] = base64.b64encode(ov_jpg).decode("ascii")
        return out

    @app.get("/stream/overlay.mjpeg")
    async def stream_overlay_mjpeg(_ctx: AuthContext = Depends(require_viewer)) -> StreamingResponse:
        async def gen():
            last_seq = -1
            while True:
                _res, jpg, seq = pipeline.get_latest()
                if jpg is not None and seq != last_seq:
                    last_seq = seq
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        b"Content-Length: " + str(len(jpg)).encode("ascii") + b"\r\n\r\n"
                        + jpg
                        + b"\r\n"
                    )
                await asyncio.sleep(0.05)

        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.websocket("/ws/camera")
    async def ws_camera(ws: WebSocket) -> None:
        """
        Real-time WebSocket stream from Android / Browser fixed-point camera app.
        Implements single-slot drop-oldest backpressure so slow CPU never buffers frames in RAM,
        and sends back compact ACK + thermal/memory pacing hints + request_keyframe flags.
        """
        ctx = authenticator.verify_ws(ws, "camera")
        if ctx is None:
            await ws.close(code=4401, reason="Unauthorized camera token")
            return
        await ws.accept()
        camera_sockets.add(ws)  # 🤖 AI 追記 (2026-12-28): PC側リモートスチル撮影送信用にカメラWSを登録
        diag_store.record_event("camera_connect", f"Camera connected from {ctx.client_ip}")

        latest_payload: Dict[str, Optional[bytes]] = {"data": None}
        latest_meta: Dict[str, Any] = {"is_keyframe": False, "is_still": False, "still_req_id": None}
        new_frame_evt = asyncio.Event()
        stop_evt = asyncio.Event()

        ws_frame_seq = 0

        async def worker():
            nonlocal ws_frame_seq
            while not stop_evt.is_set():
                await new_frame_evt.wait()
                new_frame_evt.clear()
                data = latest_payload["data"]
                is_kf = bool(latest_meta["is_keyframe"])
                is_still = bool(latest_meta["is_still"])
                still_req_id = latest_meta["still_req_id"]
                latest_payload["data"] = None
                latest_meta["is_keyframe"] = False
                latest_meta["is_still"] = False
                latest_meta["still_req_id"] = None
                if not data:
                    continue
                try:
                    ws_frame_seq += 1
                    # 🤖 AI 修正 (2026-12-28/29): スチルボタン撮影(still_next)とライブキーフレーム(keyframe_next)を明確に分離し、ライブ中はデバッグJPEG生成を抑止
                    src = "still_capture" if is_still else ("still" if is_kf else "ws_camera")
                    use_trk = not (is_still or is_kf)
                    save_dbg = is_still or is_kf
                    result, ov_jpg = await asyncio.to_thread(
                        pipeline.process_image_bytes,
                        data,
                        src,
                        use_trk,
                        True,
                        True,
                        save_dbg,
                    )
                    if is_still:
                        await broadcast_viewer_event("still_result", result)
                        # リモートPC側シャッター待機Futureがあれば完了通知
                        if still_req_id and still_req_id in pending_still_waiters:
                            fut = pending_still_waiters.get(still_req_id)
                            if fut and not fut.done():
                                fut.set_result((result, ov_jpg))
                        elif pending_still_waiters:
                            for fut in list(pending_still_waiters.values()):
                                if not fut.done():
                                    fut.set_result((result, ov_jpg))
                    else:
                        await broadcast_viewer_result(result)

                    ack = {
                        "type": "still_ack" if is_still else "ack",
                        "mode": pipeline.get_capture_mode(),
                        "frame_id": result["frame_id"],
                        "detected_count": result["detected_count"],
                        "recognized_count": result["recognized_count"],
                        "overlay_url": result["overlay_url"],
                        "snapshot_id": result.get("snapshot_id"),
                        "cards": [
                            {
                                "index": c["index"],
                                "card_no": c["card_no"],
                                "cardNo": c["cardNo"],  # 🤖 AI 追記 (2026-12-28): UNK統一表記
                                "card_name": c["card_name"],
                                "cardName": c["cardName"],
                                "confidence": c["confidence"],
                            }
                            for c in result["cards"]
                        ],
                        "timings_ms": result["timings_ms"],
                        "client_hints": result["client_hints"],
                    }
                    await ws.send_text(json.dumps(ack, ensure_ascii=False))
                except Exception as exc:
                    diag_store.record_event("camera_frame_err", str(exc))

        worker_task = asyncio.create_task(worker())
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    b = msg["bytes"]
                    if len(b) > MAX_UPLOAD_BYTES:
                        continue
                    if latest_payload["data"] is not None:
                        diag_store.record_live_drop()
                    latest_payload["data"] = b
                    # 🤖 AI 修正 (2026-12-29): バイトサイズ(>350KB)での自動キーフレーム誤判定を撤廃。
                    # 1080p通常ライブフレームが全件still扱いになりFPSが0.87まで低下していた根本原因を解消。
                    # スチル/キーフレーム処理は明示的な still_next / keyframe_next メッセージ時のみ実行する。
                    new_frame_evt.set()
                elif msg.get("text") is not None:
                    try:
                        obj = json.loads(msg["text"])
                        mtype = obj.get("type")
                        if mtype == "telemetry":
                            diag_store.record_client_telemetry(obj.get("device_id", "ws-camera"), obj)
                        elif mtype == "keyframe_next":
                            latest_meta["is_keyframe"] = True
                        elif mtype == "still_next":
                            # 🤖 AI 追記 (2026-12-28): スチルボタン押下による明示的静止画撮影通知
                            latest_meta["is_still"] = True
                            latest_meta["still_req_id"] = obj.get("request_id")
                        elif mtype == "resume_live":
                            # 🤖 AI 追記 (2026-12-28): スチル確認からライブモードへ復帰
                            pipeline.set_capture_mode("live")
                            await broadcast_viewer_event("mode_changed", {"mode": "live", "still_result": None})
                            await ws.send_text(json.dumps({"type": "mode_changed", "mode": "live"}))
                        elif mtype == "ping":
                            await ws.send_text(json.dumps({"type": "pong", "ts": time.time()}))
                    except Exception:
                        pass
        except WebSocketDisconnect:
            pass
        finally:
            camera_sockets.discard(ws)
            stop_evt.set()
            new_frame_evt.set()
            worker_task.cancel()
            diag_store.record_event("camera_disconnect", f"Camera disconnected from {ctx.client_ip}")

    @app.websocket("/ws/viewer")
    async def ws_viewer(ws: WebSocket) -> None:
        ctx = authenticator.verify_ws(ws, "viewer")
        if ctx is None:
            await ws.close(code=4401, reason="Unauthorized viewer token")
            return
        await ws.accept()
        viewer_sockets.add(ws)
        try:
            mode = pipeline.get_capture_mode()
            still_res, _sjpg, _sseq = pipeline.get_still()
            if mode == "still" and still_res is not None:
                await ws.send_text(json.dumps({"type": "still_result", "data": still_res}, ensure_ascii=False))
            else:
                res, _jpg, _seq = pipeline.get_latest()
                if res is not None:
                    await ws.send_text(json.dumps({"type": "frame_result", "data": res}, ensure_ascii=False))
            while True:
                # Keepalive receive loop
                txt = await ws.receive_text()
                if txt == "ping":
                    await ws.send_text('{"type":"pong"}')
        except WebSocketDisconnect:
            pass
        finally:
            viewer_sockets.discard(ws)

    # --- LLM-Oriented Developer Diagnostic APIs ---

    @app.get("/api/v1/diag/summary")
    async def diag_summary(_ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        return diag_store.build_summary(
            active_model=pipeline.config.active_model_id,
            config_dict=pipeline.config.to_public_dict(),
            memory_dict=mem_guard.sample(enforce=False).to_dict(),
            engine_health=pipeline.active_engine.health(),
            tracker_stats=pipeline.tracker.stats(),
            visual_index_count=len(pipeline.visual_engine.list_entries()),
            recent_judgments=sc_storage.list_judgments(limit=15),
        )

    @app.get("/api/v1/diag/report.md", response_class=PlainTextResponse)
    async def diag_report_md(_ctx: AuthContext = Depends(require_viewer)) -> PlainTextResponse:
        summary = diag_store.build_summary(
            active_model=pipeline.config.active_model_id,
            config_dict=pipeline.config.to_public_dict(),
            memory_dict=mem_guard.sample(enforce=False).to_dict(),
            engine_health=pipeline.active_engine.health(),
            tracker_stats=pipeline.tracker.stats(),
            visual_index_count=len(pipeline.visual_engine.list_entries()),
            recent_judgments=sc_storage.list_judgments(limit=15),
        )
        return PlainTextResponse(diag_store.render_markdown_report(summary), media_type="text/markdown; charset=utf-8")

    @app.get("/api/v1/diag/frames")
    async def diag_frames(limit: int = Query(default=20, ge=1, le=50), _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        return {"frames": diag_store.list_frames(limit=limit)}

    @app.get("/api/v1/diag/frames/{frame_id}")
    async def diag_frame_detail(frame_id: str, _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        tr = diag_store.get_frame(frame_id)
        if tr is None:
            raise HTTPException(status_code=404, detail=f"Frame '{frame_id}' not in ring buffer.")
        return tr.to_summary_dict()

    @app.get("/api/v1/diag/frames/{frame_id}/card/{idx}.jpg")
    async def diag_card_crop(frame_id: str, idx: int, _ctx: AuthContext = Depends(require_viewer)) -> Response:
        tr = diag_store.get_frame(frame_id)
        if tr is None or idx not in tr.card_thumbs:
            raise HTTPException(status_code=404, detail="Card debug crop not available.")
        return Response(content=tr.card_thumbs[idx], media_type="image/jpeg")

    @app.get("/api/v1/diag/frames/{frame_id}/roi/{idx}.jpg")
    async def diag_roi_crop(frame_id: str, idx: int, _ctx: AuthContext = Depends(require_viewer)) -> Response:
        tr = diag_store.get_frame(frame_id)
        if tr is None or idx not in tr.roi_thumbs:
            raise HTTPException(status_code=404, detail="ROI debug crop not available.")
        return Response(content=tr.roi_thumbs[idx], media_type="image/jpeg")

    @app.get("/api/v1/diag/events")
    async def diag_events(limit: int = Query(default=50, ge=1, le=200), _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        return {"events": diag_store.list_events(limit=limit)}

    # 🤖 AI 追記 (2026-12-28): LLM解析向け自動採取スナップショット (data/snapshots/) 一覧・詳細・ファイル取得・手動採取API
    @app.get("/api/v1/diag/snapshots")
    async def diag_list_snapshots(limit: int = Query(default=30, ge=1, le=100), _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        return {"snapshots": diag_store.list_snapshots(limit=limit)}

    @app.get("/api/v1/diag/snapshots/{snapshot_id}")
    async def diag_snapshot_detail(snapshot_id: str, _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        data = diag_store.get_snapshot(snapshot_id)
        if data is None:
            raise HTTPException(status_code=404, detail=f"Snapshot '{snapshot_id}' not found.")
        return data

    @app.get("/api/v1/diag/snapshots/{snapshot_id}/files/{filename}")
    async def diag_snapshot_file(snapshot_id: str, filename: str, _ctx: AuthContext = Depends(require_viewer)) -> FileResponse:
        fp = diag_store.get_snapshot_file_path(snapshot_id, filename)
        if fp is None:
            raise HTTPException(status_code=404, detail="Snapshot file not found.")
        media = "application/json" if filename.endswith(".json") else "image/jpeg"
        return FileResponse(str(fp), media_type=media)

    @app.post("/api/v1/diag/snapshots/capture")
    async def diag_capture_snapshot(req: SnapshotCaptureRequest, _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        snap = diag_store.save_snapshot(
            trigger=req.trigger,
            frame_id=req.frame_id,
            extra_meta={"note": req.note, "config": pipeline.config.to_public_dict()},
        )
        if snap is None:
            raise HTTPException(status_code=404, detail="No frame artifacts available to snapshot.")
        return snap

    @app.post("/api/v1/diag/client-telemetry")
    async def post_client_telemetry(req: ClientTelemetryRequest, _ctx: AuthContext = Depends(require_camera)) -> Dict[str, Any]:
        stored = diag_store.record_client_telemetry(req.device_id, req.model_dump())
        hints = mem_guard.recommended_client_hints(base_fps=pipeline.config.target_fps)
        # Honor thermal/battery hints from the phone itself too
        if req.thermal_status in ("SEVERE", "CRITICAL") or (req.temperature_c is not None and req.temperature_c >= 44.0):
            hints["recommended_fps"] = min(hints["recommended_fps"], 2.0)
            hints["recommended_quality"] = 60
        elif req.thermal_status == "MODERATE" or (req.battery_pct is not None and req.battery_pct <= 20.0):
            hints["recommended_fps"] = min(hints["recommended_fps"], 5.0)
            hints["recommended_quality"] = 70
        return {"status": "recorded", "telemetry": stored, "client_hints": hints}

    # --- Human Pass/Fail Acceptance Evaluation APIs (合否判定) ---

    @app.post("/api/v1/eval/judgment")
    async def submit_judgment(req: HumanJudgmentRequest, _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        fid = req.frame_id
        det_count = 0
        rec_cards: List[str] = []
        model_id = pipeline.config.active_model_id

        if fid:
            tr = diag_store.get_frame(fid)
            if tr is not None:
                det_count = tr.detected_count
                rec_cards = [c["card_no"] for c in tr.cards if c.get("card_no")]
                model_id = tr.model_id
        else:
            latest, _jpg, _seq = pipeline.get_latest()
            if latest is not None:
                fid = latest["frame_id"]
                det_count = latest["detected_count"]
                rec_cards = [c["card_no"] for c in latest["cards"] if c.get("card_no")]
                model_id = latest["model_id"]

        saved = sc_storage.add_judgment(
            verdict=req.verdict,
            comment=req.comment,
            frame_id=fid,
            model_id=model_id,
            detected_count=det_count,
            recognized_cards=rec_cards,
            expected_cards=req.expected_cards,
            reviewer=req.reviewer,
        )
        diag_store.record_event(
            "human_judgment",
            f"Human verdict={req.verdict.upper()} on frame={fid}",
            {"comment": req.comment, "model_id": model_id},
        )
        # 🤖 AI 追記 (2026-12-28): 不合格(fail)判定時は原画像・オーバーレイ・両向き切出/ROI・解析ログを data/snapshots/ へ自動採取
        if req.verdict == "fail":
            snap = diag_store.save_snapshot(
                trigger="human_fail",
                frame_id=fid,
                extra_meta={"judgment": saved, "config": pipeline.config.to_public_dict()},
            )
            if snap is not None:
                saved = dict(saved)
                saved["snapshot_id"] = snap["snapshot_id"]
                saved["snapshot_url"] = f"/api/v1/diag/snapshots/{snap['snapshot_id']}"
        return saved

    @app.get("/api/v1/eval/judgments")
    async def list_judgments(limit: int = Query(default=50, ge=1, le=200), _ctx: AuthContext = Depends(require_viewer)) -> Dict[str, Any]:
        return {"judgments": sc_storage.list_judgments(limit=limit)}

    @app.get("/api/v1/eval/export.md", response_class=PlainTextResponse)
    async def export_judgments_md(_ctx: AuthContext = Depends(require_viewer)) -> PlainTextResponse:
        rows = sc_storage.list_judgments(limit=100)
        lines = ["# BSCardScouter 合否判定ログ", ""]
        for r in rows:
            chk_p = "x" if r["verdict"] == "pass" else " "
            chk_f = "x" if r["verdict"] == "fail" else " "
            lines.append(
                f"- #{r['id']} `[{chk_p}] 合格 / [{chk_f}] 不合格` — コメント: `{r['comment']}` "
                f"(model=`{r['model_id']}`, frame=`{r['frame_id']}`, cards={r['recognized_cards']})"
            )
        if not rows:
            lines.append("- `[ ] 合格 / [ ] 不合格` — コメント: `________________________`")
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/markdown; charset=utf-8")

    return app


app = create_app()


async def _serve_dual() -> None:
    """Serve HTTP on 8104 and (when certs exist) HTTPS on 8504 concurrently."""
    cert_file = CERTS_DIR / "server.crt"
    key_file = CERTS_DIR / "server.key"
    has_tls = cert_file.exists() and key_file.exists()

    servers = [
        uvicorn.Server(
            uvicorn.Config(
                app,
                host=HTTP_HOST,
                port=HTTP_PORT,
                log_level="info",
                access_log=False,
            )
        )
    ]
    if has_tls:
        servers.append(
            uvicorn.Server(
                uvicorn.Config(
                    app,
                    host=HTTP_HOST,
                    port=HTTPS_PORT,
                    ssl_certfile=str(cert_file),
                    ssl_keyfile=str(key_file),
                    log_level="info",
                    access_log=False,
                )
            )
        )

    tokens = app.state.tokens
    lan_ip = _get_lan_ip()
    print(f"[BSCardScouter] HTTP  listening on http://{HTTP_HOST}:{HTTP_PORT} (LAN: http://{lan_ip}:{HTTP_PORT})")
    if has_tls:
        print(f"[BSCardScouter] HTTPS listening on https://{HTTP_HOST}:{HTTPS_PORT} (LAN: https://{lan_ip}:{HTTPS_PORT})")
    else:
        print(f"[BSCardScouter] HTTPS disabled (run scripts/gen_certs.ps1 to enable port {HTTPS_PORT})")
    print(f"[BSCardScouter] Auth mode: {AUTH_MODE} | Admin token: {tokens['admin']} | Camera token: {tokens['camera']}")

    await asyncio.gather(*(s.serve() for s in servers))


if __name__ == "__main__":
    asyncio.run(_serve_dual())
