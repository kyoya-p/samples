# 🤖 AI生成 (Claude Opus 5.6): HTTP/HTTPS サーバ (標準ライブラリのみ)
from __future__ import annotations

import json
import math
import re
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import cv2

from . import __version__, security
from .catalog import is_card_no
from .detect import DEFAULTS
from .engine import PARAMS, BadImage, Engine, Stale, decode
from .tracker import UNK      # 🤖 AI 追記 (2026-12-29)

MAX_BODY = 24_000_000
MAX_JSON = 100_000                                                                          # 🤖 AI 追記 (2026-12-31)
MAY_BE_ZERO = {"queue_ms", "shot_wait_s", "low_mem_mb", "still_max", "occluded_keep_s"}     # 0 が「使わない・待たない」の意味になる設定
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json"}
CID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

# method, path -> (必要な役割, 関数名, 説明)。/api/diag/schema がこの表をそのまま返す
ROUTES = {
    ("POST", "/api/frame"): ("camera", "frame", "映像1フレーム (本文 JPEG)。?cam=ID&still_ok=1 → 結果・送信間隔・静止画要求"),
    # 🤖 AI 修正 (2026-12-29): shot の受け渡しと、画像1枚分の結果 (cardNo・枠) の返却
    ("POST", "/api/still"): ("camera", "still", "高解像度静止画 (本文 JPEG)。No 印字の OCR に使う。?shot=フレーム応答の shot の値 (自動・端末側の撮影は 0)。戻り値の cards に cardNo・name・quad"),
    ("POST", "/api/telemetry"): ("camera", "telemetry", "端末の状態 JSON (battery, charging, thermal, capture_ms, encode_ms, rtt_ms, errors[])"),
    ("POST", "/api/recognize"): ("viewer", "recognize", "画像1枚を同期認識。?profile=ID。cards[].cardNo は識別不可なら UNK"),
    # 🤖 AI 追記 (2026-12-29): スチルモード
    ("POST", "/api/shot"): ("viewer", "shot", "スチル撮影 {cam}。端末の高解像度静止画 (応答が無ければ押下時の映像フレーム) を認識し終えてから返す。source=still|frame, image=重ね画像の URL"),
    ("GET", "/api/shot.jpg"): ("viewer", "shot_img", "スチルの重ね画像 (次の撮影まで不変)。?cam=ID&id=番号"),
    ("POST", "/api/recognize/overlay"): ("viewer", "recognize_overlay", "同上。戻り値は No を重ねた JPEG"),
    ("GET", "/api/state"): ("viewer", "state", "カメラ別の結果・FPS・所要時間"),
    ("GET", "/api/overlay.jpg"): ("viewer", "overlay", "最新の重ね画像。?cam=ID"),
    ("GET", "/api/overlay.mjpeg"): ("viewer", "mjpeg", "重ね映像。?cam=ID"),
    ("GET", "/api/models"): ("viewer", "models", "モデル構成の一覧と利用可否"),
    ("POST", "/api/model"): ("admin", "set_model", "モデル切替 {id}"),
    ("POST", "/api/correct"): ("viewer", "correct", "No の訂正 {cam, track, gen, no, name?} (track と gen は /api/state の cards の値)。対象が変わっていれば 409。以後の照合にも反映。name は公式名の無い No だけ有効"),
    ("GET", "/api/catalog"): ("viewer", "catalog", "カタログの No 一覧。?q=部分一致"),
    ("GET", "/api/verdicts"): ("viewer", "verdicts", "人間の合否判定の一覧"),
    ("POST", "/api/verdict"): ("viewer", "verdict", "人間の合否判定 {result: pass|fail, comment}"),
    ("GET", "/api/pairing"): ("admin", "pairing", "カメラ端末の接続 URL と QR"),
    ("GET", "/api/diag"): ("admin", "diag", "診断のまとめ: 状態 + 数値から導いた所見 findings[]"),
    ("GET", "/api/diag/schema"): ("admin", "schema", "この API 一覧と調整可能なパラメータ"),
    ("GET", "/api/diag/events"): ("admin", "events", "構造化ログ。?since=seq&level=&event=&limit="),
    ("GET", "/api/diag/tracks"): ("admin", "tracks", "カードごとの識別内訳 (候補・得点・棄却理由・OCR 生文字)。?cam=ID"),
    ("GET", "/api/diag/frame.jpg"): ("admin", "raw", "最新の原画像。?cam=ID&view=raw|mask"),
    # 🤖 AI 追記 (2026-12-28): 情報採取向け診断エンドポイント (最新高解像度静止画・スナップショット一覧)
    ("GET", "/api/diag/still.jpg"): ("admin", "still_img", "最新の高解像度静止画。?cam=ID&view=raw|mask|overlay"),
    ("GET", "/api/diag/card.jpg"): ("admin", "card", "カード切り出し。?cam=ID&slot=N&view=crop|number"),
    ("GET", "/api/diag/snapshots"): ("admin", "snapshots", "採取済み診断スナップショット zip 一覧"),
    ("GET", "/api/diag/params"): ("admin", "params", "現在のパラメータ"),
    ("POST", "/api/diag/params"): ("admin", "set_params", "パラメータ変更 (実行中のみ有効) {name: value}"),
    ("POST", "/api/diag/camera"): ("admin", "camera_cmd", "カメラ端末への指示 {cam, width?, quality?, torch?, still?}。次のフレーム応答で届く"),
    ("POST", "/api/diag/snapshot"): ("admin", "snapshot", "再現用 zip を data/snapshots に保存 {cam, note}"),
    ("POST", "/api/diag/evaluate"): ("admin", "evaluate", "本文画像を全モデルまたは ?profile= で認識し ?expect=No,No.. と比較"),
    ("POST", "/api/diag/reset"): ("admin", "reset", "計測値を初期化"),
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 32

    def __init__(self, addr, app: "App", ctx: ssl.SSLContext | None = None):
        self.app, self.ctx = app, ctx
        self.slots = threading.BoundedSemaphore(48)          # 同時接続の上限
        super().__init__(addr, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(20)
            if self.ctx:                                       # TLS 折衝は接続ごとのスレッドで行う
                try:
                    request = self.ctx.wrap_socket(request, server_side=True)
                except (ssl.SSLError, OSError):
                    self.shutdown_request(request)
                    return
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass


class App:
    def __init__(self, root: Path, engine: Engine, host="0.0.0.0", http_port=8102, https_port=8502, no_auth: bool = False):
        self.root, self.eng = root, engine
        self.no_auth = no_auth
        self.tokens = security.Tokens(root / "data" / "secrets.json")
        self.names = security.own_names()      # 🤖 AI 追記 (2026-12-30): 無認証時に Host として認める名前
        self.web = root / "web"
        self.http_port, self.https_port = http_port, https_port
        self.verdict_file = root / "data" / "verdicts.jsonl"
        # 🤖 AI 追記 (2026-12-30): Fable AuthGuard 参考 — IP 単位の認証失敗ロックアウト (8回/60秒)
        self._auth_lock = threading.Lock()
        self._auth_fail: dict[str, list[float]] = {}
        crt, key, self.fingerprint = security.ensure_cert(root / "data" / "tls")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(crt, key)
        self.http = Server((host, http_port), self)
        self.https = Server((host, https_port), self, ctx)

    def start(self):
        for s in (self.http, self.https):
            threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()

    def stop(self):
        for s in (self.http, self.https):
            s.shutdown(); s.server_close()
        self.eng.close()


class HttpError(Exception):
    def __init__(self, code: int, msg: str):
        self.code, self.msg = code, msg


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "BSCardScouter"
    # 🤖 AI 追記 (2026-12-29): 応答のヘッダと本文が別々に送られ、端末側の遅延 ACK を待って往復時間が延びるのを防ぐ
    disable_nagle_algorithm = True
    wbufsize = 65536
    sys_version = ""

    def log_message(self, *a):
        pass

    @property
    def app(self) -> App:
        return self.server.app

    # ---- 入出力 ----
    # 🤖 AI 追記 (2026-12-30): 無認証時は、別サイトのページへの画像・映像の埋め込みをブラウザに断らせる。http の LAN アドレス宛ての GET には
    # Origin も Sec-Fetch-* も付かず、サーバ側では自分の画面からの要求と区別できないため
    def embed_policy(self) -> dict:
        return {"Cross-Origin-Resource-Policy": "same-origin", "X-Frame-Options": "DENY"} if self.app.no_auth else {}

    def send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        for k, v in {"Content-Type": ctype, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                     "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
                     "Permissions-Policy": "camera=(self), microphone=(), geolocation=()", **self.embed_policy(), **(extra or {})}.items():      # 🤖 AI 修正 (2026-12-30)
            self.send_header(k, v)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()      # 🤖 AI 追記 (2026-12-29): ヘッダと本文をまとめて送信

    def json(self, obj, code=200, extra=None):
        self.send(code, json.dumps(obj, ensure_ascii=False, default=str).encode(), "application/json; charset=utf-8", extra)

    def read_body(self):
        """本文は処理の前に必ず読み切る (残すと同じ接続の次の要求に混ざる)。"""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if self.headers.get("Transfer-Encoding") or n < 0 or n > MAX_BODY:
            raise HttpError(413, f"本文は Content-Length 指定で {MAX_BODY // 1_000_000}MB まで")
        self.raw = self.rfile.read(n) if n else b""
        self.unread = False
        if len(self.raw) != n:
            raise ConnectionError("本文が途中で切れた")

    def discard(self):
        """断る要求の本文は保持せず読み捨てる。読まずに閉じると OS が接続を強制切断し、理由の応答が相手に届かない。"""
        self.close_connection = True
        try:
            left = min(max(int(self.headers.get("Content-Length") or 0), 0), MAX_BODY)
            end = time.time() + 5
            self.connection.settimeout(1)
            while left > 0 and time.time() < end:
                b = self.rfile.read1(min(left, 65536))
                if not b:
                    break
                left -= len(b)
        except (OSError, ValueError):
            pass

    def body(self) -> bytes:
        return self.raw

    def body_json(self) -> dict:
        # 🤖 AI 修正 (2026-12-31): 1e999 (無限大) や不完全な文字が端末の状態に 1 件入ると、/api/state が JSON として壊れて全画面が止まった
        def finite(s):
            if not math.isfinite(float(s)):
                raise ValueError(s)
            return float(s)
        if len(self.raw) > MAX_JSON:                 # 解析すると元の 25 倍ほどのメモリを使う。ログイン前でも送れるため小さく抑える
            raise HttpError(413, "JSON が大きすぎる")
        try:
            j = json.loads(self.body() or b"{}", parse_float=finite, parse_constant=finite, parse_int=lambda s: int(s) if len(s) < 19 else finite("inf"))
            json.dumps(j, ensure_ascii=False).encode()
        except (ValueError, RecursionError) as e:
            raise HttpError(400, "JSON として読めない") from e
        if not isinstance(j, dict):
            raise HttpError(400, "JSON オブジェクトが必要")
        return j

    def auth(self) -> tuple[str | None, bool]:
        # 🤖 AI 追記 (2026-12-30): ローカル専用トークン不要モード時は全エンドポイントを admin 扱いで即時許可
        if self.app.no_auth:
            return "admin", False
        h = self.headers.get("Authorization", "")
        if h.startswith("Bearer "):
            return self.app.tokens.role(h[7:].strip()), False
        # 🤖 AI 修正 (2026-12-31): Cookie は同じ PC の別アプリの分も届く。SimpleCookie は値が JSON の物などがあると全体を捨て、ログイン済みでも 401 になった
        m = re.search(r"(?:^|;)\s*bss=([^;\s]+)", self.headers.get("Cookie", ""))
        return (self.app.tokens.role(m[1]), True) if m else (None, False)

    # ---- 振り分け ----
    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def route(self, method: str):
        u = urlsplit(self.path)
        self.q = {k: v[0] for k, v in parse_qs(u.query).items()}
        self.raw, self.unread = b"", bool(self.headers.get("Content-Length", "0") != "0" or self.headers.get("Transfer-Encoding"))
        try:
            # 🤖 AI 修正 (2026-12-30): 無認証時は、別サイトのページがブラウザに送らせた要求を本文の処理前に断る (App・curl・自分の画面は通す)
            if self.app.no_auth and (why := security.foreign(method, u.path, "https" if self.server.ctx else "http", self.headers, self.app.names)):
                raise HttpError(403, why)
            if (method, u.path) == ("POST", "/api/login"):
                self.read_body()
                return self.login()
            if (method, u.path) == ("GET", "/api/health"):
                return self.json({"ok": True, "version": __version__})
            r = ROUTES.get((method, u.path))
            if r is None:
                if method == "GET" and not u.path.startswith("/api/"):
                    return self.static(u.path)
                raise HttpError(404, "該当なし")
            role, cookie = self.auth()
            if not security.allowed(role, r[0]):
                raise HttpError(401 if role is None else 403, f"権限不足 ({r[0]} が必要)")
            if method == "POST" and cookie and self.headers.get("X-BSS") != "1":     # 他サイトからの送信を拒否
                raise HttpError(403, "X-BSS ヘッダが必要")
            if self.unread:
                self.read_body()
            getattr(self, "h_" + r[1])()
        except HttpError as e:
            self.fail(e.code, e.msg)
        except BadImage as e:
            self.fail(400, str(e))
        except Stale as e:
            self.fail(409, str(e))
        except KeyError as e:
            self.fail(404, f"対象なし: {e}")
        except (ConnectionError, TimeoutError, ssl.SSLError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001
            if self.app.eng.stopping.is_set():            # 🤖 AI 追記 (2026-12-31): 終了の途中に届いた要求は、不具合として記録しない
                return self.fail(503, "認識App の終了中")
            self.app.eng.log("error", "http_error", path=u.path, error=f"{type(e).__name__}: {e}")
            self.fail(500, "内部エラー (events を参照)")

    @staticmethod
    def whole(src: dict, key: str, default: int) -> int:
        """🤖 AI 追記 (2026-12-31): 整数の指定。数値でなければ 400 (従来は 500)。"""
        try:
            return int(src.get(key, default))
        except (TypeError, ValueError, OverflowError) as e:
            raise HttpError(400, f"{key} は整数で指定") from e

    def fail(self, code, msg):
        if self.unread:
            self.discard()
        try:
            self.json({"error": msg}, code)
        except OSError:
            self.close_connection = True

    def static(self, path: str):
        if self.app.no_auth and path == "/login":
            path = "/"
        name = {"/": "index.html", "/camera": "camera.html", "/login": "login.html"}.get(path, path.lstrip("/"))
        f = (self.app.web / name).resolve()
        if f.parent != self.app.web.resolve() or not f.is_file() or f.suffix not in MIME:
            raise HttpError(404, "該当なし")
        self.send(200, f.read_bytes(), MIME[f.suffix])

    def login(self):
        # 🤖 AI 追記 (2026-12-30): Fable AuthGuard 参考 — 連続失敗 IP を一時ロック (429)
        ip = self.client_address[0]
        now = time.time()
        with self.app._auth_lock:
            fails = [ts for ts in self.app._auth_fail.get(ip, []) if now - ts < 60.0]
            self.app._auth_fail[ip] = fails
            if len(fails) >= 8:
                raise HttpError(429, "認証失敗が続いたため一時制限中")
        t = str(self.body_json().get("token", ""))
        role = self.app.tokens.role(t)
        if not role:
            with self.app._auth_lock:
                self.app._auth_fail.setdefault(ip, []).append(time.time())
            time.sleep(0.2)
            raise HttpError(401, "トークンが違う")
        with self.app._auth_lock:
            self.app._auth_fail.pop(ip, None)
        sec = "; Secure" if self.server.ctx else ""
        self.json({"role": role}, extra={"Set-Cookie": f"bss={t}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000{sec}"})

    # ---- 共通 ----
    def cid(self, default="cam1") -> str:
        c = self.q.get("cam", default)
        if not CID.match(c):
            raise HttpError(400, "cam が不正")
        return c

    def one_cam(self) -> str:
        """?cam 省略時は最後に受信したカメラ。"""
        if "cam" in self.q:
            return self.cid()
        cams = self.app.eng.cams
        if not cams:
            raise HttpError(404, "カメラ未接続")
        return max(cams, key=lambda k: cams[k].ts)

    def jpeg(self, img, q=88):
        self.send(200, cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes(), "image/jpeg")

    # ---- カメラ ----
    def h_frame(self):
        c = self.cid()
        self.app.eng.cam(c).still_ok = self.q.get("still_ok") == "1"
        self.json(self.app.eng.submit_frame(c, self.body()))

    def h_still(self):
        c = self.cid()
        cam = self.app.eng.cam(c)
        # 🤖 AI 修正 (2026-12-29/30): Fable server.py 参考 — スチル処理優先フラグ + 2400px 上限展開縮小
        with cam.shot_lock:
            cam.still_busy += 1                      # 🤖 AI 修正 (2026-12-31): 自動の静止画と利用者のスチルが重なるため件数で数える
        shot = None
        try:
            img = decode(self.body(), max_long=2400)
            shot = self.app.eng.claim_shot(c, self.q.get("shot"))
            if shot is None and self.q.get("manual") == "1":
                shot = self.app.eng.new_manual_shot(c, img)
            r = self.app.eng.recognize(img, camera=c, shot=shot)
        finally:
            with cam.shot_lock:
                cam.still_busy -= 1
            if shot:
                shot.done.set()
        self.app.eng.log("info", "still", camera=c, size=r["size"], nos=[x["cardNo"] for x in r["cards"]], ms=r["ms"]["total"], shot=shot.id if shot else 0)
        self.json({k: r[k] for k in ("count", "size", "ms")} | {"shot": shot.id if shot else 0, "cards": [{k: x[k] for k in ("slot", "cardNo", "no", "name", "status", "quad")} for x in r["cards"]]})

    def h_telemetry(self):
        j = self.body_json()
        c = self.app.eng.cams.get(self.cid())        # 🤖 AI 修正 (2026-12-31): 映像を送っていないカメラを作らない (期限切れにならず残った)
        num = ("battery", "thermal", "capture_ms", "encode_ms", "rtt_ms", "fps", "width", "height", "dropped", "temp_c", "free_mb")
        t = {k: float(j[k]) for k in num if isinstance(j.get(k), (int, float))}
        t.update({k: bool(j[k]) for k in ("charging", "torch", "power_save") if k in j})
        t.update({k: str(j[k])[:120] for k in ("device", "os", "app", "kind") if k in j})
        t["at"] = round(time.time(), 1)
        if c:
            c.telemetry = t
        for e in (j["errors"] if isinstance(j.get("errors"), list) else [])[:10]:
            self.app.eng.log("warn", "camera_error", camera=self.cid(), error=str(e)[:300])
        self.json({"ok": True})

    # ---- 利用者 ----
    def h_recognize(self):
        self.json(self.app.eng.recognize(decode(self.body(), max_long=2400), self.q.get("profile")))

    # 🤖 AI 追記 (2026-12-29): PC 画面のスチル撮影
    def h_shot(self):
        self.q["cam"] = str(self.body_json().get("cam") or "") or self.one_cam()
        c = self.cid()
        s = self.app.eng.shoot(c)
        self.json({"id": s.id, "at": s.at, "cam": c, "source": s.source, "image": f"/api/shot.jpg?cam={c}&id={s.id}", "waited_ms": round((time.time() - s.at) * 1e3),
                   **{k: s.res[k] for k in ("profile", "count", "size", "ms", "cards")}})

    def h_shot_img(self):
        s = self.app.eng.cams[self.one_cam()].shot
        if s is None or not s.jpg or self.q.get("id", str(s.id)) != str(s.id):
            raise HttpError(404, "スチルなし")
        self.send(200, s.jpg, "image/jpeg")

    def h_recognize_overlay(self):
        from . import overlay
        img = decode(self.body(), max_long=2400)      # 🤖 AI 修正 (2026-12-31): /api/recognize と同じ大きさで認識する
        r = self.app.eng.recognize(img, self.q.get("profile"))
        self.jpeg(overlay.draw(img, r["cards"], 1600))

    def h_state(self):
        self.json(self.app.eng.state())

    def h_overlay(self):
        b = self.app.eng.overlay_jpeg(self.one_cam())
        if not b:
            raise HttpError(404, "フレーム未受信")
        self.send(200, b, "image/jpeg")

    def h_mjpeg(self):
        c = self.app.eng.cams[self.one_cam()]        # 🤖 AI 修正 (2026-12-31): 見る側の指定でカメラを作らない
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=bss")
        self.send_header("Cache-Control", "no-store"); self.send_header("Connection", "close")
        for k, v in self.embed_policy().items():      # 🤖 AI 追記 (2026-12-30)
            self.send_header(k, v)
        self.end_headers()
        last = -1
        while not self.app.eng.stopping.is_set():
            with c.cond:
                c.cond.wait_for(lambda: c.frame_id != last or self.app.eng.stopping.is_set(), timeout=5)
            if c.frame_id == last:
                if time.time() - c.ts > 60:
                    return
                continue
            last = c.frame_id
            b = self.app.eng.overlay_jpeg(c.id, 75, 1100)
            if b:
                self.wfile.write(b"--bss\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(b)).encode() + b"\r\n\r\n" + b + b"\r\n")
                self.wfile.flush()      # 🤖 AI 追記 (2026-12-29): 送信バッファに溜めない

    def h_models(self):
        self.json(self.app.eng.models())

    def h_set_model(self):
        self.app.eng.set_profile(str(self.body_json().get("id")))
        self.json(self.app.eng.models())

    def h_correct(self):
        j = self.body_json()
        no = str(j.get("no", "")).strip().upper()
        if not is_card_no(no):
            raise HttpError(400, "カードNo の形式が不正 (例 26RBS01-039, BS72-CX03)")
        self.q["cam"] = str(j.get("cam", ""))
        self.json(self.app.eng.correct(self.cid(), self.whole(j, "track", -1), self.whole(j, "gen", -1), no, " ".join(str(j.get("name") or "").split())[:60]))

    def h_catalog(self):
        # 🤖 AI 修正 (2026-12-28): 学習分の空名が公式名を上書きしないよう catalog 側で検索
        c = self.app.eng.catalog
        self.json({"total": len(c), "items": [{"no": k, "name": v} for k, v in c.search(self.q.get("q", ""))]})

    def h_verdicts(self):
        # 🤖 AI 修正 (2026-12-31): splitlines はコメント中の U+2028 などでも区切り、書きかけの行も含めて 1 行でも読めないと 500 になった
        f, items = self.app.verdict_file, []
        for x in f.read_text("utf-8", errors="replace").split("\n") if f.exists() else []:
            try:
                items.append(json.loads(x))
            except ValueError:
                pass
        self.json({"items": items[-50:]})

    def h_verdict(self):
        j = self.body_json()
        if j.get("result") not in ("pass", "fail"):
            raise HttpError(400, "result は pass または fail")
        st = self.app.eng.state()
        rec = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "result": j["result"], "comment": str(j.get("comment", ""))[:1000],
               "profile": st["profile"], "stages_ms": st["metrics"]["stages_ms"],
               # 🤖 AI 修正 (2026-12-29): 識別不可は UNK で記録
               "cameras": {k: {"fps": v["fps_processed"], "nos": [c["cardNo"] for c in v["cards"]]} for k, v in st["cameras"].items()}}
        # 🤖 AI 追記 (2026-12-28): 不合格(fail)報告時に稼働中カメラの診断スナップショット(原画像・12MP静止画・ROI・ログ)を自動採取
        if rec["result"] == "fail":
            snaps = []
            for cid in list(self.app.eng.cams.keys()):
                try:
                    snaps.append(self.app.eng.snapshot(cid, f"verdict_fail: {rec['comment']}").name)
                except Exception:  # noqa: BLE001
                    pass
            if snaps:
                rec["snapshots"] = snaps
        with self.app.verdict_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.app.eng.log("info", "verdict", result=rec["result"], comment=rec["comment"], snapshots=rec.get("snapshots", []))
        self.json(rec)

    def h_pairing(self):
        a = self.app
        ip = self.q.get("ip") or next(iter(security.lan_ips()), "127.0.0.1")
        if a.no_auth:
            web = f"https://{ip}:{a.https_port}/camera"
            # 🤖 AI 修正 (2026-12-30): t が無いと App が QR を拒否するため、秘密ではない固定の文字列を入れる
            app = f"bscouter://pair?h={ip}&p={a.https_port}&t={security.NO_AUTH_TOKEN}&fp={a.fingerprint}"
        else:
            tok = quote(a.tokens.t["camera"])
            web = f"https://{ip}:{a.https_port}/camera#t={tok}"
            app = f"bscouter://pair?h={ip}&p={a.https_port}&t={tok}&fp={a.fingerprint}"
        if self.q.get("qr") in ("web", "app"):
            m = cv2.QRCodeEncoder.create().encode(web if self.q["qr"] == "web" else app)
            m = cv2.copyMakeBorder(m, 3, 3, 3, 3, cv2.BORDER_CONSTANT, value=255)
            m = cv2.resize(m, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST)
            return self.send(200, cv2.imencode(".png", m)[1].tobytes(), "image/png")
        self.json({"web": web, "app": app, "ips": security.lan_ips(), "fingerprint": a.fingerprint})

    # ---- 診断 ----
    def h_diag(self):
        self.json(self.app.eng.diagnosis())

    def h_schema(self):
        self.json({"auth": "Authorization: Bearer <data/secrets.json の admin>",
                   "endpoints": [{"method": m, "path": p, "role": r[0], "desc": r[2]} for (m, p), r in ROUTES.items()],
                   "params": {"engine": PARAMS, "detector": DEFAULTS}})

    def h_events(self):
        self.json({"events": self.app.eng.log.query(self.whole(self.q, "since", 0), self.q.get("level"), self.q.get("event"),
                                                    min(self.whole(self.q, "limit", 200), 800))})

    def h_tracks(self):
        c = self.app.eng.cams[self.one_cam()]
        live = {x["track"]: x for x in c.cards}
        self.json({"camera": c.id, "cards": [{**x, "decision": c.decisions.get(t)} for t, x in live.items()],
                   "detector": {k: v for k, v in c.det.last.items() if k != "mask"}})

    def h_raw(self):
        c = self.app.eng.cams[self.one_cam()]
        if c.frame is None:
            raise HttpError(404, "フレーム未受信")
        if self.q.get("view") == "mask":
            from .detect import Detector
            d = Detector(self.app.eng.det_params); d.detect(c.frame, debug=True)
            return self.jpeg(d.last["mask"])
        self.jpeg(c.frame, 92)

    def h_still_img(self):
        """🤖 AI 追記 (2026-12-28): 最新の高解像度静止画 (raw / mask / overlay) を返す。"""
        c = self.app.eng.cams[self.one_cam()]
        if c.still_img is None:
            raise HttpError(404, "高解像度静止画未受信")
        view = self.q.get("view", "raw")
        if view == "mask":
            from .detect import Detector
            d = Detector(self.app.eng.det_params); d.detect(c.still_img, debug=True)
            return self.jpeg(d.last["mask"])
        if view == "overlay":
            from . import overlay
            s_cards = (c.still_res or {}).get("cards") or []
            return self.jpeg(overlay.draw(c.still_img, s_cards, 1600), 90)
        self.jpeg(c.still_img, 92)

    def h_snapshots(self):
        """🤖 AI 追記 (2026-12-28): 自動・手動採取した診断スナップショット zip 一覧を返す。"""
        import zipfile
        d = self.app.eng.root / "data" / "snapshots"
        items = []
        if d.exists():
            for p in sorted(d.glob("*.zip"), reverse=True)[:40]:      # 🤖 AI 修正 (2026-12-31): 自動 20 件 + 利用者の操作 20 件
                try:
                    with zipfile.ZipFile(p, "r") as z:
                        names = z.namelist()
                except Exception:  # noqa: BLE001
                    names = []
                items.append({"file": p.name, "bytes": p.stat().st_size, "mtime": round(p.stat().st_mtime, 1), "entries": names})
        self.json({"items": items})

    def h_card(self):
        im = self.app.eng.card_image(self.one_cam(), self.whole(self.q, "slot", 1), self.q.get("view", "crop"))
        if im is None:
            raise HttpError(404, "カードなし")
        self.jpeg(im, 92)

    def h_params(self):
        self.json({"engine": self.app.eng.params, "detector": self.app.eng.det_params})

    # 🤖 AI 修正 (2026-12-31): 0 を受け付けて以後の全フレームが 500 になった。1 件でも誤りがあれば何も変えない
    def h_set_params(self):
        e, new = self.app.eng, {}
        num = lambda x: type(x) in (int, float)  # noqa: E731
        for k, v in self.body_json().items():
            cur, base = next(((c, b[k]) for c, b in ((e.params, PARAMS), (e.det_params, DEFAULTS)) if k in b), (None, None))
            if cur is None:
                raise HttpError(400, f"未知のパラメータ: {k}")
            if not (num(base) and num(v) or type(v) is type(base)):
                raise HttpError(400, f"{k}: 型が違う")
            if type(base) is not bool and not (v == 0 and k in MAY_BE_ZERO) and (v == [] or any(not num(x) or x <= 0 for x in (v if isinstance(v, list) else [v]))):
                raise HttpError(400, f"{k}: 値が範囲外")
            new[k] = cur, v
        for k, (cur, v) in new.items():
            cur[k] = v
        done = {k: v for k, (_, v) in new.items()}
        for c in e.cams.values():
            c.det.p.update(e.det_params)
        e.log("info", "params", **done)
        self.json({"changed": done})

    def h_camera_cmd(self):
        j = self.body_json()
        self.q["cam"] = str(j.pop("cam", "")) or self.one_cam()
        lim = {"width": (320, 3840), "quality": (30, 95)}
        cmd = {k: int(min(max(j[k], a), b)) for k, (a, b) in lim.items() if isinstance(j.get(k), (int, float))}
        cmd.update({k: bool(j[k]) for k in ("torch", "still") if k in j})
        self.app.eng.cams[self.cid()].command = dict(cmd)
        self.app.eng.log("info", "camera_command", camera=self.q["cam"], **cmd)
        self.json({"queued": cmd})

    def h_snapshot(self):
        j = self.body_json()
        if j.get("cam"):
            self.q["cam"] = str(j["cam"])
        self.json({"file": str(self.app.eng.snapshot(self.one_cam(), str(j.get("note", ""))[:300]))})

    def h_evaluate(self):
        img = decode(self.body(), max_long=2400)      # 🤖 AI 修正 (2026-12-31): /api/recognize と同じ大きさで認識する
        exp = [x for x in self.q.get("expect", "").upper().split(",") if x]
        out = []
        for p in self.app.eng.models()["profiles"]:
            if (self.q.get("profile") and p["id"] != self.q["profile"]) or not p["available"]:
                continue
            r = self.app.eng.recognize(img, p["id"])
            nos = [c["no"] for c in r["cards"]]
            # 🤖 AI 修正 (2026-12-29): 識別不可は UNK で返す
            out.append({"profile": p["id"], "nos": [n or UNK for n in nos], "ms": r["ms"], "detected": r["count"],
                        **({"correct": sum(n in exp for n in nos if n), "wrong": [n for n in nos if n and n not in exp],
                            "missing": [n for n in exp if n not in nos]} if exp else {})})
        self.json({"expect": exp, "results": out})

    def h_reset(self):
        self.app.eng.metrics.reset()
        self.json({"ok": True})
