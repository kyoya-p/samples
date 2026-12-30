"""
BSCardScouter Web — PC Server & Real-Time Smartphone Camera Viewer.
- Phone connects to /phone (HTTPS via LAN QR or HTTP localhost via adb reverse) and streams camera frames over /ws/camera.
- PC server runs OpenCV card detection + RapidOCR card-number recognition in real time.
- PC browser opens / and views the live smartphone camera video with rotated card bounding boxes, BS card numbers, cropped card strip, and live KPIs.
- Also supports testing directly from PC via sample_still.jpg, sample_video.mp4, or drag-and-drop image upload.

Usage:
    uv run python server.py --http-port 8095 --https-port 8443
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import qrcode
import uvicorn
from fastapi import FastAPI, File, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from recognizer import (
    CardDetector,
    CardNumberRecognizer,
    LiveCardTracker,
    encode_thumb_b64,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CERTS_DIR = BASE_DIR / "certs"
SAMPLES_DIR = BASE_DIR.parent / "Gemini_Herium" / "samples"

app = FastAPI(title="BSCardScouter Web")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

recognizer = CardNumberRecognizer()
tracker = LiveCardTracker()
ocr_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ocr")


class StreamHub:
    def __init__(self) -> None:
        self.viewers: set[WebSocket] = set()
        self.phone_ws: WebSocket | None = None
        self.latest_frame_jpeg: bytes | None = None
        self.latest_meta: dict[str, Any] = {
            "source": "idle",
            "fps": 0.0,
            "detectMs": 0.0,
            "cards": [],
            "frameW": 0,
            "frameH": 0,
            "phoneConnected": False,
            "ts": 0.0,
        }
        self._frame_times: list[float] = []
        self._ocr_inflight: set[int] = set()
        self._ocr_lock = threading.Lock()
        self._video_task: asyncio.Task[None] | None = None

    def record_fps(self) -> float:
        now = time.perf_counter()
        self._frame_times.append(now)
        cutoff = now - 2.0
        self._frame_times = [t for t in self._frame_times if t >= cutoff]
        if len(self._frame_times) < 2:
            return 0.0
        span = self._frame_times[-1] - self._frame_times[0]
        return round((len(self._frame_times) - 1) / span, 1) if span > 0.05 else 0.0

    async def broadcast_frame(self, jpeg_bytes: bytes, meta: dict[str, Any]) -> None:
        self.latest_frame_jpeg = jpeg_bytes
        self.latest_meta = meta
        b64 = base64.b64encode(jpeg_bytes).decode("ascii")
        msg = json.dumps({"type": "frame", "jpeg": b64, "meta": meta}, ensure_ascii=False)
        dead: list[WebSocket] = []
        for ws in list(self.viewers):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.viewers.discard(ws)

    async def broadcast_meta_only(self, meta: dict[str, Any]) -> None:
        self.latest_meta = meta
        msg = json.dumps({"type": "meta", "meta": meta}, ensure_ascii=False)
        dead: list[WebSocket] = []
        for ws in list(self.viewers):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.viewers.discard(ws)
        if self.phone_ws is not None:
            try:
                await self.phone_ws.send_text(msg)
            except Exception:
                pass

    def schedule_ocr(self, loop: asyncio.AbstractEventLoop, bgr: np.ndarray, source: str) -> None:
        picked = tracker.pick_next()
        if picked is None:
            return
        track_id, quad = picked
        with self._ocr_lock:
            if track_id in self._ocr_inflight:
                return
            self._ocr_inflight.add(track_id)

        upright = CardDetector.crop_upright(bgr, quad)
        thumb = encode_thumb_b64(upright)

        def _worker() -> None:
            try:
                res = recognizer.recognize(upright)
                cards = tracker.apply_result(track_id, res, thumb)
                updated_meta = dict(self.latest_meta)
                updated_meta["cards"] = cards
                updated_meta["source"] = source
                updated_meta["ts"] = time.time()
                asyncio.run_coroutine_threadsafe(self.broadcast_meta_only(updated_meta), loop)
            finally:
                with self._ocr_lock:
                    self._ocr_inflight.discard(track_id)

        ocr_executor.submit(_worker)


hub = StreamHub()
SERVER_INFO: dict[str, Any] = {
    "lanIp": "127.0.0.1",
    "httpPort": 8095,
    "httpsPort": 8443,
    "httpsEnabled": False,
}


def detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except Exception:
        return "127.0.0.1"


def ensure_self_signed_cert(lan_ip: str) -> tuple[Path, Path] | None:
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    cert_path = CERTS_DIR / "cert.pem"
    key_path = CERTS_DIR / "key.pem"
    if cert_path.exists() and key_path.exists():
        return cert_path, key_path
    try:
        import datetime
        import ipaddress
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, lan_ip)])
        san = x509.SubjectAlternativeName(
            [
                x509.IPAddress(ipaddress.ip_address(lan_ip)),
                x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                x509.DNSName("localhost"),
            ]
        )
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(san, critical=False)
            .sign(key, hashes.SHA256())
        )
        key_path.write_bytes(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        return cert_path, key_path
    except Exception:
        return None


def get_phone_url() -> str:
    if SERVER_INFO["httpsEnabled"]:
        return f"https://{SERVER_INFO['lanIp']}:{SERVER_INFO['httpsPort']}/phone"
    return f"http://{SERVER_INFO['lanIp']}:{SERVER_INFO['httpPort']}/phone"


@app.get("/", response_class=HTMLResponse)
async def index_page() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/phone", response_class=HTMLResponse)
async def phone_page() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "phone.html").read_text(encoding="utf-8"))


@app.get("/api/info")
async def api_info() -> JSONResponse:
    phone_url = get_phone_url()
    usb_url = f"http://localhost:{SERVER_INFO['httpPort']}/phone"
    return JSONResponse(
        {
            **SERVER_INFO,
            "phoneUrl": phone_url,
            "usbPhoneUrl": usb_url,
            "phoneConnected": hub.phone_ws is not None,
            "viewers": len(hub.viewers),
            "vlmUrl": recognizer.vlm_url,
            "vlmModel": recognizer.vlm_model,
            "samples": {
                "still": (SAMPLES_DIR / "sample_still.jpg").exists(),
                "video": (SAMPLES_DIR / "sample_video.mp4").exists(),
            },
        }
    )


@app.get("/api/qr.png")
async def api_qr() -> Response:
    qr = qrcode.QRCode(border=2, box_size=6)
    qr.add_data(get_phone_url())
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


@app.post("/api/config")
async def api_config(payload: dict[str, Any]) -> JSONResponse:
    if "vlmUrl" in payload:
        recognizer.vlm_url = str(payload["vlmUrl"]).strip()
    if "vlmModel" in payload:
        recognizer.vlm_model = str(payload["vlmModel"]).strip() or "gemma4"
    return JSONResponse({"ok": True, "vlmUrl": recognizer.vlm_url, "vlmModel": recognizer.vlm_model})


@app.post("/api/reset")
async def api_reset() -> JSONResponse:
    if hub._video_task and not hub._video_task.done():
        hub._video_task.cancel()
    tracker.reset()
    await hub.broadcast_meta_only({**hub.latest_meta, "cards": [], "source": "idle"})
    return JSONResponse({"ok": True})


def _analyze_still_bgr(bgr: np.ndarray, source_name: str) -> tuple[bytes, dict[str, Any]]:
    quads, detect_ms = CardDetector.detect(bgr, is_live=False)
    cards: list[dict[str, Any]] = []
    t_all = time.perf_counter()
    for idx, q in enumerate(quads):
        upright = CardDetector.crop_upright(bgr, q)
        res = recognizer.recognize(upright)
        thumb = encode_thumb_b64(upright)
        cards.append(
            {
                "trackId": idx + 1,
                "index": idx + 1,
                "points": [[round(p[0], 4), round(p[1], 4)] for p in q.points],
                "cardNo": res["cardNo"],
                "method": res["method"],
                "inferenceMs": res["inferenceMs"],
                "rawText": res["rawText"],
                "status": "identified" if res["cardNo"] else "unknown",
                "thumb": thumb,
            }
        )
    total_infer_ms = round((time.perf_counter() - t_all) * 1000.0, 1)

    # Downscale display preview JPEG to max 1280px for fast WebSocket transfer
    h, w = bgr.shape[:2]
    disp = bgr
    if max(h, w) > 1280:
        s = 1280.0 / max(h, w)
        disp = cv2.resize(bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    _, buf = cv2.imencode(".jpg", disp, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    meta = {
        "source": source_name,
        "fps": 0.0,
        "detectMs": detect_ms,
        "totalInferenceMs": total_infer_ms,
        "avgInferenceMs": round(total_infer_ms / len(cards), 1) if cards else 0.0,
        "cards": cards,
        "frameW": w,
        "frameH": h,
        "phoneConnected": hub.phone_ws is not None,
        "ts": time.time(),
    }
    return buf.tobytes(), meta


@app.post("/api/analyze-image")
async def api_analyze_image(file: UploadFile = File(...)) -> JSONResponse:
    raw = await file.read()
    arr = np.frombuffer(raw, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        return JSONResponse({"error": "画像をデコードできませんでした"}, status_code=400)
    loop = asyncio.get_running_loop()
    jpeg, meta = await loop.run_in_executor(ocr_executor, _analyze_still_bgr, bgr, file.filename or "upload.jpg")
    await hub.broadcast_frame(jpeg, meta)
    return JSONResponse({"ok": True, "meta": meta})


@app.post("/api/sample/still")
async def api_sample_still() -> JSONResponse:
    path = SAMPLES_DIR / "sample_still.jpg"
    if not path.exists():
        return JSONResponse({"error": "sample_still.jpg not found"}, status_code=404)
    bgr = cv2.imread(str(path))
    if bgr is None:
        return JSONResponse({"error": "failed to read sample_still.jpg"}, status_code=500)
    loop = asyncio.get_running_loop()
    jpeg, meta = await loop.run_in_executor(ocr_executor, _analyze_still_bgr, bgr, "sample_still.jpg")
    await hub.broadcast_frame(jpeg, meta)
    return JSONResponse({"ok": True, "meta": meta})


@app.post("/api/sample/video")
async def api_sample_video() -> JSONResponse:
    path = SAMPLES_DIR / "sample_video.mp4"
    if not path.exists():
        return JSONResponse({"error": "sample_video.mp4 not found"}, status_code=404)

    if hub._video_task and not hub._video_task.done():
        hub._video_task.cancel()

    async def _play_video() -> None:
        tracker.reset()
        cap = cv2.VideoCapture(str(path))
        loop = asyncio.get_running_loop()
        try:
            while cap.isOpened():
                ok, frame = cap.read()
                if not ok:
                    break
                t0 = time.perf_counter()
                quads, detect_ms = CardDetector.detect(frame, is_live=True)
                cards = tracker.update(quads)
                hub.schedule_ocr(loop, frame, "sample_video.mp4")

                h, w = frame.shape[:2]
                disp = frame
                if max(h, w) > 960:
                    s = 960.0 / max(h, w)
                    disp = cv2.resize(frame, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
                _, buf = cv2.imencode(".jpg", disp, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
                meta = {
                    "source": "sample_video.mp4",
                    "fps": hub.record_fps(),
                    "detectMs": detect_ms,
                    "cards": cards,
                    "frameW": w,
                    "frameH": h,
                    "phoneConnected": hub.phone_ws is not None,
                    "ts": time.time(),
                }
                await hub.broadcast_frame(buf.tobytes(), meta)
                elapsed = time.perf_counter() - t0
                await asyncio.sleep(max(0.01, 0.09 - elapsed))  # ~10 fps playback
        finally:
            cap.release()

    hub._video_task = asyncio.create_task(_play_video())
    return JSONResponse({"ok": True, "started": "sample_video.mp4"})


@app.websocket("/ws/viewer")
async def ws_viewer(ws: WebSocket) -> None:
    await ws.accept()
    hub.viewers.add(ws)
    try:
        if hub.latest_frame_jpeg is not None:
            b64 = base64.b64encode(hub.latest_frame_jpeg).decode("ascii")
            await ws.send_text(json.dumps({"type": "frame", "jpeg": b64, "meta": hub.latest_meta}, ensure_ascii=False))
        else:
            await ws.send_text(json.dumps({"type": "meta", "meta": hub.latest_meta}, ensure_ascii=False))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.viewers.discard(ws)


@app.websocket("/ws/camera")
async def ws_camera(ws: WebSocket) -> None:
    await ws.accept()
    if hub._video_task and not hub._video_task.done():
        hub._video_task.cancel()
    hub.phone_ws = ws
    tracker.reset()
    loop = asyncio.get_running_loop()
    await hub.broadcast_meta_only({**hub.latest_meta, "phoneConnected": True, "source": "smartphone"})

    try:
        while True:
            data = await ws.receive_bytes()
            arr = np.frombuffer(data, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is None:
                continue
            quads, detect_ms = CardDetector.detect(bgr, is_live=True)
            cards = tracker.update(quads)
            hub.schedule_ocr(loop, bgr, "smartphone")

            h, w = bgr.shape[:2]
            meta = {
                "source": "smartphone",
                "fps": hub.record_fps(),
                "detectMs": detect_ms,
                "cards": cards,
                "frameW": w,
                "frameH": h,
                "phoneConnected": True,
                "ts": time.time(),
            }
            await hub.broadcast_frame(data, meta)
            # Send overlay back to smartphone screen as well
            await ws.send_text(json.dumps({"type": "meta", "meta": meta}, ensure_ascii=False))
    except WebSocketDisconnect:
        pass
    finally:
        if hub.phone_ws is ws:
            hub.phone_ws = None
        await hub.broadcast_meta_only({**hub.latest_meta, "phoneConnected": False})


def run_servers(http_port: int, https_port: int) -> None:
    lan_ip = detect_lan_ip()
    SERVER_INFO["lanIp"] = lan_ip
    SERVER_INFO["httpPort"] = http_port
    SERVER_INFO["httpsPort"] = https_port

    cert_pair = ensure_self_signed_cert(lan_ip)
    SERVER_INFO["httpsEnabled"] = cert_pair is not None

    print("=" * 64, flush=True)
    print(f"PC Viewer (HTTP):   http://127.0.0.1:{http_port}/", flush=True)
    if cert_pair:
        print(f"PC Viewer (HTTPS):  https://{lan_ip}:{https_port}/", flush=True)
        print(f"Phone Camera (LAN): https://{lan_ip}:{https_port}/phone", flush=True)
    print(f"Phone (USB adb):    http://localhost:{http_port}/phone", flush=True)
    print("=" * 64, flush=True)

    if cert_pair:
        cert_path, key_path = cert_pair
        https_config = uvicorn.Config(
            app,
            host="0.0.0.0",
            port=https_port,
            ssl_certfile=str(cert_path),
            ssl_keyfile=str(key_path),
            log_level="warning",
        )
        https_server = uvicorn.Server(https_config)
        t = threading.Thread(target=https_server.run, daemon=True)
        t.start()

    uvicorn.run(app, host="0.0.0.0", port=http_port, log_level="warning")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="BSCardScouter PC Web Server")
    parser.add_argument("--http-port", type=int, default=8095)
    parser.add_argument("--https-port", type=int, default=8443)
    args = parser.parse_args()
    run_servers(args.http_port, args.https_port)
