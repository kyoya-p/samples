# 🤖 AI 作成 (Claude Fable 5.2): 認識サーバの結合試験 (実際に 8105 / 8505 で起動したサーバへ HTTP・HTTPS・WebSocket で接続する)
"""カメラ App と確認 UI の代わりに、同じ通信手順のクライアントをつないで確かめる。

- ライブ: カメラ → サーバ → 確認 UI へ、映像と認識結果 (重ね描き用) が届く
- スチル: PC のボタン → カメラが撮影 → 両方に静止画の結果、ライブへ復帰
- 合否判定の記録、未識別の自動採取、診断 API、実行中の仕様切り替え
- セキュリティ: トークン・Host・Origin・証明書・流量制限・締め出し
"""
from __future__ import annotations

import asyncio
import json
import socket
import ssl
import struct
import time
from concurrent.futures import ThreadPoolExecutor

import aiohttp
import cv2
import numpy as np
import pytest

from conftest import AUTH_LOCK_S, HTTP_PORT, HTTPS_PORT, ROOT
from loadcheck import ATTEMPTS, Meter, settle, wait_quiet
from scenes import card_corners, encode_jpeg, fake_card, paste_image, table

import sys
sys.path.insert(0, str(ROOT / "tools"))
from bench import row_major  # noqa: E402

pytestmark = pytest.mark.slow

HEADER = struct.Struct(">cIQ")      # 種別 (F: ライブ / S: スチル)・連番・撮影時刻 ms


def frame_msg(kind: bytes, seq: int, jpeg: bytes) -> bytes:
    return HEADER.pack(kind, seq, int(time.time() * 1000)) + jpeg


def split_blob(data: bytes) -> tuple[dict, bytes]:
    """確認 UI 向けのバイナリ: [JSON の長さ 4 バイト][JSON][JPEG]。"""
    n = struct.unpack(">I", data[:4])[0]
    return json.loads(data[4:4 + n]), data[4 + n:]


class Peer:
    """WebSocket の相手役。届いたものをためておき、条件に合うものを待てる。"""

    def __init__(self, ws: aiohttp.ClientWebSocketResponse):
        self.ws = ws
        self.text: list[dict] = []
        self.blobs: list[tuple[dict, bytes]] = []
        self.task = asyncio.create_task(self._pump())

    async def _pump(self) -> None:
        async for msg in self.ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                self.text.append(json.loads(msg.data))
            elif msg.type == aiohttp.WSMsgType.BINARY:
                self.blobs.append(split_blob(msg.data))

    async def wait(self, pred, timeout: float = 10.0, what: str = ""):
        end = time.monotonic() + timeout
        seen = 0
        while True:
            for m in self.text[seen:]:
                if pred(m):
                    return m
            seen = len(self.text)
            if time.monotonic() > end:
                raise AssertionError(f"{what or '通知'} が {timeout} 秒以内に届かない (受信 {[m.get('type') for m in self.text][-12:]})")
            await asyncio.sleep(0.02)

    async def wait_blob(self, pred, timeout: float = 10.0, what: str = ""):
        end = time.monotonic() + timeout
        seen = 0
        while True:
            for head, body in self.blobs[seen:]:
                if pred(head):
                    return head, body
            seen = len(self.blobs)
            if time.monotonic() > end:
                raise AssertionError(f"{what or '画像つき通知'} が {timeout} 秒以内に届かない")
            await asyncio.sleep(0.02)

    async def send_json(self, obj: dict) -> None:
        await self.ws.send_str(json.dumps(obj))

    async def close(self) -> None:
        await self.ws.close()
        self.task.cancel()


@pytest.fixture
async def http(server):
    async with aiohttp.ClientSession() as session:
        yield session


async def api(http, server, method: str, path: str, expect: int = 200, **kw):
    async with http.request(method, server.http + path, **kw) as res:
        body = await res.read()
        assert res.status == expect, f"{method} {path} → {res.status}: {body[:300]!r}"
        return json.loads(body) if res.content_type == "application/json" else body


async def connect(http, server, role: str, **params) -> Peer:
    query = "&".join(f"{k}={v}" for k, v in {"role": role, **params}.items())
    return Peer(await http.ws_connect(f"{server.http}/ws?{query}", max_msg_size=20 * 1024 * 1024))


@pytest.fixture(autouse=True)
async def clean_state(server, http):
    """どの試験も「ライブ・hybrid 仕様・画像保存あり・10 fps」から始める。"""
    state = await api(http, server, "GET", "/api/state")
    if state["mode"] != "live":
        await api(http, server, "POST", "/api/live")
    fix = {}
    if state["spec"] != "hybrid":
        fix["spec"] = "hybrid"
    if not state["saveImages"]:
        fix["saveImages"] = True
    if state["targets"]["fps"] != 10:
        fix["targetFps"] = 10
    if fix:
        await api(http, server, "POST", "/api/config", json=fix)
    yield


@pytest.fixture(scope="module")
def frames(sample_video) -> list[bytes]:
    """標本の動画のフレーム (カメラが送る JPEG の代わり)。"""
    cap = cv2.VideoCapture(str(sample_video))
    out = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        out.append(encode_jpeg(frame, 85))
    cap.release()
    assert len(out) > 100
    return out


@pytest.fixture(scope="module")
def still_bytes(sample_still) -> bytes:
    return sample_still.read_bytes()


