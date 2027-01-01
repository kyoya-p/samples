# 🤖 AI生成 (Claude Opus 5.6): HTTP/HTTPS 層の試験 (127.0.0.1 の空きポートを使用)
import http.client
import ipaddress      # 🤖 AI 追記 (2026-12-30)
import json
import shutil
import socket
import ssl
import sys
import threading      # 🤖 AI 追記 (2026-12-29)
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch      # 🤖 AI 追記 (2026-12-31)
from urllib.parse import unquote_plus, urlsplit      # 🤖 AI 追記 (2026-12-30)

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bscouter.catalog import Catalog, features_from_card  # noqa: E402
from bscouter.engine import Engine  # noqa: E402
from bscouter.httpd import ROUTES, App  # noqa: E402
from tests.test_core import GRID, card, scene  # noqa: E402



# 🤖 AI 修正 (2026-12-28): Windows では 0.0.0.0:8102 で稼働中でも 127.0.0.1:8102 を開けてしまい、
# 稼働中サーバを見ている PC 画面の通信を試験側が横取りするため、固定ポートをやめて空きポートを使う
def _free_ports(n=2):
    ss = [socket.socket() for _ in range(n)]
    try:
        for s in ss:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in ss]
    finally:
        for s in ss:
            s.close()


HP, SP = _free_ports()


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory(); d = cls.d = Path(cls.tmp.name)
        shutil.copytree(ROOT / "config", d / "config"); shutil.copytree(ROOT / "web", d / "web"); (d / "data/catalog").mkdir(parents=True)
        Catalog.save_npz(d / "data/catalog/T.npz", [(f"BS01-{i:03d}", f"card{i}", *features_from_card(card(i))) for i in range(1, 9)])
        cls.eng = Engine(d); cls.eng.set_profile("visual")
        cls.app = App(d, cls.eng, "127.0.0.1", HP, SP); cls.app.start(); cls.tok = cls.app.tokens.t
        cls.jpg = cv2.imencode(".jpg", scene([card(1), card(2)], GRID[:2])[0])[1].tobytes()

    @classmethod
    def tearDownClass(cls):
        cls.app.stop(); cls.tmp.cleanup()

    def req(self, m, p, body=None, role=None, headers=None, conn=None):
        c = conn or http.client.HTTPConnection("127.0.0.1", HP, timeout=20)
        h = dict(headers or {})
        if role:
            h["Authorization"] = "Bearer " + self.tok[role]
        c.request(m, p, json.dumps(body) if isinstance(body, dict) else body, h)
        r = c.getresponse(); d = r.read()
        if conn is None:
            c.close()
        return r.status, (json.loads(d) if "json" in r.headers.get("Content-Type", "") else d), r.headers

    def test_every_route_requires_role(self):
        lv = {"camera": 0, "viewer": 1, "admin": 2}
        for (m, p), (need, *_) in ROUTES.items():
            with self.subTest(p=p):
                self.assertEqual(self.req(m, p, b"{}" if m == "POST" else None)[0], 401)
                self.assertEqual(self.req(m, p, b"{}" if m == "POST" else None, headers={"Authorization": "Bearer x"})[0], 401)
                for r in lv:
                    if lv[r] < lv[need]:
                        self.assertEqual(self.req(m, p, b"{}" if m == "POST" else None, r)[0], 403)

    def test_cookie_and_csrf(self):
        s, j, h = self.req("POST", "/api/login", {"token": self.tok["viewer"]})
        self.assertEqual((s, j["role"]), (200, "viewer"))
        ck = h["Set-Cookie"]; self.assertIn("HttpOnly", ck); self.assertIn("SameSite=Strict", ck)
        ck = ck.split(";")[0]
        self.assertEqual(self.req("GET", "/api/state", headers={"Cookie": ck})[0], 200)
        for other in ('theme={"dark":true}', "a[]=1", 'user="2|1:0|10:17"', "xbss=1"):      # 🤖 AI 追記 (2026-12-31): 同じ PC の別アプリの Cookie も一緒に届く
            self.assertEqual(self.req("GET", "/api/state", headers={"Cookie": f"{other}; {ck}"})[0], 200, other)
        v = {"result": "pass", "comment": "t"}
        self.assertEqual(self.req("POST", "/api/verdict", v, headers={"Cookie": ck})[0], 403)
        self.assertEqual(self.req("POST", "/api/verdict", v, headers={"Cookie": ck, "X-BSS": "1"})[0], 200)
        self.assertEqual(self.req("GET", "/api/verdicts", role="viewer")[1]["items"][-1]["result"], "pass")
        self.assertEqual(self.req("POST", "/api/login", {"token": "bad"})[0], 401)

    def test_static_and_traversal(self):
        for p in ("/", "/login", "/camera", "/app.js", "/style.css"):
            s, _, h = self.req("GET", p); self.assertEqual(s, 200); self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        for p in ("/../data/secrets.json", "/..%2fdata%2fsecrets.json", "/data/secrets.json", "/..\\data\\secrets.json", "/config/models.json", "/C:/Windows/win.ini"):
            with self.subTest(p=p):
                self.assertEqual(self.req("GET", p)[0], 404)

    def test_bad_bodies(self):
        self.assertEqual(self.req("POST", "/api/frame", b"not an image", "camera")[0], 400)
        self.assertEqual(self.req("POST", "/api/frame?cam=../x", self.jpg, "camera")[0], 400)
        self.assertEqual(self.req("POST", "/api/model", b"[1]", "admin")[0], 400)
        self.assertEqual(self.req("POST", "/api/model", {"id": "none"}, "admin")[0], 404)
        self.assertEqual(self.req("POST", "/api/diag/params", {"min_sim": "x"}, "admin")[0], 400)
        self.assertEqual(self.req("POST", "/api/diag/params", {"nope": 1}, "admin")[0], 400)
        big = cv2.imencode(".png", np.zeros((9000, 9000), np.uint8))[1].tobytes()      # 小さいファイルだが展開すると巨大
        self.assertEqual(self.req("POST", "/api/recognize", big, "viewer")[0], 400)
        for head in (b"Content-Length: 999999999", b"Content-Length: -5", b"Transfer-Encoding: chunked"):
            with socket.create_connection(("127.0.0.1", HP), 10) as k:
                k.sendall(b"POST /api/frame HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer " + self.tok["camera"].encode() + b"\r\n" + head + b"\r\n\r\n")
                self.assertIn(b" 413 ", k.recv(200))

    def test_keepalive_is_not_desynced(self):
        c = http.client.HTTPConnection("127.0.0.1", HP, timeout=20)
        for _ in range(3):
            self.assertEqual(self.req("POST", "/api/diag/reset", b"GET /x HTTP/1.1\r\n\r\n", "admin", conn=c)[0], 200)
            self.assertEqual(self.req("GET", "/api/state", role="viewer", conn=c)[0], 200)
        self.assertEqual(self.req("POST", "/api/diag/reset", b"zzz", "viewer", conn=c)[2]["Connection"], "close")

    def test_tls_live_overlay_and_diag(self):
        ctx = ssl.create_default_context(cafile=str(self.d / "data/tls/server.crt"))
        c = http.client.HTTPSConnection("127.0.0.1", SP, timeout=20, context=ctx)
        t = time.time()
        while time.time() - t < 10:
            s, r, _ = self.req("POST", "/api/frame?cam=c1", self.jpg, "camera", conn=c); self.assertEqual(s, 200)
            if len(r["cards"]) == 2 and all(x["no"] for x in r["cards"]):
                break
            time.sleep(0.05)
        self.assertEqual([x["no"] for x in r["cards"]], ["BS01-001", "BS01-002"])
        # 🤖 AI 追記 (2026-12-31): 整数でない指定は 400 (従来は 500 と error の記録)。終了の途中に届いた要求は 503 で、error を記録しない
        for m, p, b in (("GET", "/api/diag/events?since=x", None), ("GET", "/api/diag/events?limit=1e3", None), ("GET", "/api/diag/card.jpg?slot=x", None),
                        ("POST", "/api/correct", {"cam": "c1", "track": "x", "gen": 0, "no": "BS01-001"}), ("POST", "/api/correct", {"cam": "c1", "track": 1, "gen": [1], "no": "BS01-001"})):
            self.assertEqual(self.req(m, p, b, "admin")[0], 400, p)
        errors = lambda: len(self.eng.log.query(0, "error", "http_error", 800))      # noqa: E731
        n, gone = errors(), threading.Event(); gone.set()
        with patch.object(self.eng, "submit_frame", side_effect=RuntimeError("cannot schedule new futures after shutdown")):
            self.assertEqual((self.req("POST", "/api/frame?cam=c2", self.jpg, "camera")[0], errors()), (500, n + 1))
            with patch.object(self.eng, "stopping", gone):
                self.assertEqual((self.req("POST", "/api/frame?cam=c2", self.jpg, "camera")[0], errors()), (503, n + 1))
        for p in ("/api/overlay.jpg", "/api/diag/frame.jpg", "/api/diag/frame.jpg?view=mask", "/api/diag/card.jpg?slot=2", "/api/diag/card.jpg?slot=1&view=number"):
            s, d, _ = self.req("GET", p, role="admin"); self.assertEqual((s, d[:2]), (200, b"\xff\xd8"), p)
        s, j, _ = self.req("GET", "/api/diag/tracks", role="admin"); self.assertEqual(j["cards"][0]["decision"]["stages"][0]["stage"], "visual")
        self.assertIn("findings", self.req("GET", "/api/diag", role="admin")[1])
        self.assertEqual(len(self.req("GET", "/api/diag/schema", role="admin")[1]["endpoints"]), len(ROUTES))
        self.assertTrue(any(e["event"] == "identified" for e in self.req("GET", "/api/diag/events", role="admin")[1]["events"]))
        self.assertEqual(self.req("POST", "/api/diag/camera", {"cam": "c1", "width": 99999, "torch": True}, "admin")[1]["queued"], {"width": 3840, "torch": True})
        self.assertEqual(self.req("POST", "/api/frame?cam=c1", self.jpg, "camera")[1]["command"], {"width": 3840, "torch": True})
        self.assertEqual(self.req("POST", "/api/frame?cam=c1", self.jpg, "camera")[1]["command"], {})
        s, e, _ = self.req("POST", "/api/diag/evaluate?profile=visual&expect=BS01-001,BS01-009", self.jpg, "admin")
        self.assertEqual((e["results"][0]["correct"], e["results"][0]["wrong"], e["results"][0]["missing"]), (1, ["BS01-002"], ["BS01-009"]))
        c.close()
        big = self.req("POST", "/api/frame", b"x" * 8_000_000, headers={"Authorization": "Bearer bad"})       # 大きい本文でも理由が届く
        self.assertEqual(big[0], 401)
        m = http.client.HTTPConnection("127.0.0.1", HP, timeout=10)
        m.request("GET", "/api/overlay.mjpeg?cam=c1", headers={"Authorization": "Bearer " + self.tok["viewer"]}); r = m.getresponse()
        self.assertTrue(r.read(60).startswith(b"--bss\r\nContent-Type: image/jpeg")); r.close(); m.close()

    def test_pairing_qr(self):
        s, j, _ = self.req("GET", "/api/pairing?ip=192.168.0.9", role="admin")
        self.assertTrue(j["app"].startswith(f"bscouter://pair?h=192.168.0.9&p={SP}&t=")); self.assertIn(self.tok["camera"], j["web"])
        for k in ("web", "app"):                      # 🤖 AI 修正 (2026-12-31): 同じ描き方の QR 144 個のうち、QRCodeDetector は 3 個を読めず、Aruco 版は全て読めた
            s, d, _ = self.req("GET", f"/api/pairing?ip=192.168.0.9&qr={k}", role="admin")
            self.assertEqual(cv2.QRCodeDetectorAruco().detectAndDecode(cv2.imdecode(np.frombuffer(d, np.uint8), 1))[0], j[k])

    # 🤖 AI 追記 (2026-12-28): カード名の配信 (フレーム応答・状態・静止画・画像認識・訂正・候補検索)
    def test_card_names_are_delivered(self):
        t = time.time()
        while time.time() - t < 10:
            r = self.req("POST", "/api/frame?cam=c3", self.jpg, "camera")[1]
            if len(r["cards"]) == 2 and all(x["no"] for x in r["cards"]):
                break
            time.sleep(0.05)
        want = ["card1", "card2"]
        self.assertEqual([x["name"] for x in r["cards"]], want)
        self.assertEqual([x["name"] for x in self.req("GET", "/api/state", role="viewer")[1]["cameras"]["c3"]["cards"]], want)
        self.assertEqual([x["name"] for x in self.req("POST", "/api/still?cam=c3", self.jpg, "camera")[1]["cards"]], want)
        self.assertEqual([x["name"] for x in self.req("POST", "/api/recognize", self.jpg, "viewer")[1]["cards"]], want)
        c = self.req("GET", "/api/state", role="viewer")[1]["cameras"]["c3"]["cards"][1]
        self.addCleanup(lambda: ((self.d / "data/catalog/learned.npz").unlink(), self.eng.catalog.load()))      # 🤖 AI 追記 (2026-12-31): 訂正が以後の照合に効くようになったため、他のテストへ残さない
        s, j, _ = self.req("POST", "/api/correct", {"cam": "c3", "track": c["track"], "gen": c["gen"], "no": "bs99-001", "name": "  手入力\n の名 "}, "viewer")
        self.assertEqual((s, j["no"], j["name"]), (200, "BS99-001", "手入力 の名"))
        self.assertEqual(self.req("POST", "/api/frame?cam=c3", self.jpg, "camera")[1]["cards"][1]["name"], "手入力 の名")
        self.assertIn({"no": "BS99-001", "name": "手入力 の名"}, self.req("GET", "/api/catalog?q=bs99", role="viewer")[1]["items"])

    # 🤖 AI 追記 (2026-12-28): POST /api/verdict (fail) 時の自動スナップショット採取・新規診断API検証
    def test_verdict_fail_auto_snapshot_and_still_diag(self):
        self.assertEqual(self.req("POST", "/api/frame?cam=c2", self.jpg, "camera")[0], 200)
        self.assertEqual(self.req("POST", "/api/still?cam=c2", self.jpg, "camera")[0], 200)
        s, j, _ = self.req("POST", "/api/verdict", {"result": "fail", "comment": "auto_snap_test"}, "viewer")
        self.assertEqual(s, 200)
        self.assertTrue(j.get("snapshots"), "fail verdict must attach auto-captured snapshot zip names")
        for view in ("raw", "mask", "overlay"):
            st, data, _ = self.req("GET", f"/api/diag/still.jpg?cam=c2&view={view}", role="admin")
            self.assertEqual((st, data[:2]), (200, b"\xff\xd8"), view)
        st, listing, _ = self.req("GET", "/api/diag/snapshots", role="admin")
        self.assertEqual(st, 200)
        c2_snap = next(f for f in j["snapshots"] if "-c2-" in f)
        names = [it["file"] for it in listing["items"]]
        self.assertIn(c2_snap, names)
        top_entries = set(next(it["entries"] for it in listing["items"] if it["file"] == c2_snap))
        self.assertTrue({"frame.jpg", "still.jpg", "still_mask.png", "state.json"}.issubset(top_entries))

    # 🤖 AI 追記 (2026-12-29): app.md の cardNo (識別不可は UNK) とスチルモード
    def unk_jpg(self):
        """1枚目は登録済み、2枚目はカタログに無いカード。"""
        return cv2.imencode(".jpg", scene([card(1), card(777)], GRID[:2])[0])[1].tobytes()

    def live(self, cam, jpg, cond, still_ok=0):
        t = time.time()
        while time.time() - t < 12:
            r = self.req("POST", f"/api/frame?cam={cam}&still_ok={still_ok}", jpg, "camera")[1]
            if cond(r["cards"]):
                return r
            time.sleep(0.05)
        self.fail(f"時間内に成立しない: {r['cards']}")

    def test_card_no_is_unk_everywhere(self):
        jpg, want = self.unk_jpg(), ["BS01-001", "UNK"]
        got = lambda cards: [c["cardNo"] for c in cards]  # noqa: E731
        r = self.live("u1", jpg, lambda c: len(c) == 2 and c[0]["no"] and c[1]["status"] == "unknown")
        self.assertEqual(got(r["cards"]), want, "フレーム応答")
        self.assertIsNone(r["cards"][1]["no"], "旧版の端末は no の null で判定する")
        self.assertEqual(got(self.req("GET", "/api/state", role="viewer")[1]["cameras"]["u1"]["cards"]), want, "状態")
        self.assertEqual(got(self.req("POST", "/api/recognize", jpg, "viewer")[1]["cards"]), want, "画像認識")
        s = self.req("POST", "/api/still?cam=u1&shot=0", jpg, "camera")[1]
        self.assertEqual(got(s["cards"]), want, "静止画"); self.assertEqual([len(c["quad"]) for c in s["cards"]], [4, 4])
        self.assertEqual(self.req("POST", "/api/diag/evaluate?profile=visual", jpg, "admin")[1]["results"][0]["nos"], want, "評価")

    def test_still_mode_uses_phone_photo_and_stays_fixed(self):
        """PC のスチル要求 → フレーム応答で端末へ伝達 → 端末の静止画の結果を返す。以後のライブでは変わらない。"""
        self.live("s1", self.jpg, lambda c: len(c) == 2 and all(x["no"] for x in c), 1)
        out = []
        th = threading.Thread(target=lambda: out.append(self.req("POST", "/api/shot", {"cam": "s1"}, "viewer"))); th.start()
        asked = []
        t = time.time()
        while not asked and time.time() - t < 5:
            r = self.req("POST", "/api/frame?cam=s1&still_ok=1", self.jpg, "camera")[1]
            asked += [r["shot"]] if r["shot"] else []
        self.assertTrue(asked and r["want_still"], "端末へ撮影を指示")
        self.assertIsNone(self.req("POST", "/api/frame?cam=s1&still_ok=1", self.jpg, "camera")[1]["shot"], "指示は1度だけ")
        self.req("POST", "/api/still?cam=s1&shot=0", self.jpg, "camera")                    # 押下前から撮影中だった自動静止画
        self.assertTrue(th.is_alive(), "番号の違う静止画は採用しない")
        big = cv2.imencode(".jpg", cv2.resize(cv2.imdecode(np.frombuffer(self.unk_jpg(), np.uint8), 1), None, fx=1.5, fy=1.5))[1].tobytes()
        self.assertEqual(self.req("POST", f"/api/still?cam=s1&shot={asked[0]}", big, "camera")[0], 200)
        th.join(10); s, j, _ = out[0]
        self.assertEqual((s, j["source"], j["size"], [c["cardNo"] for c in j["cards"]]), (200, "still", [1920, 1440], ["BS01-001", "UNK"]))
        s, img, _ = self.req("GET", j["image"], role="viewer"); self.assertEqual((s, img[:2]), (200, b"\xff\xd8"))
        self.assertEqual(cv2.imdecode(np.frombuffer(img, np.uint8), 1).shape[:2], (1440, 1920), "高解像度のまま重ねる")
        for _ in range(5):                                                                  # ライブを続けても固定
            r = self.req("POST", "/api/frame?cam=s1&still_ok=1", self.jpg, "camera")[1]
        self.req("POST", "/api/still?cam=s1&shot=0", self.jpg, "camera")                    # 自動静止画でも変わらない
        self.assertEqual([c["cardNo"] for c in r["cards"]], ["BS01-001", "BS01-002"], "ライブは継続")
        self.assertEqual(self.req("GET", j["image"], role="viewer")[1], img, "スチルは上書きされない")
        self.assertNotEqual(self.req("GET", "/api/overlay.jpg?cam=s1", role="viewer")[1], img)

    def test_still_mode_falls_back_to_the_pressed_frame(self):
        """静止画に対応しない・応答しない端末では、押した時の映像フレームを使う。"""
        self.assertEqual(self.req("POST", "/api/shot", {"cam": "none"}, "viewer")[0], 404)
        self.live("s2", self.jpg, lambda c: len(c) == 2)
        s, j, _ = self.req("POST", "/api/shot", {"cam": "s2"}, "viewer")
        self.assertEqual((s, j["source"], j["size"], [c["cardNo"] for c in j["cards"]]), (200, "frame", [1280, 960], ["BS01-001", "BS01-002"]))
        self.live("s2", self.jpg, lambda c: len(c) == 2, 1)                                 # 対応端末だが静止画が届かない
        old = self.eng.params["shot_wait_s"]; self.eng.params["shot_wait_s"] = 0.5
        try:
            j2 = self.req("POST", "/api/shot", {"cam": "s2"}, "viewer")[1]
        finally:
            self.eng.params["shot_wait_s"] = old
        self.assertEqual((j2["source"], j2["id"]), ("frame", j["id"] + 1))
        self.assertEqual(self.req("GET", j["image"], role="viewer")[0], 404, "前回のスチルを今回の結果として返さない")

    def test_screens_have_still_controls_and_unk(self):
        html, app = (self.req("GET", p)[1].decode() for p in ("/", "/app.js"))
        for x in ('id="mode"', 'id="shot"', "スチル撮影", "ライブ復帰"):
            self.assertIn(x, html)
        cam_html, cam_js = (self.req("GET", p)[1].decode() for p in ("/camera", "/camera.js"))
        for x in ('id="mode"', "スチル", "ライブ復帰", '<option value="960" selected>'):
            self.assertIn(x, cam_html)
        for src in (html, app, cam_html, cam_js):
            self.assertNotIn("不明", src)
        self.assertIn("'UNK'", app); self.assertIn("'UNK'", cam_js)

    # 🤖 AI 追記 (2026-12-29): スマホ手動スチル(manual=1)が /api/state と /api/shot.jpg 経由で PC Web へ同期されること
    def test_phone_manual_still_syncs_to_pc_web(self):
        self.live("s3", self.jpg, lambda c: len(c) == 2)
        s, j, _ = self.req("POST", "/api/still?cam=s3&shot=0&manual=1", self.unk_jpg(), "camera")
        self.assertEqual(s, 200)
        self.assertGreater(j["shot"], 0)
        st = self.req("GET", "/api/state", role="viewer")[1]["cameras"]["s3"]
        self.assertIsNotNone(st["shot"])
        self.assertEqual((st["shot"]["id"], st["shot"]["source"]), (j["shot"], "phone_still"))
        self.assertEqual([c["cardNo"] for c in st["shot"]["cards"]], ["BS01-001", "UNK"])
        si, img, _ = self.req("GET", st["shot"]["image"], role="viewer")
        self.assertEqual((si, img[:2]), (200, b"\xff\xd8"))

    # 🤖 AI 追記 (2026-12-30): Fable server.py 参考のサーバ挙動（展開時縮小・スチル優先ライブ間引き・認証失敗ロックアウト）
    def test_fable_server_behaviors_decode_still_priority_and_auth_lockout(self):
        from bscouter.engine import Shot, decode
        big = cv2.imencode(".jpg", np.zeros((2400, 3200, 3), np.uint8))[1].tobytes()
        small = decode(big, max_long=800)
        self.assertLessEqual(max(small.shape[:2]), 840)

        # 🤖 AI 修正 (2026-12-30): 間引くのは利用者が押したスチルだけ (自動スチル中は test_still_plan で確認)
        cam = self.eng.cam("s4"); cam.shot = Shot(1, small); cam.shot.claim("still")
        cam.still_busy = True
        try:
            st, r, _ = self.req("POST", "/api/frame?cam=s4", self.jpg, "camera")
            self.assertEqual((st, r.get("dropped")), (200, True))
        finally:
            cam.still_busy, cam.shot = False, None

        # 8 回連続失敗で 429 ロックアウト
        self.app._auth_fail.clear()
        for _ in range(8):
            st, _, _ = self.req("POST", "/api/login", {"token": "wrong"})
            self.assertEqual(st, 401)
        st_lock, _, _ = self.req("POST", "/api/login", {"token": "wrong"})
        self.assertEqual(st_lock, 429)
        self.app._auth_fail.clear()

    # 🤖 AI 追記 (2026-12-30): ローカル専用トークン不要モード (no_auth=True) の直接アクセス確認
    def test_no_auth_local_mode_allows_direct_access_without_token(self):
        orig = self.app.no_auth
        self.app.no_auth = True
        try:
            st_s, js, _ = self.req("GET", "/api/state")
            self.assertEqual(st_s, 200)
            self.assertIn("cameras", js)
            st_f, jf, _ = self.req("POST", "/api/frame?cam=noauth1", self.jpg)
            self.assertEqual(st_f, 200)
            self.assertIn("cards", jf)
            st_p, jp, _ = self.req("GET", "/api/pairing")
            self.assertEqual(st_p, 200)
            self.assertNotIn("#t=", jp["web"])
            # 🤖 AI 修正 (2026-12-30): App は t が無い QR を拒否するため「t= が無いこと」の確認をやめ、本物のトークンが出ないことを確認
            for t in self.tok.values():
                self.assertNotIn(t, jp["web"] + jp["app"])
        finally:
            self.app.no_auth = orig

    # 🤖 AI 追記 (2026-12-30): 無認証時に、別サイトのページがブラウザに送らせた要求だけを断る
    def head(self, m, p, headers, tls=False):
        """応答のコードとヘッダだけを見る (終わらない mjpeg でも待たない)。Host は headers で差し替え可。"""
        c = http.client.HTTPSConnection("127.0.0.1", SP, timeout=20, context=ssl._create_unverified_context()) if tls else http.client.HTTPConnection("127.0.0.1", HP, timeout=20)
        try:
            c.request(m, p, b"{}" if m == "POST" else None, headers)
            r = c.getresponse()
            return r.status, r.headers
        finally:
            c.close()

    def use_no_auth(self):
        self.addCleanup(setattr, self.app, "no_auth", self.app.no_auth)
        self.app.no_auth = True
        self.assertEqual(self.req("POST", "/api/frame?cam=n1", self.jpg)[0], 200)        # 画像と映像の経路も 404 ではなく実際に返る状態にする

    def test_no_auth_rejects_requests_from_other_sites(self):
        self.use_no_auth()
        before = dict(self.eng.params), self.eng.profile["id"], self.req("GET", "/api/verdicts")[1]
        rebind = f"other-site.example:{HP}"
        bad = {"別サイト": {"Origin": "https://other-site.example"}, "Origin null (sandbox など)": {"Origin": "null"}, "同じ PC の別ポート": {"Origin": "http://127.0.0.1:1"},
               "別サイトの画像・script 等": {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "image"}, "別ポートの画像": {"Sec-Fetch-Site": "same-site"},
               "別サイトからの遷移": {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"},
               "DNS リバインディング": {"Host": rebind, "Origin": f"http://{rebind}", "X-BSS": "1", "Sec-Fetch-Site": "same-origin"}, "DNS リバインディング GET": {"Host": rebind},
               "IP に似せた名前": {"Host": f"127.0.0.1.other-site.example:{HP}"}}
        for m, p in [*ROUTES, ("POST", "/api/login"), ("GET", "/api/health")]:
            for n, h in bad.items():
                with self.subTest(p=p, n=n):
                    self.assertEqual(self.head(m, p, h)[0], 403)
        for h in (bad["DNS リバインディング GET"], bad["別サイトの画像・script 等"]):
            self.assertEqual(self.head("GET", "/app.js", h)[0], 403)
        self.assertEqual(self.req("POST", "/api/diag/params", {"min_sim": 0.1}, headers=bad["別サイト"])[0], 403)
        self.assertEqual(self.req("POST", "/api/frame", b"x" * 8_000_000, headers=bad["別サイト"])[1]["error"], "別サイトからの要求は不可")      # 大きい本文でも理由が届く
        self.assertEqual((dict(self.eng.params), self.eng.profile["id"], self.req("GET", "/api/verdicts")[1]), before, "何も書き換わらない")

    def test_no_auth_serves_own_pages_apps_and_tools(self):
        self.use_no_auth()
        pc = socket.gethostname()
        for tls, port, scheme in ((False, HP, "http"), (True, SP, "https")):
            for name in ("127.0.0.1", "localhost", pc, pc.lower(), pc.lower() + ".local", "192.168.0.9", "10.0.0.2"):
                host = f"{name}:{port}"; own = {"Host": host, "Origin": f"{scheme}://{host}".lower()}
                with self.subTest(host=host):
                    for m, p, h in (("GET", "/", {"Host": host}), ("GET", "/camera", {"Host": host, "Sec-Fetch-Site": "none", "Sec-Fetch-Dest": "document"}), ("GET", "/api/state", {"Host": host}),
                                    ("GET", "/api/overlay.jpg?cam=n1", {"Host": host, "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "image"}), ("GET", "/api/diag/frame.jpg?cam=n1", {"Host": host, "Sec-Fetch-Site": "none"}),
                                    ("POST", "/api/diag/reset", {**own, "X-BSS": "1", "Sec-Fetch-Site": "same-origin"}), ("POST", "/api/diag/reset", own),
                                    ("POST", "/api/diag/reset", {"Host": host}), ("POST", "/api/diag/reset", {"Host": host, "Authorization": "Bearer any"})):      # 末尾 2 件は curl と Android App (Origin なし)
                        self.assertEqual(self.head(m, p, h, tls)[0], 200, (m, p, h))
        link = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}      # 別サイトや QR 読み取りアプリのリンクから画面を開く
        for p in ("/", "/camera", "/login"):
            self.assertEqual(self.head("GET", p, link)[0], 200)
            self.assertEqual(self.head("GET", p, {**link, "Sec-Fetch-Dest": "iframe"})[0], 403)
        for p in ("/", "/api/state", "/api/overlay.jpg?cam=n1", "/api/overlay.mjpeg?cam=n1"):      # 判別の手掛かりが無い http の LAN アドレス宛てでも、別サイトのページに画像を渡さない
            s, h = self.head("GET", p, {})
            self.assertEqual((s, h["Cross-Origin-Resource-Policy"], h["X-Frame-Options"]), (200, "same-origin", "DENY"), p)

    def test_require_auth_is_unchanged_by_origin_and_host(self):
        for h in ({"Origin": "https://other-site.example"}, {"Host": f"other-site.example:{HP}"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.head("POST", "/api/diag/reset", h)[0], 401)
            s, r = self.head("POST", "/api/diag/reset", {**h, "Authorization": "Bearer " + self.tok["admin"]})
            self.assertEqual((s, r["Cross-Origin-Resource-Policy"]), (200, None))

    def app_parse(self, text):
        """android/.../PairInfo.kt の parse と同じ条件。満たさなければ例外。"""
        u = urlsplit(text.strip())
        self.assertEqual((u.scheme, u.netloc), ("bscouter", "pair"))
        q = {k: unquote_plus(v) for k, _, v in (x.partition("=") for x in u.query.split("&"))}
        self.assertRegex(q["h"], r"^\d{1,3}(\.\d{1,3}){3}$")
        self.assertTrue(any(ipaddress.ip_address(q["h"]) in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16")))
        self.assertRegex(q["fp"].lower(), r"^[0-9a-f]{64}$")
        self.assertTrue(1 <= int(q["p"]) <= 65535 and len(q["t"]) >= 16)
        return q

    def test_no_auth_app_qr_is_accepted_by_the_app(self):
        s, j, _ = self.req("GET", "/api/pairing?ip=192.168.0.9", role="admin")
        self.assertEqual(self.app_parse(j["app"])["t"], self.tok["camera"], "条件の写しが認証ありの QR で成り立つ")
        self.use_no_auth()
        s, j, _ = self.req("GET", "/api/pairing?ip=192.168.0.9")
        q = self.app_parse(j["app"])
        self.assertEqual((q["h"], int(q["p"]), q["fp"], j["web"]), ("192.168.0.9", SP, self.app.fingerprint, f"https://192.168.0.9:{SP}/camera"))
        read = 0
        for i in range(1, 9):                     # OpenCV の復号は内容しだいで時々空を返すため、宛先を変えて繰り返す
            ip = f"192.168.0.{i}"
            t = cv2.QRCodeDetector().detectAndDecode(cv2.imdecode(np.frombuffer(self.req("GET", f"/api/pairing?ip={ip}&qr=app")[1], np.uint8), 1))[0]
            if t:
                read += 1; self.assertEqual(t, self.req("GET", f"/api/pairing?ip={ip}")[1]["app"])
        self.assertTrue(read)
        h = {"Authorization": "Bearer " + q["t"], "Content-Type": "image/jpeg"}      # QR を読んだ App の送信 (ServerClient.kt と同じヘッダ)
        self.assertEqual(self.req("POST", "/api/frame?cam=app&still_ok=1", self.jpg, headers=h)[0], 200)
        self.app.no_auth = False
        self.assertEqual(self.req("POST", "/api/frame?cam=app&still_ok=1", self.jpg, headers=h)[0], 401, "認証ありでは通用しない")


if __name__ == "__main__":
    unittest.main()
