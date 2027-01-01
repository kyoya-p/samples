# 🤖 AI生成 (Claude Opus 5.6): 壊れたファイル・異常な入力・長時間の稼働で止まらないこと (2026-12-31 の通信と画面のレビューで再現した物)
import contextlib
import io
import json
import os
import ssl
import subprocess
import sys
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bscouter import diag, security  # noqa: E402
from bscouter.catalog import Catalog, features_from_card  # noqa: E402
from bscouter.detect import Detector  # noqa: E402
from bscouter.engine import Engine  # noqa: E402
from bscouter.httpd import App  # noqa: E402
from tests.test_core import card  # noqa: E402


class Robust(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory(); d = cls.d = Path(cls.tmp.name)
        (d / "config").mkdir(); (d / "config/models.json").write_text((ROOT / "config/models.json").read_text("utf-8"), "utf-8"); (d / "data/catalog").mkdir(parents=True)
        Catalog.save_npz(d / "data/catalog/T.npz", [("BS01-001", "card1", *features_from_card(card(1)))])
        cls.eng = Engine(d, Catalog(d / "data/catalog").load(), persist=True); cls.eng.set_profile("visual")
        cls.app = App(d, cls.eng, "127.0.0.1", 0, 0, no_auth=True); cls.app.start()

    @classmethod
    def tearDownClass(cls):
        cls.app.stop(); cls.tmp.cleanup()

    def req(self, m, p, body=None):
        c = HTTPConnection("127.0.0.1", self.app.http.server_address[1], timeout=20)
        c.request(m, p, body); r = c.getresponse(); d = r.read(); c.close()
        return r.status, d

    def blank(self, cid):
        """認識を通さずに、映像がある状態を作る。"""
        cam = self.eng.cam(cid); cam.frame, cam.ts, cam.frame_id = np.full((480, 640, 3), 90, np.uint8), time.time(), cam.frame_id + 1
        return cam

    def test_odd_values_do_not_break_the_state(self):
        """無限大・桁あふれ・不完全な文字を 1 件送られると、/api/state が JSON として壊れて全画面が止まった。"""
        self.blank("c1")
        for b in (b'{"fps":1e999}', b'{"fps":-Infinity}', b'{"fps":NaN}', b'{"width":' + b"9" * 400 + b"}", b'{"device":"\\ud800"}', b"[" * 5000):
            with self.subTest(b[:24]):
                self.assertEqual(self.req("POST", "/api/telemetry?cam=c1", b)[0], 400)
        for b in ('{"errors":5}', '{"fps":9.5,"width":1280,"device":"端末","errors":["例"]}'):
            self.assertEqual(self.req("POST", "/api/telemetry?cam=c1", b.encode())[0], 200)

        def no(x):
            raise ValueError(x)
        s, d = self.req("GET", "/api/state")
        self.assertEqual((s, json.loads(d, parse_constant=no)["cameras"]["c1"]["telemetry"]["device"]), (200, "端末"))

    def test_settings_are_checked_before_they_are_used(self):
        """target_fps に 0 を入れると、以後の映像が全て 500 になった。誤りを含む要求でも、先に書いた値は反映された。"""
        p = self.eng.params; old = dict(p)
        for b in ({"target_fps": 0}, {"min_hits": 9, "target_fps": -1}, {"min_hits": 9, "none": 1}, {"retry_s": []}, {"retry_s": [1, 0]}, {"retry_s": ["a"]}, {"auto_learn": 1}):
            with self.subTest(b):
                self.assertEqual((self.req("POST", "/api/diag/params", json.dumps(b))[0], p), (400, old))
        for b in ({"queue_ms": 0, "target_fps": 10, "auto_learn": False}, {k: old[k] for k in ("queue_ms", "target_fps", "auto_learn")}):
            self.assertEqual(self.req("POST", "/api/diag/params", json.dumps(b))[0], 200); self.assertEqual({k: p[k] for k in b}, b)
        self.assertEqual(self.req("POST", "/api/login", json.dumps({"token": "x" * 200_000}))[0], 413, "解析の前に断る")

    def test_unreadable_images_leave_nothing_behind(self):
        for b in (b"not a jpeg", cv2.imencode(".jpg", np.zeros((40000, 32, 3), np.uint8))[1].tobytes()):      # 縦横比が極端な画像は 500 になった
            self.assertEqual(self.req("POST", "/api/frame?cam=broken", b)[0], 400)
        self.assertNotIn("broken", self.eng.cams, "1 枚も読めていない端末")
        self.blank("ok"); self.req("POST", "/api/frame?cam=ok", b"not a jpeg"); self.assertIn("ok", self.eng.cams, "映像が届いていた端末は残す")

    def test_overlapping_photos_are_not_mixed_up(self):
        c = self.blank("s"); c.still_ok = True; flat = lambda v: cv2.imencode(".jpg", np.full((480, 640, 3), v, np.uint8))[1].tobytes(); out = []      # noqa: E731
        with self.subTest("PC が待っている間に、端末の「スチル」が先に届く"):      # 要求した静止画も捨てられ、PC は上限 (15 秒) まで待って低い解像度になった
            t = threading.Thread(target=lambda: out.append(self.req("POST", "/api/shot", '{"cam": "s"}'))); t.start()
            for _ in range(200):
                if c.shot:
                    break
                time.sleep(0.01)
            self.assertEqual(self.req("POST", "/api/still?cam=s&shot=0&manual=1", flat(110))[0], 200)
            t.join(5); self.assertFalse(t.is_alive()); s, j = out[0][0], json.loads(out[0][1]); self.assertEqual((s, j["source"], j["id"]), (200, "phone_still", c.shot.id))
            self.assertEqual(self.req("POST", f"/api/still?cam=s&shot={j['id']}", flat(100))[0], 200, "後から届いた静止画も受け取る")
        with self.subTest("先に届いた静止画の認識が、後に終わる"):
            org, go = Detector.detect, threading.Event()

            def slow(det, img, *a, **k):
                if img[0, 0, 0] < 60:
                    go.wait(5)
                return org(det, img, *a, **k)
            with mock.patch.object(Detector, "detect", slow):
                t = threading.Thread(target=self.req, args=("POST", "/api/still?cam=s&shot=0", flat(40))); t.start(); time.sleep(0.2)
                self.req("POST", "/api/still?cam=s&shot=0", flat(200)); go.set(); t.join(5)
            self.assertGreater(int(c.still_img[0, 0, 0]), 190, "最新の静止画は、後に撮った方")

    def test_only_senders_create_cameras(self):
        """見る側の指定や端末の状態の送信だけで、存在しないカメラが作られ、期限切れにもならなかった。"""
        self.assertEqual(self.req("GET", "/api/overlay.mjpeg?cam=nobody")[0], 404)
        self.assertEqual(self.req("POST", "/api/telemetry?cam=nobody2", b'{"fps":1,"errors":["x"]}')[0], 200)
        self.assertFalse({"nobody", "nobody2"} & set(self.eng.cams))

    def test_user_snapshots_survive_automatic_ones(self):
        """自動採取 20 件で、合否判定の「不合格」が指す記録が消えた (実機では 1 時間に 63 件採取)。"""
        cam = self.blank("c5"); s, d = self.req("POST", "/api/verdict", json.dumps({"result": "fail", "comment": "x"}))
        keep = [x for x in json.loads(d)["snapshots"] if "-c5-" in x][0]; out = self.d / "data/snapshots"
        for _ in range(22):
            cam.frame_id += 1; self.eng.snapshot("c5", "auto_still_zero_det")
        self.assertTrue((out / keep).exists())
        self.assertEqual(len([x for x in out.glob("*.zip") if not x.stem.endswith("-user")]), 20, "自動採取は 20 件まで")
        self.assertIn(keep.encode(), self.req("GET", "/api/diag/snapshots")[1], "一覧に出る")

    def test_damaged_secrets_and_certificate_are_made_again(self):
        """書き込み中に終了すると、次から起動できず「ポートを開けない」と表示した。"""
        with TemporaryDirectory() as t:
            d = Path(t); f = d / "secrets.json"; old = security.Tokens(f).t
            self.assertEqual(security.Tokens(f).t, old)
            f.write_bytes(b""); new = security.Tokens(f).t
            self.assertEqual((set(new), new != old, json.loads(f.read_text())), (set(old), True, new)); self.assertTrue((d / "secrets.bad").exists())
            crt, key, fp = security.ensure_cert(d / "tls"); self.assertEqual(security.ensure_cert(d / "tls")[2], fp, "正常なら作り直さない")
            other = security.ensure_cert(d / "tls2")[1].read_bytes(); whole = crt.read_bytes()
            for name, c, k in (("鍵だけ別物", whole, other), ("証明書が空", b"", key.read_bytes()), ("鍵が途中まで", whole, other[:60])):
                with self.subTest(name):
                    crt.write_bytes(c); key.write_bytes(k); security.ensure_cert(d / "tls")
                    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(crt, key)

    def test_certificate_is_kept_when_an_adapter_is_added(self):
        """仮想アダプタの IP が 1 つ増えただけで証明書が変わり、App の再登録が必要になった。"""
        with TemporaryDirectory() as t:
            ips = ["192.168.11.10"]; f = lambda: security.ensure_cert(Path(t))[2]      # noqa: E731
            with mock.patch.object(security, "lan_ips", lambda: list(ips)):
                a = f(); ips.append("172.20.80.1"); self.assertEqual(f(), a); ips.pop(0); b = f(); self.assertNotEqual(b, a, "使える IP が 1 つも載っていなければ作り直す")
                ips[:] = []; self.assertEqual(f(), b, "LAN から切れている間はそのまま")

    @unittest.skipUnless(os.name == "nt", "Windows のジョブを使う")
    def test_llm_server_ends_with_the_app(self):
        """認識App を強制終了すると、llama-server だけが残った。"""
        code = "import subprocess, sys, time; from bscouter.llm import tie; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)']); print(p.pid, bool(tie(p)), flush=True); time.sleep(40)"
        a = subprocess.Popen([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, stdout=subprocess.PIPE, text=True)
        try:
            pid, tied = a.stdout.readline().split(); child = psutil.Process(int(pid)); self.assertEqual(tied, "True"); self.assertTrue(child.is_running())
        finally:
            for x in [*(c for c in psutil.Process(a.pid).children() if "bscouter.llm" in " ".join(c.cmdline())), a]:      # venv の python.exe は本体を子として起動する
                x.kill()
            a.wait(5); a.stdout.close()
        child.wait(5)

    def test_damaged_name_lists_are_reported(self):
        with TemporaryDirectory() as t:
            d = Path(t); Catalog.save_npz(d / "T.npz", [("BS01-001", "card1", *features_from_card(card(1)))])
            (d / "names.json").write_text('{"names": {"BS01', "utf-8"); (d / "set_codes.json").write_text("", "utf-8")
            c = Catalog(d).load(); self.assertEqual((len(c), len(c.broken)), (1, 2))

    def test_verdict_list_survives_odd_lines(self):
        """コメントに特殊な改行 (U+2028) があるか、書きかけの行が 1 行でもあると、一覧が 500 になった。"""
        self.assertEqual(self.req("POST", "/api/verdict", json.dumps({"result": "pass", "comment": "一行目\u2028二行目"}))[0], 200)
        with self.app.verdict_file.open("a", encoding="utf-8") as f:
            f.write('{"t": "書きかけ\n')
        s, d = self.req("GET", "/api/verdicts")
        self.assertEqual((s, json.loads(d)["items"][-1]["comment"]), (200, "一行目\u2028二行目"))

    def test_cards_missing_from_a_download_are_fetched_later(self):
        """弾の一部の画像だけ取得に失敗すると、次の実行では「取得済み」になり、欠けたままだった。"""
        from tools import fetch_catalog as F
        down, seen = {"/x2.jpg"}, []

        def get(url, timeout=0):
            u = url.replace(F.BASE, ""); seen.append(u)
            if "prodid=1" in u:
                return SimpleNamespace(status_code=200, text="".join(f'<li class="cardCol"><a href="?card_no2=ZZ01-00{i}"><h3 class="name">名称{i}</h3><img data-src="/images/cardlist/x{i}.jpg">' for i in (1, 2, 3)))
            if u == "/cardlist/":
                return SimpleNamespace(status_code=200, text='<a data-tags="prodid" data-id="1">[ZZ01]確認用<')
            i = int(u[-5]); return SimpleNamespace(status_code=503 if u[-7:] in down else 200, content=cv2.imencode(".jpg", card(i))[1].tobytes())
        with TemporaryDirectory() as t, mock.patch.object(F, "ROOT", Path(t)), mock.patch.object(F.S, "get", get), mock.patch.object(F.time, "sleep"), contextlib.redirect_stdout(io.StringIO()) as o:
            def ids():
                F.main(["ZZ01"]); c = Catalog(Path(t) / "data/catalog").load(); return sorted(c.ids), c.name_of("ZZ01-001")
            self.assertEqual(ids(), (["ZZ01-001", "ZZ01-003"], "名称1")); self.assertIn("不足 1 件", o.getvalue())
            down.clear(); seen.clear(); self.assertEqual(ids(), (["ZZ01-001", "ZZ01-002", "ZZ01-003"], "名称1"))
            self.assertEqual([u[-6:] for u in seen if u.endswith(".jpg")], ["x2.jpg"], "不足分だけ取得する")
            seen.clear(); ids(); self.assertIn("ZZ01 取得済み", o.getvalue()); self.assertFalse([u for u in seen if u.endswith(".jpg")])

    def test_cpu_use_of_the_server_is_measured(self):
        """毎回 0.0 を返していた。"""
        diag.resources(); t = time.time()
        while time.time() - t < 0.4:
            cv2.GaussianBlur(np.zeros((400, 400), np.float32), (0, 0), 9)
        self.assertGreater(diag.resources()["proc_cpu_pct_of_core"], 0)

    def test_config_mistakes_are_explained(self):
        """設定の書き間違いは、内部エラーではなく直す場所を示す。"""
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "bscouter", "--profile", "hybird"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 1); self.assertIn("hybrid", r.stderr); self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