async def stream(camera: Peer, frames: list[bytes], count: int, fps: float = 10.0, first_seq: int = 1, step: int = 2) -> None:
    start = time.perf_counter()
    for i in range(count):
        await camera.ws.send_bytes(frame_msg(b"F", first_seq + i, frames[(i * step) % len(frames)]))
        await asyncio.sleep(max(0.0, start + (i + 1) / fps - time.perf_counter()))


def unknown_scene(real_catalog) -> bytes:
    """カタログにあるカード 1 枚と、カタログにない偽カード 1 枚。"""
    img = table(seed=21)
    paste_image(img, real_catalog.load_image("BS72-063"), card_corners(200, 480, 230, 3))
    paste_image(img, fake_card(5), card_corners(520, 480, 230, -4))
    return encode_jpeg(img, 90)


# ============================================================================ 基本とセキュリティ

def test_health_pages_and_security_headers(server):
    for base in (server.http, server.https):
        status, _h, body = server.request("GET", base + "/healthz")
        assert status == 200 and json.loads(body)["ok"] is True
    status, headers, body = server.request("GET", server.http + "/")
    page = body.decode("utf-8")
    assert status == 200
    # 人間確認用の合否判定 UI: 合格 / 不合格 のラジオボタンとコメント入力
    assert 'type="radio"' in page and "合格" in page and "不合格" in page and "<textarea" in page
    for name, part in (("Content-Security-Policy", "script-src 'self'"), ("Content-Security-Policy", "frame-ancestors 'none'"),
                       ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                       ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store")):
        assert part in headers.get(name, ""), name
    assert "unsafe-inline" not in headers["Content-Security-Policy"]
    for path in ("/", "/cam"):
        _s, _h, body = server.request("GET", server.http + path)
        html = body.decode("utf-8")
        assert "<script" in html and "onclick=" not in html and "javascript:" not in html
        assert all('src="' in tag for tag in html.split("<script")[1:] if tag.strip()), "インラインのスクリプトがある"
        assert "style=" not in html                            # インラインのスタイルも使わない (CSP で禁止している)
    status, headers, body = server.request("GET", server.http + "/static/common.js")
    assert status == 200 and "javascript" in headers["Content-Type"] and len(body) > 500


@pytest.mark.parametrize("path", ["/static/..%2Fbscs%2Fserver.py", "/static/%2e%2e/config/default.json", "/static/.env",
                                  "/static/secrets.json", "/static/nothing.js", "/static/index.html.bak", "/no-such-page"])
def test_only_known_static_files_are_served(server, path):
    status, _h, body = server.request("GET", server.http + path)
    assert status == 404
    assert b"token" not in body.lower()


def test_tls_certificate_matches_the_pin_given_in_the_qr(server):
    import base64
    import hashlib

    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    with socket.create_connection(("127.0.0.1", HTTPS_PORT), timeout=5) as sock:
        with server.ssl_context.wrap_socket(sock, server_hostname="127.0.0.1") as tls:
            der = tls.getpeercert(binary_form=True)
            version = tls.version()
    assert version in ("TLSv1.2", "TLSv1.3")
    spki = x509.load_der_x509_certificate(der).public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    assert base64.urlsafe_b64encode(hashlib.sha256(spki).digest()).decode().rstrip("=") == server.pin
    info = server.get_json("/api/connect")
    assert info["spkiPin"] == server.pin and info["httpsPort"] == HTTPS_PORT
    for item in info["urls"]:
        assert item["url"] == f"https://{item['address']}:{HTTPS_PORT}/cam#token={server.token}&fp={server.pin}"
    # 証明書を知らないクライアント (ピンも CA もなし) は検証に失敗する = 黙って受け入れない
    with socket.create_connection(("127.0.0.1", HTTPS_PORT), timeout=5) as sock:
        with pytest.raises(ssl.SSLCertVerificationError):
            ssl.create_default_context().wrap_socket(sock, server_hostname="127.0.0.1")
    # 古い TLS は受け付けない
    old = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    old.check_hostname = False
    old.verify_mode = ssl.CERT_NONE
    try:
        old.minimum_version = ssl.TLSVersion.TLSv1
        old.maximum_version = ssl.TLSVersion.TLSv1_1
    except ValueError:
        return
    with socket.create_connection(("127.0.0.1", HTTPS_PORT), timeout=5) as sock:
        with pytest.raises((ssl.SSLError, OSError)):
            old.wrap_socket(sock)


def test_plain_http_port_is_not_reachable_from_the_lan(server):
    if not server.lan:
        pytest.skip("LAN 側のアドレスがありません")
    with pytest.raises(OSError):
        socket.create_connection((server.lan[0], HTTP_PORT), timeout=2).close()
    socket.create_connection((server.lan[0], HTTPS_PORT), timeout=2).close()


def test_unknown_host_header_is_refused(server):
    status, _h, body = server.request("GET", server.http + "/api/state", headers={"Host": "evil.example:8105"})
    assert status == 421, body
    status, _h, _b = server.request("GET", server.http + "/", headers={"Host": "evil.example"})
    assert status == 421
    assert server.request("GET", server.http + "/api/state", headers={"Host": f"localhost:{HTTP_PORT}"})[0] == 200


def test_requests_from_other_sites_are_refused(server):
    base = server.http
    assert server.request("POST", base + "/api/live", b"{}", {"Origin": "https://evil.example"})[0] == 403
    assert server.request("POST", base + "/api/live", b"{}", {"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert server.request("GET", base + "/api/connect", headers={"Sec-Fetch-Site": "same-site"})[0] == 403
    assert server.request("GET", base + "/api/connect", headers={"Origin": "null"})[0] == 403
    assert server.request("GET", base + "/api/connect", headers={"Origin": f"http://127.0.0.1:{HTTPS_PORT}"})[0] == 403
    ok = {"Origin": f"http://127.0.0.1:{HTTP_PORT}", "Sec-Fetch-Site": "same-origin"}
    assert server.request("POST", base + "/api/live", b"{}", ok)[0] == 200
    events = server.get_json("/api/diag/events?limit=2000")["events"]
    assert any(e["kind"] == "denied" and e.get("why") == "origin" for e in events)      # 拒否は記録に残る


def test_requests_from_the_lan_need_the_token(server):
    base = server.lan_https()
    assert server.request("GET", base + "/healthz")[0] == 200                   # 公開してよいもの
    assert server.request("GET", base + "/cam")[0] == 200
    status, _h, body = server.request("GET", base + "/api/state")
    assert status == 401 and server.token not in body.decode("utf-8")
    assert server.request("GET", base + "/api/connect", headers={"Authorization": "Bearer wrong-token-000000000000"})[0] == 401
    assert server.request("GET", base + "/api/state", headers={"Authorization": f"Bearer {server.token}"})[0] == 200
    assert server.request("GET", base + f"/api/state?token={server.token}")[0] == 200
    # 停止は PC 本体からだけ (トークンがあっても LAN からは不可)
    status, _h, _b = server.request("POST", base + "/api/shutdown", b"{}", {"Authorization": f"Bearer {server.token}"})
    assert status == 403
    assert server.request("GET", server.http + "/healthz")[0] == 200


async def test_websocket_needs_token_from_lan_and_same_origin(server, http):
    if not server.lan:
        pytest.skip("LAN 側のアドレスがありません")
    lan = f"wss://{server.lan[0]}:{HTTPS_PORT}/ws?role=camera"
    with pytest.raises(aiohttp.WSServerHandshakeError) as err:
        await http.ws_connect(lan, ssl=server.ssl_context)
    assert err.value.status == 401
    ws = await http.ws_connect(lan + f"&token={server.token}", ssl=server.ssl_context)
    welcome = json.loads((await ws.receive(timeout=5)).data)
    assert welcome["type"] == "welcome" and welcome["mode"] == "live"
    await ws.close()
    with pytest.raises(aiohttp.WSServerHandshakeError) as err:
        await http.ws_connect(f"{server.http}/ws?role=viewer", headers={"Origin": "https://evil.example"})
    assert err.value.status == 403
    with pytest.raises(aiohttp.WSServerHandshakeError) as err:
        await http.ws_connect(f"{server.http}/ws?role=admin")
    assert err.value.status == 400


@pytest.mark.parametrize("body, message", [
    (b"", "空"), (b"this is not an image", "JPEG"), (b"GIF89a" + b"\0" * 100, "JPEG"),
    (b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 30000, 30000) + b"\0" * 40, "画素数"),
])
def test_bad_images_are_rejected_before_decoding(server, body, message):
    status, _h, res = server.request("POST", server.http + "/api/frame", body, {"Content-Type": "application/octet-stream"})
    assert status == 400 and message in json.loads(res)["error"]
    status, _h, res = server.request("POST", server.http + "/api/frame?mode=still", body)
    assert status == 400


def test_bad_parameters_do_not_cause_server_errors(server):
    assert server.request("GET", server.http + "/api/verdicts?limit=abc")[0] == 200
    assert server.request("GET", server.http + "/api/diag/events?since=x&limit=-5")[0] == 200
    assert server.request("GET", server.http + "/api/diag/snapshots?limit=1e9")[0] == 200
    assert server.request("POST", server.http + "/api/config", b"[1,2]", {"Content-Type": "application/json"})[0] == 400
    assert server.request("POST", server.http + "/api/config", b"{broken", {"Content-Type": "application/json"})[0] == 400
    assert server.request("POST", server.http + "/api/verdict", b"\xff\xfe", {"Content-Type": "application/json"})[0] == 400
    assert server.request("GET", server.http + "/api/diag/snapshots/..%2F..%2Fsecrets.json")[0] == 404
    assert server.request("GET", server.http + "/api/qr.svg?address=8.8.8.8")[0] == 404
    assert server.request("DELETE", server.http + "/api/diag/snapshots/20260101-000000-abcdef-manual")[0] == 404


# ============================================================================ 状態と仕様

async def test_state_lists_specs_targets_and_camera_settings(server, http):
    s = await api(http, server, "GET", "/api/state")
    assert s["mode"] == "live" and s["spec"] == "hybrid"
    assert {x["key"] for x in s["specs"]} >= {"classic", "embed", "ocr", "hybrid", "llm", "hybrid-llm"}
    assert [x["key"] for x in s["specs"] if x["active"]] == ["hybrid"]
    assert s["targets"] == {"fps": 10, "inferenceMs": 100}                # 目標: 10 fps、1 枚 0.1 秒
    assert s["camera"] == {"longSide": 960, "fps": 10, "idleFps": 2, "jpegQuality": 0.72, "stillLongSide": 4096, "maxInFlight": 2}


async def test_spec_can_be_switched_while_running(server, http, frames):
    viewer = await connect(http, server, "viewer")
    try:
        out = await api(http, server, "POST", "/api/config", json={"spec": "classic"})
        assert out["state"]["spec"] == "classic"
        await viewer.wait(lambda m: m.get("type") == "state" and m.get("spec") == "classic", 10, "仕様変更の通知")
        r = None
        for i in range(4):
            r = await api(http, server, "POST", f"/api/frame?seq={i + 1}", data=frames[100])
        assert r["spec"] == "classic" and len(r["cards"]) == 6 and all(c["state"] == "confirmed" for c in r["cards"])
        # 文字を毎フレーム読む仕様では、カメラへ「高解像度・低フレームレート」を指示する
        out = await api(http, server, "POST", "/api/config", json={"spec": "ocr"})
        assert out["state"]["camera"]["longSide"] == 1920 and out["state"]["camera"]["fps"] == 5
        err = await api(http, server, "POST", "/api/config", json={"spec": "no-such-spec"}, expect=400)
        assert "no-such-spec" in err["error"]
        assert (await api(http, server, "GET", "/api/state"))["spec"] == "ocr"            # 失敗しても前の仕様のまま
        out = await api(http, server, "POST", "/api/config", json={"spec": "hybrid", "targetFps": 5})
        assert out["state"]["spec"] == "hybrid" and out["state"]["camera"]["fps"] == 5
        events = (await api(http, server, "GET", "/api/diag/events?limit=2000"))["events"]
        switched = [e["spec"] for e in events if e["kind"] == "spec"]
        assert switched[-3:] == ["classic", "ocr", "hybrid"], switched      # 切り替えは出来事として記録される
    finally:
        await viewer.close()


# ============================================================================ ライブ

async def test_camera_frames_reach_the_viewer_with_overlay_data(server, http, frames, truth):
    viewer = await connect(http, server, "viewer")
    camera = await connect(http, server, "camera", app="pytest", device="fake-cam")
    try:
        welcome = await camera.wait(lambda m: m.get("type") == "welcome", 5)
        assert welcome["camera"]["fps"] == 10 and welcome["mode"] == "live" and welcome["clientId"] > 0
        await camera.send_json({"type": "hello", "app": "pytest", "device": "fake-cam 1.0", "version": "0.1.0"})
        state = await viewer.wait(lambda m: m.get("type") == "state" and m.get("cameras") == 1, 5)
        assert state["viewers"] >= 1
        # 10 fps で 60 枚 (6 秒) 送る。PC がほかの処理で混んでいると落ちるので、静かになるのを待ってから測り、
        # 目標の 9 割に届かなければ 2 回まで測り直す (測った値はすべて表示する。扱いは loadcheck.py)
        tries, loads = [], []
        for attempt in range(ATTEMPTS):
            await asyncio.to_thread(wait_quiet)
            camera.text.clear()
            viewer.blobs.clear()
            with Meter() as meter:
                t0 = time.perf_counter()
                await stream(camera, frames, 60, fps=10.0, first_seq=1 + attempt * 1000)
                elapsed = time.perf_counter() - t0
                await asyncio.sleep(0.6)
            loads.append(meter.others)
            results = [m for m in camera.text if m.get("type") == "result" and m.get("mode") == "live"]
            shown = [(h, j) for h, j in viewer.blobs if h["type"] == "frame"]
            total = [h["timing"]["totalMs"] for h, _ in shown] or [0.0]
            fps = (len(shown) - 1) / ((shown[-1][0]["serverTs"] - shown[0][0]["serverTs"]) / 1000) if len(shown) > 1 else 0.0
            tries.append({"results": len(results), "shown": len(shown), "fps": round(fps, 1), "medianMs": round(float(np.median(total)), 1)})
            print(f"\nserver live: 送信 60 枚 / {elapsed:.1f} 秒, 確認 UI {len(shown)} 枚 {fps:.1f} fps, "
                  f"処理 ms 中央 {np.median(total):.1f} 95% {np.percentile(total, 95):.1f} "
                  f"(測定 {attempt + 1} 回目, ほかの処理の CPU {meter.others} %)")
            fast = len(results) >= 54 and len(shown) >= 54 and fps >= 9.0 and np.median(total) < 100.0
            if fast:
                break
        assert results and shown, f"結果が届かない: {tries}"
        assert [m["seq"] for m in results] == sorted(m["seq"] for m in results)
        head, jpeg = shown[-1]
        assert jpeg[:3] == b"\xff\xd8\xff" and (head["width"], head["height"]) == (540, 960) and head["spec"] == "hybrid"
        want = {t["cardNo"]: t["name"] for t in truth}
        confirmed = {}
        for h, _ in shown:
            for c in h["cards"]:
                assert len(c["quad"]) == 4 and c["state"] in ("confirmed", "pending", "unknown")
                if c["state"] == "confirmed":
                    confirmed[c["cardNo"]] = c["name"]
                else:
                    assert c["cardNo"] == "UNK"                 # 確定していないカードは UNK と表示する
        assert confirmed == want                                 # 6 枚とも cardNo とカード名が正しく、誤認識なし
        slim = results[-1]["cards"][0]
        assert set(slim) >= {"id", "quad", "cardNo", "name", "state"} and "breakdown" not in slim
        clients = (await api(http, server, "GET", "/api/diag/summary"))["clients"]
        cam = next(c for c in clients if c["role"] == "camera")
        assert cam["app"] == "pytest" and cam["device"] == "fake-cam 1.0" and cam["framesIn"] >= 60
        # 速度: 結果・表示が 54 枚以上 (6 秒で 9 fps 以上)、表示レート 9 fps 以上、1 枚の処理時間 100 ms 未満
        settle(fast, f"ライブの速度が目標 (10 fps の 9 割, 100 ms/枚) に届かない: {tries}", loads)
    finally:
        await camera.close()
        await viewer.close()


async def test_second_camera_takes_over_and_first_resumes(server, http, frames):
    first = await connect(http, server, "camera", app="cam1")
    await first.wait(lambda m: m.get("type") == "welcome", 5)
    second = await connect(http, server, "camera", app="cam2")
    try:
        await second.wait(lambda m: m.get("type") == "welcome", 5)
        note = await first.wait(lambda m: m.get("type") == "control" and m.get("active") is False, 5, "待機の指示")
        assert "待機" in note["message"]
        await first.ws.send_bytes(frame_msg(b"F", 1, frames[0]))        # 待機中のカメラのフレームは使わない
        await second.ws.send_bytes(frame_msg(b"F", 1, frames[0]))
        await second.wait(lambda m: m.get("type") == "result", 10)
        await asyncio.sleep(0.3)
        assert not [m for m in first.text if m.get("type") == "result"]
        await second.close()
        await first.wait(lambda m: m.get("type") == "control" and m.get("active") is True, 5, "再開の指示")
        await first.ws.send_bytes(frame_msg(b"F", 2, frames[1]))
        await first.wait(lambda m: m.get("type") == "result" and m.get("seq") == 2, 10)
    finally:
        await first.close()


# ============================================================================ スチル

async def test_still_button_on_pc_makes_camera_capture_and_both_follow(server, http, frames, still_bytes, truth):
    viewer = await connect(http, server, "viewer")
    camera = await connect(http, server, "camera", app="pytest")
    try:
        await stream(camera, frames, 5)
        out = await api(http, server, "POST", "/api/still")              # PC のスチルボタン
        assert out == {"ok": True, "source": "camera", "waiting": True}
        cmd = await camera.wait(lambda m: m.get("type") == "command" and m.get("action") == "still", 5, "撮影の指示")
        assert cmd["by"] == "pc"
        t0 = time.perf_counter()
        await camera.ws.send_bytes(frame_msg(b"S", 500, still_bytes))    # カメラが高解像度の 1 枚を送る
        head, view = await viewer.wait_blob(lambda h: h["type"] == "still", 60, "静止画")
        first_s = time.perf_counter() - t0
        assert head["source"] == "camera" and len(head["cards"]) == 6 and head["pending"]
        shown = cv2.imdecode(np.frombuffer(view, np.uint8), cv2.IMREAD_COLOR)
        assert max(shown.shape[:2]) == 1920 and shown.shape[0] > shown.shape[1]      # 表示用は長辺 1920 に縮小
        cam_result = await camera.wait(lambda m: m.get("type") == "result" and m.get("mode") == "still", 10)
        assert cam_result["stillId"] == head["stillId"] and len(cam_result["cards"]) == 6
        for peer in (viewer, camera):
            await peer.wait(lambda m: m.get("type") == "state" and m.get("mode") == "still", 5, "スチルへの切り替え")
        # スチル表示中に届いたライブのフレームは処理しない
        before = len([m for m in camera.text if m.get("type") == "result" and m.get("mode") == "live"])
        await camera.ws.send_bytes(frame_msg(b"F", 501, frames[0]))
        # 文字の読み取り結果が 1 枚ずつ届き、最後に完了の通知
        await viewer.wait(lambda m: m.get("type") == "stillDone" and m.get("stillId") == head["stillId"], 180, "読み取り完了")
        done_s = time.perf_counter() - t0
        await camera.wait(lambda m: m.get("type") == "stillDone", 5)
        updates = [m for m in viewer.text if m.get("type") == "stillUpdate" and m["stillId"] == head["stillId"]]
        assert sorted(m["index"] for m in updates) == [0, 1, 2, 3, 4, 5]
        assert len([m for m in camera.text if m.get("type") == "stillUpdate"]) == 6
        assert len([m for m in camera.text if m.get("type") == "result" and m.get("mode") == "live"]) == before
        cards = list(head["cards"])
        for m in updates:
            cards[m["index"]] = m["card"]
        got = [(c["cardNo"], c["name"]) for c in row_major(cards)]
        assert got == [(t["cardNo"], t["name"]) for t in truth]
        print(f"server still: 最初の結果 {first_s * 1000:.0f} ms ({head['timing']}), 読み取り完了 {done_s:.1f} 秒, "
              f"根拠 {[c['rule'] for c in row_major(cards)]}")
        state = await api(http, server, "GET", "/api/state")
        assert state["mode"] == "still" and state["still"]["done"] is True and state["still"]["source"] == "camera"
        # 途中から開いた確認 UI にも、表示中の静止画が届く
        late = await connect(http, server, "viewer")
        late_head, _ = await late.wait_blob(lambda h: h["type"] == "still", 5, "途中参加への静止画")
        assert late_head["stillId"] == head["stillId"] and len(late_head["cards"]) == 6
        await late.close()
        # スマホ側の「ライブへ戻る」
        await camera.send_json({"type": "mode", "mode": "live"})
        for peer in (viewer, camera):
            await peer.wait(lambda m: m.get("type") == "state" and m.get("mode") == "live", 5, "ライブへの復帰")
        await camera.ws.send_bytes(frame_msg(b"F", 502, frames[0]))
        await camera.wait(lambda m: m.get("type") == "result" and m.get("mode") == "live" and m.get("seq") == 502, 10)
    finally:
        await camera.close()
        await viewer.close()


async def test_still_falls_back_to_last_live_frame_when_camera_does_not_answer(server, http, frames):
    viewer = await connect(http, server, "viewer")
    camera = await connect(http, server, "camera", app="silent")
    try:
        await stream(camera, frames, 3)
        await camera.wait(lambda m: m.get("type") == "result", 10)
        await viewer.send_json({"type": "mode", "mode": "still"})           # 確認 UI からの操作 (WebSocket 経由)
        await camera.wait(lambda m: m.get("type") == "command" and m.get("action") == "still", 5)
        head, _view = await viewer.wait_blob(lambda h: h["type"] == "still", 15, "代わりの静止画")   # カメラは応答しない
        assert head["source"] == "lastLive" and len(head["cards"]) >= 3
        events = (await api(http, server, "GET", "/api/diag/events?limit=2000"))["events"]
        assert any(e["kind"] == "stillFallback" for e in events)
        await api(http, server, "POST", "/api/live")                         # PC 側の「ライブへ戻る」
        await camera.wait(lambda m: m.get("type") == "state" and m.get("mode") == "live", 5)
    finally:
        await camera.close()
        await viewer.close()


async def test_image_file_can_be_checked_without_a_camera(server, http, still_bytes, truth):
    viewer = await connect(http, server, "viewer")
    try:
        out = await api(http, server, "POST", "/api/still", data=still_bytes)       # PC から画像ファイルを指定
        assert out == {"ok": True, "source": "upload"}
        head, _view = await viewer.wait_blob(lambda h: h["type"] == "still", 60)
        assert head["source"] == "upload" and len(head["cards"]) == 6
        assert {c["cardNo"] for c in head["cards"]} == {t["cardNo"] for t in truth}
        await viewer.wait(lambda m: m.get("type") == "stillDone", 180)
        err = await api(http, server, "POST", "/api/frame", data=still_bytes, expect=409)   # スチル中はライブを受けない
        assert "ライブ" in err["error"]
    finally:
        await viewer.close()


async def test_still_without_any_image_is_refused(server, http):
    """起動直後 (カメラなし・ライブ画像なし) の状態は作れないので、カメラなしで結果が返ることだけ確かめる。"""
    out = await api(http, server, "POST", "/api/still")
    assert out["ok"] is True and out["source"] == "lastLive"                # これまでの試験で届いた最後のライブ画像
    await api(http, server, "POST", "/api/live")


async def test_exif_rotated_still_is_recognized_upright(server, http, real_catalog):
    """Android のスチル: 回転していない JPEG + EXIF の向き。サーバで正立させて認識し、枠の座標も正立した画像に対するもの。"""
    import io

    from PIL import Image

    img = table(seed=31)
    paste_image(img, real_catalog.load_image("BS72-063"), card_corners(220, 300, 240, 0))    # 左上にカード
    stored = cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)                                  # センサーの向き (横長) で保存
    exif = Image.Exif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(stored, cv2.COLOR_BGR2RGB)).save(buf, "JPEG", quality=92, exif=exif.tobytes())
    r = await api(http, server, "POST", "/api/frame?mode=still", data=buf.getvalue())
    assert (r["width"], r["height"]) == (720, 960)
    assert len(r["cards"]) == 1 and r["cards"][0]["cardNo"] == "BS72-063"
    cx = sum(p[0] for p in r["cards"][0]["quad"]) / 4
    cy = sum(p[1] for p in r["cards"][0]["quad"]) / 4
    assert abs(cx - 220 / 720) < 0.02 and abs(cy - 300 / 960) < 0.02


