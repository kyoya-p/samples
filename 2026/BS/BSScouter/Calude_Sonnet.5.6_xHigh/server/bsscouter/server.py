# 🤖[AI 生成 (Claude)]
"""HTTP API と利用者向け画面。"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import cv2
import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse

from . import __version__, diag, images
from .overlay import render
from .pipeline import CAMERA_ID, Scout
from .security import COOKIE, Guard

STATIC = Path(__file__).parent / "static"
_CSP = ("default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")


def _token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.query_params.get("token") or request.cookies.get(COOKIE)


async def _body(request: Request, limit: int = images.MAX_BYTES) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, "本文が大きすぎます")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, "本文が大きすぎます")
        chunks.append(chunk)
    return b"".join(chunks)


def _decode(data: bytes) -> np.ndarray:
    try:
        return images.decode(data)
    except images.BadImage as exc:
        raise HTTPException(400, str(exc)) from None


async def _json(request: Request) -> dict:
    import json
    try:
        value = json.loads(await _body(request, 64 * 1024) or b"{}")
    except ValueError:
        raise HTTPException(400, "JSON ではありません") from None
    if not isinstance(value, dict):
        raise HTTPException(400, "JSON オブジェクトを指定してください")
    return value


def _overlay_jpeg(jpeg: bytes, result: dict, overlay: bool) -> bytes:
    if not overlay:
        return jpeg
    return images.encode_jpeg(render(images.decode(jpeg), result["cards"]), 80)


def create_app(scout: Scout, guard: Guard) -> FastAPI:
    app = FastAPI(title="BSCardScouter", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        host = request.headers.get("host", "")
        if not guard.host_ok(host):
            return JSONResponse({"detail": "許可していない Host です"}, 421)
        if request.method not in ("GET", "HEAD") and not guard.origin_ok(request.headers.get("origin"), host):
            return JSONResponse({"detail": "別オリジンからの操作はできません"}, 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = _CSP
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    def role_of(request: Request) -> str:
        role = guard.role(request.client.host if request.client else "", _token(request))
        if role is None:
            raise HTTPException(401, "トークンが必要です")
        return role

    def admin(request: Request) -> str:
        if role_of(request) != "admin":
            raise HTTPException(403, "admin 権限が必要です")
        return "admin"

    def camera_id(value: str) -> str:
        if not CAMERA_ID.match(value):
            raise HTTPException(400, "camera の指定が不正です")
        return value

    # ---- 画面 ---------------------------------------------------------------
    def page(request: Request, name: str):
        token = request.query_params.get("token")
        if token and guard.role("", token):  # URL のトークンは Cookie に移して消す
            response = RedirectResponse(request.url.path, 303)
            response.set_cookie(COOKIE, token, httponly=True, samesite="strict",
                                secure=request.url.scheme == "https", max_age=30 * 86400)
            return response
        return FileResponse(STATIC / name)

    @app.get("/")
    def index(request: Request):
        return page(request, "index.html")

    @app.get("/camera")
    def camera_page(request: Request):
        return page(request, "camera.html")

    @app.get("/viewer")
    def viewer_page(request: Request):
        return page(request, "viewer.html")

    @app.get("/static/{name}")
    def static_file(name: str):
        path = STATIC / name
        if path.parent != STATIC or path.suffix not in (".js", ".css") or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    @app.get("/api/v1/health")
    def health():
        return {"ok": True, "version": __version__}

    # ---- カメラ -------------------------------------------------------------
    @app.post("/api/v1/frames")
    async def frames(request: Request, camera: str = "default", kind: str = "live", role: str = Depends(role_of)):
        camera_id(camera)
        if kind not in ("live", "hires"):
            raise HTTPException(400, "kind は live か hires")
        data = await _body(request)

        def work():
            start = time.perf_counter()
            image = _decode(data)
            decode_ms = (time.perf_counter() - start) * 1000
            if kind == "hires":
                return scout.process_hires(camera, image)
            return scout.process_frame(camera, image, data if data[:2] == b"\xff\xd8"
                                       else images.encode_jpeg(image), decode_ms)

        return await run_in_threadpool(work)

    @app.post("/api/v1/diag/client")
    async def client_status(request: Request, role: str = Depends(role_of)):
        body = await _json(request)
        cid = camera_id(str(body.get("camera", "default")))
        keep = ("device", "battery", "charging", "thermal", "send_fps", "rtt_ms", "dropped", "video",
                "hires", "app", "error")
        info = {k: (v[:300] if isinstance(v, str) else v) for k, v in body.items()
                if k in keep and isinstance(v, (str, int, float, bool))}
        cam = scout.camera(cid)
        cam.client = info
        if info.get("error"):
            scout.event("client_error", camera=cid, message=info["error"])
        return {"ok": True}

    # ---- 参照 -------------------------------------------------------------
    @app.get("/api/v1/cameras")
    def cameras(role: str = Depends(admin)):
        return {"cameras": [{"camera": c.camera_id, "idle_s": round(time.time() - c.last_seen, 1),
                             "frames": c.seq} for c in list(scout.cameras.values())]}

    @app.get("/api/v1/cameras/{camera}/state")
    def state(camera: str, role: str = Depends(role_of)):
        return scout.state(camera_id(camera))

    def latest(camera: str):
        cam = scout.cameras.get(camera_id(camera))
        if cam is None or not cam.jpeg:
            raise HTTPException(404, "フレームがありません")
        return cam

    @app.get("/api/v1/cameras/{camera}/frame.jpg")
    def frame(camera: str, overlay: int = 1, role: str = Depends(admin)):
        cam = latest(camera)
        return Response(_overlay_jpeg(cam.jpeg, scout.state(camera), bool(overlay)), media_type="image/jpeg")

    @app.get("/api/v1/cameras/{camera}/overlay.mjpg")
    async def stream(request: Request, camera: str, seconds: float = 0, role: str = Depends(admin)):
        camera_id(camera)

        async def generate():
            last, started, sent_at = None, time.time(), 0.0
            scout.streams += 1
            try:
                while not await request.is_disconnected():
                    if seconds and time.time() - started > seconds:
                        return
                    cam = scout.cameras.get(camera)
                    if cam and cam.jpeg:
                        current = await run_in_threadpool(scout.state, camera)
                        # フレームが進むか識別結果が変わった時だけ送る (静止時も 2 秒ごとに送る)
                        key = (current["seq"], str([(c["card_no"], c["status"]) for c in current["cards"]]))
                        if key != last or time.time() - sent_at > 2:
                            last, sent_at = key, time.time()
                            jpg = await run_in_threadpool(_overlay_jpeg, cam.jpeg, current, True)
                            yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                   + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                    await asyncio.sleep(0.05)
            finally:
                scout.streams -= 1

        return StreamingResponse(generate(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.get("/api/v1/cameras/{camera}/tracks/{track}/crop.jpg")
    def crop(camera: str, track: int, role: str = Depends(admin)):
        cam = latest(camera)
        with cam.lock:
            item = cam.tracks.get(track)
            thumb = None if item is None else item.thumb
        if thumb is None:
            raise HTTPException(404)
        return Response(images.encode_jpeg(thumb, 85), media_type="image/jpeg")

    # ---- 利用者操作 ---------------------------------------------------------
    @app.post("/api/v1/confirm")
    async def confirm(request: Request, role: str = Depends(admin)):
        body = await _json(request)
        try:
            return await run_in_threadpool(scout.confirm, camera_id(str(body.get("camera", ""))),
                                           int(body.get("track_id", -1)), str(body.get("card_no", ""))[:32])
        except KeyError as exc:
            raise HTTPException(404, str(exc.args[0])) from None
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/v1/gallery")
    def gallery(role: str = Depends(admin)):
        return {"cards": scout.gallery.summary()}

    @app.delete("/api/v1/gallery/{card_no}")
    def gallery_delete(card_no: str, role: str = Depends(admin)):
        removed = scout.gallery.remove(card_no)
        scout.reset_tracks()
        scout.event("gallery_removed", card_no=card_no, refs=removed)
        return {"removed": removed}

    @app.get("/api/v1/verdict")
    def verdicts(role: str = Depends(admin)):
        return {"verdicts": scout.verdicts()}

    @app.post("/api/v1/verdict")
    async def verdict(request: Request, role: str = Depends(admin)):
        body = await _json(request)
        if not isinstance(body.get("pass"), bool):
            raise HTTPException(400, "pass は true / false")
        return await run_in_threadpool(scout.record_verdict, body["pass"], str(body.get("comment", "")))

    # ---- 解析・設定・診断 ----------------------------------------------------
    @app.post("/api/v1/analyze")
    async def analyze(request: Request, engine: str | None = None, format: str = "json",
                      enroll: int = 1, role: str = Depends(admin)):
        data = await _body(request)

        def work():
            image = _decode(data)
            try:
                result = scout.analyze_still(image, engine, enroll=bool(enroll))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            if format == "jpeg":
                return Response(images.encode_jpeg(render(image, result["cards"]), 88), media_type="image/jpeg")
            return result

        return await run_in_threadpool(work)

    @app.get("/api/v1/config")
    def config_get(role: str = Depends(admin)):
        return scout.engines()

    @app.post("/api/v1/config")
    async def config_set(request: Request, role: str = Depends(admin)):
        body = await _json(request)
        allowed = ("engine", "ocr_model", "llm_model", "llm_fallback", "auto_enroll",
                   "accept_confidence", "min_ocr_card_px")
        try:
            return await run_in_threadpool(lambda: scout.configure(**{k: v for k, v in body.items() if k in allowed}))
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/v1/diag")
    def diag_index(role: str = Depends(admin)):
        return {"name": "BSCardScouter", "version": __version__, "start_here": "/api/v1/diag/report.md",
                "endpoints": diag.ENDPOINTS}

    @app.get("/api/v1/diag/summary")
    def diag_summary(role: str = Depends(admin)):
        return diag.summary(scout)

    @app.get("/api/v1/diag/report.md")
    def diag_report(role: str = Depends(admin)):
        return PlainTextResponse(diag.report(scout), media_type="text/markdown; charset=utf-8")

    @app.get("/api/v1/diag/events")
    def diag_events(since: int = 0, limit: int = 100, role: str = Depends(admin)):
        items = [e for e in list(scout.events) if e["id"] > since]
        return {"events": items[-max(1, min(limit, 500)):]}

    @app.get("/api/v1/diag/frames")
    def diag_frames(camera: str = "default", role: str = Depends(admin)):
        cam = scout.cameras.get(camera_id(camera))
        items = list(cam.history) if cam else []
        return {"camera": camera, "frames": [{"seq": seq, "bytes": len(jpg), "timing": r["timing"],
                                              "cards": r["cards"]} for seq, jpg, r in items]}

    def stored(camera: str, seq: int):
        cam = scout.cameras.get(camera_id(camera))
        for item in list(cam.history) if cam else []:
            if item[0] == seq:
                return item
        raise HTTPException(404, "そのフレームは保持していません")

    @app.get("/api/v1/diag/frames/{camera}/{seq}.jpg")
    def diag_frame(camera: str, seq: int, overlay: int = 0, role: str = Depends(admin)):
        _, jpg, result = stored(camera, seq)
        return Response(_overlay_jpeg(jpg, result, bool(overlay)), media_type="image/jpeg")

    @app.post("/api/v1/diag/replay")
    def diag_replay(camera: str, seq: int, engine: str | None = None, role: str = Depends(admin)):
        _, jpg, original = stored(camera, seq)
        try:
            result = scout.analyze_still(_decode(jpg), engine, enroll=False)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"original": original, "replay": result}

    return app