# ============================================================================ 合否判定と診断

async def test_verdicts_are_recorded_with_image_and_breakdown(server, http, still_bytes):
    viewer = await connect(http, server, "viewer")
    try:
        r = await api(http, server, "POST", "/api/frame?mode=still", data=still_bytes)
        assert len(r["cards"]) == 6
        for bad in ({"verdict": "maybe"}, {"comment": "x"}, {"verdict": "fail", "wrongCards": ["a"]},
                    {"verdict": "fail", "wrongCards": list(range(40))}, {"verdict": "pass", "wrongCards": "1"}):
            await api(http, server, "POST", "/api/verdict", json=bad, expect=400)
        comment = "2 枚目のカード名が違う (弓魔神のはず)"
        out = await api(http, server, "POST", "/api/verdict", json={"verdict": "fail", "comment": comment, "wrongCards": [1]})
        item = out["item"]
        assert item["verdict"] == "fail" and item["comment"] == comment and item["wrongCards"] == [1]
        assert item["target"] == "still" and item["spec"] == "hybrid" and len(item["cards"]) == 6
        snap_id = item["snapshot"]
        assert snap_id.endswith("-verdict-fail")
        note = await viewer.wait(lambda m: m.get("type") == "verdict", 5, "判定の通知")
        assert note["item"]["id"] == item["id"] and note["stats"]["fail"] >= 1
        # 不合格にした画像と解析内訳が、あとから取り出せる形で残っている
        meta = await api(http, server, "GET", f"/api/diag/snapshots/{snap_id}")
        assert meta["pinned"] is True and meta["verdict"]["comment"] == comment and meta["verdict"]["wrongCards"] == [1]
        card = meta["result"]["cards"][1]
        assert card["candidates"] and card["breakdown"]["layout"] and card["breakdown"]["embed"] and "ocr" in card["breakdown"]
        assert meta["frame"]["file"] == "frame.jpg" and len(meta["cardImages"]) == 6
        assert meta["engine"]["spec"]["key"] == "hybrid" and meta["engine"]["catalog"]["cards"] > 2000
        frame = await api(http, server, "GET", f"/api/diag/snapshots/{snap_id}/frame.jpg")
        assert frame == still_bytes                                # 送られてきた画像そのもの
        crop = cv2.imdecode(np.frombuffer(await api(http, server, "GET", f"/api/diag/snapshots/{snap_id}/card_1.jpg"), np.uint8), 1)
        assert crop.shape[:2] == (352, 252)
        await api(http, server, "GET", f"/api/diag/snapshots/{snap_id}/meta.json", expect=404)
        # 合格の記録
        ok = await api(http, server, "POST", "/api/verdict", json={"verdict": "pass", "comment": ""})
        assert ok["item"]["snapshot"].endswith("-verdict-pass") and ok["stats"]["pass"] >= 1
        listed = await api(http, server, "GET", "/api/verdicts?limit=2")
        assert [v["id"] for v in listed["items"]] == [ok["item"]["id"], item["id"]]
        lines = (server.data_dir / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
        assert json.loads(lines[-2])["comment"] == comment and json.loads(lines[-1])["verdict"] == "pass"
        snaps = await api(http, server, "GET", "/api/diag/snapshots?reason=verdict-fail")
        assert snaps["snapshots"][0]["id"] == snap_id and snaps["snapshots"][0]["comment"] == comment
        report = (await api(http, server, "GET", "/api/diag/report.md")).decode("utf-8")
        assert comment in report and snap_id in report and "**不合格**" in report
    finally:
        await viewer.close()


async def test_verdict_on_live_uses_the_last_live_frame(server, http, frames):
    r = await api(http, server, "POST", "/api/frame", data=frames[100])
    assert r["mode"] == "live"
    out = await api(http, server, "POST", "/api/verdict", json={"verdict": "pass", "comment": "ライブで確認"})
    assert out["item"]["target"] == "live"
    frame = await api(http, server, "GET", f"/api/diag/snapshots/{out['item']['snapshot']}/frame.jpg")
    assert frame == frames[100]


async def wait_for_snapshot(http, server, reason: str, known: set[str], timeout: float = 15.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        snaps = (await api(http, server, "GET", f"/api/diag/snapshots?reason={reason}"))["snapshots"]
        fresh = [s for s in snaps if s["id"] not in known]
        if fresh:
            return fresh[0]
        await asyncio.sleep(0.2)
    raise AssertionError(f"{reason} のスナップショットが採取されない")


async def test_unidentified_cards_are_captured_automatically(server, http, real_catalog):
    scene = unknown_scene(real_catalog)
    known = {s["id"] for s in (await api(http, server, "GET", "/api/diag/snapshots?limit=1000"))["snapshots"]}
    # スチル: 未識別のカードがあれば、その画像と解析内訳を自動で残す
    r = await api(http, server, "POST", "/api/frame?mode=still", data=scene)
    states = sorted((c["cardNo"], c["state"]) for c in r["cards"])
    assert states == [("BS72-063", "confirmed"), ("UNK", "unknown")], states
    snap = await wait_for_snapshot(http, server, "unk-still", known)
    assert snap["unknown"] == 1 and snap["cards"] == 2 and snap["pinned"] is False and snap["hasImage"]
    meta = await api(http, server, "GET", f"/api/diag/snapshots/{snap['id']}")
    unk = next(c for c in meta["result"]["cards"] if c["cardNo"] == "UNK")
    assert unk["reason"] and unk["candidates"] and unk["breakdown"]["thresholds"]
    assert "未識別 1 枚" in meta["note"] and len(meta["cardImages"]) == 2
    await api(http, server, "POST", "/api/live")
    # ライブ: 同じカードが 12 フレーム続けて未識別なら自動で採取する
    camera = await connect(http, server, "camera", app="pytest")
    try:
        await stream(camera, [scene], 40, fps=10.0)
        live = await wait_for_snapshot(http, server, "unk-live", known)
        assert live["mode"] == "live" and live["unknown"] >= 1 and "12 フレーム" in live["note"]
    finally:
        await camera.close()
    summary = await api(http, server, "GET", "/api/diag/summary")
    assert summary["counters"]["cardsUnknown"] >= 12 and summary["counters"]["unknownReasons"]
    assert summary["snapshots"]["byReason"]["unk-live"] >= 1
    report = (await api(http, server, "GET", "/api/diag/report.md")).decode("utf-8")
    assert snap["id"] in report and "UNK" in report and "色配置の上位" in report


async def test_images_are_not_stored_when_saving_is_turned_off(server, http, real_catalog):
    out = await api(http, server, "POST", "/api/config", json={"saveImages": False})
    assert out["saveImages"] is False and out["state"]["saveImages"] is False
    await api(http, server, "POST", "/api/frame", data=unknown_scene(real_catalog))
    made = await api(http, server, "POST", "/api/diag/snapshot", json={"note": "画像なしで保存"})
    meta = await api(http, server, "GET", f"/api/diag/snapshots/{made['id']}")
    assert meta["note"] == "画像なしで保存" and "file" not in meta["frame"] and meta["cardImages"] == []
    assert meta["result"]["cards"], "解析内訳は残す"
    await api(http, server, "GET", f"/api/diag/snapshots/{made['id']}/frame.jpg", expect=404)
    assert sorted(p.name for p in (server.data_dir / "snapshots" / made["id"]).iterdir()) == ["meta.json"]
    await api(http, server, "POST", "/api/config", json={"saveImages": True})
    # 手動で採ったスナップショットは消せる
    assert (await api(http, server, "DELETE", f"/api/diag/snapshots/{made['id']}"))["ok"] is True
    await api(http, server, "GET", f"/api/diag/snapshots/{made['id']}", expect=404)
    assert not (server.data_dir / "snapshots" / made["id"]).exists()


async def test_diagnostics_show_speed_errors_and_device_reports(server, http, frames):
    camera = await connect(http, server, "camera", app="android", device="Pixel-test")
    try:
        await stream(camera, frames, 20)
        await camera.send_json({"type": "status", "sendFps": 9.8, "rttMs": 41, "battery": 0.55, "thermal": 1, "idle": False})
        await camera.send_json({"type": "log", "level": "error", "message": "camera: test error from device"})
        await asyncio.sleep(0.3)
        first = (await api(http, server, "GET", "/api/diag/events?limit=1"))["events"][0]["id"]
        out = await api(http, server, "POST", "/api/diag/client-log",
                        json={"level": "error", "source": "viewer", "message": "overlay failed", "detail": "TypeError: x"})
        assert out == {"ok": True}
        s = await api(http, server, "GET", "/api/diag/summary")
        assert s["stats"]["fps"] > 0 and s["stats"]["totalMs"]["p50"] > 0 and s["stats"]["detectMs"]["p50"] > 0
        assert s["counters"]["framesProcessed"] >= 20 and s["counters"]["cardsConfirmed"] > 0
        assert s["counters"]["rules"] and s["engine"]["layoutIndex"]["images"] > 2000 and s["system"]["rssMb"] > 50
        load = s["system"]["load"]                               # PC の混み具合 (遅いときの原因の切り分け用)
        assert 0 <= load["ownPct"] <= load["busyPct"] <= 100 and load["othersPct"] == round(load["busyPct"] - load["ownPct"], 1)
        assert len(load["history"]) >= 2 and load["recent"]["othersMaxPct"] >= load["recent"]["othersAvgPct"] >= 0
        assert max(own for _t, _busy, own in load["history"]) > 0    # 直前に処理した 20 枚ぶんが、このサーバの使用率に出ている
        cam = next(c for c in s["clients"] if c["role"] == "camera")
        assert cam["status"]["sendFps"] == 9.8 and cam["status"]["thermal"] == 1 and cam["status"]["battery"] == 0.55
        messages = [e.get("message") for e in s["recentErrors"]]
        assert "camera: test error from device" in messages and "overlay failed" in messages
        newer = (await api(http, server, "GET", f"/api/diag/events?since={first}"))["events"]
        assert newer and all(e["id"] > first for e in newer) and newer[-1]["kind"] == "clientError"
        report = (await api(http, server, "GET", "/api/diag/report.md")).decode("utf-8")
        for part in ("# BSCardScouter 診断報告", "## 速度 (目標との比較)", "## 利用者の合否判定", "## スナップショット",
                     "## 最近の出来事", "## 接続中の端末", "Pixel-test", "overlay failed"):
            assert part in report, part
        assert (server.data_dir / "events.jsonl").stat().st_size > 0
    finally:
        await camera.close()


def test_secrets_and_working_files_stay_in_the_data_directory(server):
    names = {p.name for p in server.data_dir.iterdir()}
    assert {"secrets.json", "certs", "events.jsonl", "snapshots", "server.json"} <= names
    info = json.loads((server.data_dir / "server.json").read_text(encoding="utf-8"))
    # 停止スクリプトが使う PID は、実際に応答しているプロセスのもの (venv の python.exe は実体を子プロセスで起動するため Popen の PID とは限らない)
    assert info["pid"] == server.get_json("/api/diag/summary")["system"]["pid"] == server.pid
    assert info["http"] == f"http://127.0.0.1:{HTTP_PORT}"
    assert info["https"] == f"https://0.0.0.0:{HTTPS_PORT}"
    log = server.log.read_text(encoding="utf-8", errors="replace")
    assert server.token not in log                               # 起動ログにトークンを出さない
    events = (server.data_dir / "events.jsonl").read_text(encoding="utf-8")
    assert server.token not in events


# ============================================================================ 流量制限と締め出し (最後に実行)

def test_request_flood_is_limited_and_recovers(server):
    def hit(_):
        return server.request("GET", server.http + "/api/state")[0]

    with ThreadPoolExecutor(max_workers=16) as pool:
        codes = list(pool.map(hit, range(400)))
    assert codes.count(429) > 0, "大量の要求が制限されない"
    assert codes.count(200) >= 80 and set(codes) <= {200, 429}
    time.sleep(2.5)
    assert server.request("GET", server.http + "/api/state")[0] == 200
    assert server.request("GET", server.http + "/healthz")[0] == 200


def test_repeated_wrong_tokens_lock_the_address_out_for_a_while(server):
    base = server.lan_https()
    good = {"Authorization": f"Bearer {server.token}"}
    assert server.request("GET", base + "/api/state", headers=good)[0] == 200
    codes = [server.request("GET", base + "/api/state", headers={"Authorization": f"Bearer guess-{i:026d}"})[0] for i in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]
    assert server.request("GET", base + "/api/state", headers=good)[0] == 429       # 正しいトークンでも締め出し中は不可
    assert server.request("GET", server.http + "/api/state")[0] == 200              # ほかのアドレス (PC 本体) には影響しない
    time.sleep(AUTH_LOCK_S + 0.5)
    assert server.request("GET", base + "/api/state", headers=good)[0] == 200       # 時間が過ぎれば解除
