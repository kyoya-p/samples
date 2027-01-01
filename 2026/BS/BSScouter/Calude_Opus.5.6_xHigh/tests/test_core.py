# 🤖 AI生成 (Claude Opus 5.6): 合成画像と小さな仮カタログによる単体テスト (サンプル画像・LLM 不要)
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bscouter import engine as E  # noqa: E402
from bscouter import overlay  # noqa: E402
from bscouter.catalog import THUMB_H, THUMB_W, Catalog, base_no, features_from_card, is_card_no, visible_similarity  # noqa: E402
from bscouter.detect import Detector, quad_iou  # noqa: E402
from bscouter.diag import findings  # noqa: E402
from bscouter.ocr import parse_numbers  # noqa: E402

CODES = {"SD10", "BS10", "BS01", "BS72", "26RBS01", "26RSD03", "SD03", "SD69", "BSC50"}


def card(seed: int, w=360, h=504) -> np.ndarray:
    """絵柄の異なる仮カード。"""
    r = np.random.default_rng(seed)
    im = np.full((h, w, 3), r.integers(30, 220, 3), np.uint8)
    for _ in range(70):
        p = r.integers(0, [w, h], (3, 2)); cv2.fillPoly(im, [p.astype(np.int32)], tuple(int(x) for x in r.integers(0, 255, 3)))
    for _ in range(25):
        cv2.circle(im, tuple(int(x) for x in r.integers(0, [w, h])), int(r.integers(4, 30)), tuple(int(x) for x in r.integers(0, 255, 3)), -1)
    cv2.rectangle(im, (0, 0), (w - 1, h - 1), (235, 235, 235), 8)
    return im


def scene(cards, centers, size=(960, 1280), angle=0.0, scale=0.55, bg=(96, 104, 88), noise=5):
    h, w = size
    rng = np.random.default_rng(0)
    im = np.clip(np.float32(bg) + rng.normal(0, noise, (h, w, 1)), 0, 255).astype(np.uint8).repeat(1, 2)
    quads = []
    for i, (c, (cx, cy)) in enumerate(zip(cards, centers)):
        ch, cw = c.shape[:2]; a = np.deg2rad(angle + i * 3)
        R = np.float32([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) * scale
        src = np.float32([[0, 0], [cw, 0], [cw, ch], [0, ch]]); q = (src - [cw / 2, ch / 2]) @ R.T + [cx, cy]
        M = cv2.getPerspectiveTransform(src, q.astype(np.float32))
        m = cv2.warpPerspective(np.full((ch, cw), 255, np.uint8), M, (w, h))
        im[m > 127] = cv2.warpPerspective(c, M, (w, h), flags=cv2.INTER_AREA)[m > 127]
        quads.append(q.astype(np.float32))
    return im, quads


GRID = [(230, 260), (620, 260), (1010, 260), (230, 690), (620, 690), (1010, 690)]


class Detect(unittest.TestCase):
    def check(self, im, quads, iou=0.85):
        d = Detector().detect(im)
        for q in quads:
            self.assertGreater(max([quad_iou(q, x.quad) for x in d], default=0), iou)
        self.assertEqual(len(d), len(quads))

    def test_angles_and_backgrounds(self):
        cs = [card(i) for i in range(6)]
        for ang in (0, 45, 90, 170):
            for bg in ((96, 104, 88), (20, 20, 22), (225, 228, 230)):
                with self.subTest(ang=ang, bg=bg):
                    self.check(*scene(cs, GRID, angle=ang, bg=bg, scale=0.5))

    def test_nearly_touching_cards_are_split(self):
        """隣接カードが1つの大枠になる不具合 (実映像で発生) の再発防止。"""
        near = [(230, 260), (620, 260), (1010, 260), (230, 516), (620, 690), (1010, 690)]
        for seed in range(4):
            with self.subTest(seed=seed):
                im, q = scene([card(seed * 6 + i) for i in range(6)], near, angle=-4.5, scale=0.5)
                self.check(im, q, 0.8)

    def test_oblique_view_is_not_split(self):
        """斜めから撮ると手前の列だけ大きく写る。連結した大枠と誤って半分に割らないこと (実サンプルの斜め変換で発生)。"""
        blank = scene([], [])[0]
        for k in (1.28, 1.35, 1.42):
            with self.subTest(k=k):
                im, q = scene([card(i) for i in range(4)], [(300, 150), (700, 150), (300, 370), (700, 370)], angle=82, scale=0.36)
                front, b = scene([card(7), card(8)], [(270, 680), (740, 680)], angle=88, scale=0.36 * k)
                m = cv2.absdiff(front, blank).max(2) > 0; im[m] = front[m]
                self.check(im, q + b)

    def test_large_odd_object(self):
        """カードの整数倍にならない大きな物が混ざっても例外にせず、周りのカードを失わない (割り切れない枠の比較で例外になった不具合の再発防止)。"""
        base, q = scene([card(i) for i in range(4)], [(150, 180), (420, 180), (150, 520), (420, 520)], scale=0.4)
        for w, h in ((250, 270), (270, 330), (180, 380), (300, 500), (240, 520), (330, 330)):
            with self.subTest(w=w, h=h):
                im = base.copy(); cv2.rectangle(im, (640, 150), (640 + w, 150 + h), (40, 60, 200), -1)
                d = Detector().detect(im)
                for x in q:
                    self.assertGreater(max(quad_iou(x, y.quad) for y in d), 0.85)

    def test_empty_table(self):
        self.assertEqual(Detector().detect(scene([], [])[0]), [])

    def test_tiny_and_gray(self):
        self.assertEqual(Detector().detect(np.zeros((40, 40, 3), np.uint8)), [])


class Numbers(unittest.TestCase):
    def test_parse(self):
        for t, want in {"26RSD03-002": "26RSD03-002", "26RB501-116": "26RBS01-116", "268BS01-039": "26RBS01-039", "R：8572084": "BS72-084",
                        "X/8572 CX03": "BS72-CX03", "BS72-O84": "BS72-084", "SD69 003": "SD69-003", "BSC50-X01": "BSC50-X01",
                        "26ASD03-002": "26RSD03-002", "26PBS01-039\nSECRET": "26RBS01-039", "26RBS01-039SECRET": "26RBS01-039", "12\nBS72\nCX03": "BS72-CX03", "GREEN A C 26 SD03 002": "26RSD03-002", "2026 BS72-084": "BS72-084"}.items():
            with self.subTest(t=t):
                self.assertEqual([n for n, _ in parse_numbers(t, CODES)], [want])

    def test_reject(self):
        for t in ("MADE IN JAPAN", "8579043", "", "2026 BANDAI", "BS72", "BS99-001", "4000", "26XSD69-003"):
            with self.subTest(t=t):
                self.assertEqual(parse_numbers(t, CODES), [])

    def test_format(self):
        self.assertTrue(all(map(is_card_no, ("26RBS01-039", "BS72-CX03", "BS49-RV012", "SD69-003"))))
        self.assertFalse(any(map(is_card_no, ("", "BS72", "<script>", "BS72-084 OR 1", "../x"))))
        self.assertEqual(base_no("26RBS01-116_p1"), "26RBS01-116")


class Pipeline(unittest.TestCase):
    """仮カタログ 40 枚を使った 検出 -> 追跡 -> 識別 -> 訂正 の通し確認。"""

    def setUp(self):
        self.tmp = TemporaryDirectory(); d = Path(self.tmp.name)
        (d / "config").mkdir(); (d / "config/models.json").write_text((ROOT / "config/models.json").read_text("utf-8"), "utf-8")
        cat = Catalog(d / "data/catalog"); (d / "data/catalog").mkdir(parents=True)
        Catalog.save_npz(d / "data/catalog/T.npz", [(f"BS01-{i:03d}", f"card{i}", *features_from_card(card(i))) for i in range(1, 41)])
        self.eng = E.Engine(d, cat.load()); self.eng.set_profile("visual")

    def tearDown(self):
        self.eng.close(); self.tmp.cleanup()

    def feed(self, im, n=1, cam="c"):
        b = cv2.imencode(".jpg", im)[1].tobytes()
        for _ in range(n):
            r = self.eng.submit_frame(cam, b); time.sleep(0.02)
        return r

    def until(self, im, cond, sec=12):
        t = time.time()
        while time.time() - t < sec:
            r = self.feed(im)
            if cond(r["cards"]):
                return r["cards"]
        self.fail(f"時間内に成立しない: {[(c['no'], c['status']) for c in r['cards']]}")

    def test_live_flow(self):
        ids = [3, 7, 11, 19, 23, 31]
        im, _ = scene([card(i) for i in ids], GRID)
        want = [f"BS01-{i:03d}" for i in ids]
        cs = self.until(im, lambda c: len(c) == 6 and all(x["no"] for x in c))
        self.assertEqual([c["no"] for c in cs], want); self.assertEqual([c["slot"] for c in cs], [1, 2, 3, 4, 5, 6])
        n = self.eng.metrics.counts["identify"]; self.feed(im, 10)
        self.assertEqual(self.eng.metrics.counts["identify"], n, "静止中に識別を繰り返さない")
        im2, _ = scene([card(i) for i in [3, 7, 40, 19, 23, 31]], GRID)                 # 3枚目だけ差し替え
        cs = self.until(im2, lambda c: len(c) == 6 and c[2]["no"] == "BS01-040"); self.assertEqual([c["no"] for c in cs[:2]], want[:2])
        self.until(scene([card(3)], GRID[:1])[0], lambda c: len(c) == 1)                    # 取り除くと消える

    def test_unknown_then_learned(self):
        im, _ = scene([card(3), card(777)], GRID[:2])                                      # 777 はカタログに無い
        self.until(im, lambda c: len(c) == 2 and c[0]["no"] and c[1]["status"] == "unknown")
        c = self.feed(im)["cards"][1]
        self.eng.correct("c", c["track"], c["gen"], "BS72-063", "誤入力")
        with self.assertRaises(E.Stale):                                                   # 古い画面からの訂正は拒否
            self.eng.correct("c", c["track"], c["gen"], "BS72-084")
        c = self.feed(im)["cards"][1]; self.eng.correct("c", c["track"], c["gen"], "BS72-084", "新カード")     # 訂正のやり直し
        self.assertEqual(self.feed(im)["cards"][1]["status"], "confirmed")
        r = self.eng.recognize(scene([card(777)], [(500, 500)], angle=100)[0])               # 別の向き・位置でも当たる
        self.assertEqual([c["no"] for c in r["cards"]], ["BS72-084"])
        self.assertEqual(Catalog(self.eng.catalog.root).load().sources.count("learned"), 1, "再起動後も残る")

    def test_correction_follows_the_card_not_the_number(self):
        """訂正画面を開いた後に番号が振り直されても、選んだカードだけを訂正する (実ブラウザ試験で発生した不具合)。"""
        im, _ = scene([card(3), card(7)], GRID[1:3])
        c = self.until(im, lambda c: len(c) == 2 and all(x["no"] for x in c))[1]
        im2, _ = scene([card(11), card(3), card(7)], GRID[:3])                             # 左に1枚増えて番号が1つずれる
        now = self.until(im2, lambda c: len(c) == 3 and all(x["no"] for x in c)); self.assertEqual(now[2]["track"], c["track"])
        self.eng.correct("c", c["track"], c["gen"], "BS72-084")
        self.assertEqual([x["no"] for x in self.feed(im2)["cards"]], ["BS01-011", "BS01-003", "BS72-084"])

    def test_llm_stage(self):
        """模擬の OpenAI 互換サーバで LLM 段を確認: 未解決カードだけに使い、結果は要確認扱い。失敗しても映像は止まらない。"""
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        seen = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); fail = len(seen) == 1
                b = b"x" if fail else json.dumps({"choices": [{"message": {"content": "R BS72-084"}}]}).encode()
                self.send_response(500 if fail else 200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def log_message(self, *a):
                pass
        s = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            self.eng.catalog.set_codes = CODES
            self.eng.cfg["llm"]["mock"] = {"base_url": f"http://127.0.0.1:{s.server_port}", "prompt": "OCR:"}
            self.eng.cfg["profiles"].append({"id": "mock", "label": "m", "stages": ["visual", "llm"], "llm": "mock"}); self.eng.set_profile("mock")
            cs = self.until(scene([card(3), card(777)], GRID[:2])[0], lambda c: len(c) == 2 and c[0]["no"] and c[1]["no"])
            self.assertEqual([(c["no"], c["status"]) for c in cs], [("BS01-003", "identified"), ("BS72-084", "tentative")])
            self.assertEqual(len(seen), 2, "1回目の失敗後に再試行し、識別済みカードには使わない")
        finally:
            s.shutdown(); s.server_close()

    def test_limits(self):
        for b in (b"", b"abc", cv2.imencode(".bmp", np.zeros((64, 64, 3), np.uint8))[1].tobytes()):
            with self.assertRaises(E.BadImage):
                E.decode(b)
        im, _ = scene([], [])
        for i in range(12):
            self.feed(im, cam=f"c{i}")
        self.assertLessEqual(len(self.eng.cams), 8, "端末数の上限")

    def test_throttle_and_findings(self):
        im, _ = scene([card(777)], GRID[:1]); self.feed(im, 3)
        self.eng.cam("c").telemetry = {"battery": 9, "charging": False, "thermal": 3}
        r = self.feed(im); self.assertEqual((r["throttle"], r["interval_ms"]), ("thermal", 333))
        self.until(im, lambda c: c and c[0]["status"] == "unknown")
        codes = {f["code"] for f in findings(self.eng.state())}
        self.assertLessEqual({"device_hot", "battery_low", "unidentified"}, codes)
        self.assertTrue(self.eng.snapshot("c", "t").exists())

    # 🤖 AI 追記 (2026-12-30): 所見文の「No 印字の OCR に必要なカード高さ」が設定値と食い違わないこと (620px のまま残っていた)
    def test_small_card_finding_shows_configured_ocr_limit(self):
        self.feed(scene([card(3)], GRID[:1])[0]); st = self.eng.state()
        st["cameras"]["c"]["cards"] = [{"slot": 1, "card_px": 200, "status": "identified", "no": "BS01-003", "name": "card3"}]
        msg = next(f["message"] for f in findings(st) if f["code"] == "cards_small")
        self.assertIn(f"{self.eng.cfg['ocr']['min_card_px']}px 以上", msg)

    # 🤖 AI 追記 (2026-12-28): 「カード名が表示されない」の再発防止
    def stub_ocr(self, title="題名", no=None):
        """OCR の代役。題名は正立側 (呼び出しごとに確度が高い方) を返し、呼ばれた回数を数える。"""
        calls = []

        class O:
            def read_title_scored(self, img, quad):
                calls.append(quad); return (bool(title), 0.9 if len(calls) % 2 else 0.6, title if len(calls) % 2 else "誤読")

            def read_region(self, *a, **k):
                return {"no": None, "conf": 0.0, "texts": [], "ms": 0.0}

            def read_card(self, *a, **k):
                return {"no": no, "conf": 0.9 if no else 0.0, "texts": [], "ms": 0.0, "flip": False}
        self.eng._ocr = O()
        return calls

    def saved(self):
        c = Catalog(self.eng.catalog.root).load()
        return {i: n for i, n, s in zip(c.ids, c.names, c.sources) if s == "learned"}

    def test_empty_learned_name_is_completed_on_visual_match(self):
        """learned.npz に空名で登録されたカード (実データの BS61-022) が照合で当たった時、名称を補って保存する。"""
        self.eng.catalog.learn("BS72-084", "", card(777)); self.assertEqual(self.saved(), {"BS72-084": ""})
        calls = self.stub_ocr("名前")
        im, _ = scene([card(777)], [(500, 500)])
        r = self.eng.recognize(im)["cards"][0]
        self.assertEqual((r["no"], r["name"], r["sources"]), ("BS72-084", "名前", ["visual"]))
        self.assertEqual(self.saved(), {"BS72-084": "名前"}, "次回以降も表示される")
        self.eng.recognize(im); self.assertEqual(len(calls), 2, "一度決まれば OCR を繰り返さない")

    def test_small_live_card_gets_name_from_still(self):
        """映像では題名が小さくて読めない時、静止画を要求し、その結果の名称を表示中のカードへ反映する。"""
        self.eng.catalog.learn("BS72-084", "", card(777)); self.stub_ocr("名前")
        self.eng.params["title_min_px"] = 400                                                # 映像のカードは約277px
        im, _ = scene([card(777), card(3)], GRID[:2])
        self.eng.cam("c").still_ok = True; self.eng.cam("c").last_still = time.time()
        cs = self.until(im, lambda c: len(c) == 2 and all(x["no"] for x in c)); self.assertEqual([c["name"] for c in cs], ["", "card3"])
        self.eng.cam("c").last_still = 0.0; self.assertTrue(self.feed(im)["want_still"], "特徴照合のみの構成でも要求する")
        self.eng.recognize(cv2.resize(im, None, fx=2, fy=2), camera="c")
        self.assertEqual([c["name"] for c in self.eng.cam("c").cards], ["名前", "card3"])
        self.assertEqual([c["name"] for c in self.feed(im)["cards"]], ["名前", "card3"])

    def test_official_name_beats_misread(self):
        """公式名の表があれば OCR の誤読・空名を起動時に直し、特徴の無いカードにも公式名を付ける。"""
        import json
        root = self.eng.catalog.root
        self.eng.catalog.learn("BS72-084", "二G∴Dモンカラー", card(777)); self.eng.catalog.learn("BS72-063", "", card(778))
        (root / "names.json").write_text(json.dumps({"names": {"BS72-084": "G∴B モンカラー", "BS72-063": "公式名", "BS10-001": "未登録の公式名"}}), "utf-8")
        eng = E.Engine(self.eng.root)
        try:
            self.assertEqual(self.saved(), {"BS72-084": "G∴B モンカラー", "BS72-063": "公式名"})
            self.assertEqual(eng.catalog.name_of("BS10-001"), "未登録の公式名")
            self.assertEqual(eng.catalog.search("モンカラー"), [("BS72-084", "G∴B モンカラー")])
            self.assertFalse(eng.catalog.set_name("BS72-084", "別名", human=True))
        finally:
            eng.close()

    def test_ocr_result_has_name_and_is_kept(self):
        self.eng.set_profile("hybrid"); self.stub_ocr("題名", "BS72-084")
        im, _ = scene([card(777)], GRID[:1])
        c = self.until(im, lambda c: c and c[0]["no"])[0]; self.assertEqual((c["no"], c["name"], c["sources"]), ("BS72-084", "題名", ["ocr"]))
        self.eng.recognize(im, camera="c"); self.assertEqual(self.saved(), {"BS72-084": "題名"})

    def test_correction_name(self):
        """訂正時の名称: 入力値を保存し、同じ No への訂正でも反映。未入力なら題名の OCR で補う。"""
        self.stub_ocr("題名")
        im, _ = scene([card(777), card(3)], GRID[:2])
        c = self.until(im, lambda c: len(c) == 2 and c[0]["status"] == "unknown")[0]
        self.assertEqual(self.eng.correct("c", c["track"], c["gen"], "BS72-084")["no"], "BS72-084")
        c = self.until(im, lambda c: c[0]["name"])[0]; self.assertEqual((c["name"], c["status"]), ("題名", "confirmed"))
        self.assertEqual(self.eng.correct("c", c["track"], c["gen"], "BS72-084", "正しい名")["name"], "正しい名")
        self.assertEqual(self.feed(im)["cards"][0]["name"], "正しい名"); self.assertEqual(self.saved(), {"BS72-084": "正しい名"})
        c = self.feed(im)["cards"][1]
        self.assertEqual(self.eng.correct("c", c["track"], c["gen"], "BS01-007", "違う名")["name"], "card7", "公式名を優先")

    def test_still_result_goes_to_the_same_card(self):
        """静止画と映像の画角が違っても、隣の未識別カードに別カードの No・名称を付けない (実スナップショットで発生)。"""
        im, _ = scene([card(777), card(3)], GRID[:2])
        cam = self.eng.cam("c"); self.eng._safe_identify = lambda *a, **k: E._blank()       # 映像側では識別させない (🤖 AI 修正 2026-12-31: 縮小絵柄だけの照合も止める)
        self.until(im, lambda c: len(c) == 2 and all(x["status"] == "unknown" for x in c))
        del self.eng._safe_identify
        for t in cam.trk.tracks:
            t.next_try = time.time() + 99; t.inflight = True
        still, _ = scene([card(777), card(3)], [(150, 480), (420, 480)])                    # card3 は映像の card777 に近い位置へ写る
        self.eng.recognize(still, camera="c")
        self.assertEqual([(c["no"], c["name"]) for c in cam.cards], [(None, ""), ("BS01-003", "card3")])
        self.assertIsNotNone(cam.trk.tracks[1].look, "差し替えを検知できる")

    # 🤖 AI 追記 (2026-12-28): 静止画未認識時の自動スナップショット採取テスト
    def test_auto_capture_still_snapshot_on_unresolved(self):
        """静止画で未認識時に still.jpg・両向き番号ROI・解析内訳が zip に自動採取されること。"""
        import zipfile
        im, _ = scene([card(777)], GRID[:1])
        self.feed(im, 3)
        self.eng.recognize(im, profile_id="visual", camera="c")
        cam = self.eng.cam("c")
        self.assertIsNotNone(cam.still_img)
        self.assertIsNotNone(cam.still_res)
        p = self.eng.snapshot("c", "auto_check")
        with zipfile.ZipFile(p, "r") as z:
            names = set(z.namelist())
        self.assertTrue({"frame.jpg", "still.jpg", "still_overlay.jpg", "still_mask.png", "state.json"}.issubset(names))
        self.assertTrue(any(n.startswith("cards/still_s1_num") for n in names))

    # 🤖 AI 追記 (2026-12-29): 端末の並行送信。処理中に届いた1枚は待って処理し、それ以上は溜めずに捨てる
    def test_back_to_back_frame_waits_and_the_rest_are_dropped(self):
        import threading
        b = cv2.imencode(".jpg", scene([card(3)], GRID[:1])[0])[1].tobytes()
        self.eng.submit_frame("c", b); cam = self.eng.cam("c"); self.eng.params["queue_ms"] = 3000
        out = []
        cam.lock.acquire()                                                                  # 1枚を処理中の状態
        try:
            ts = [threading.Thread(target=lambda: out.append(self.eng.submit_frame("c", b))) for _ in range(3)]
            for t in ts:
                t.start()
            t0 = time.time()
            while len(out) < 2 and time.time() - t0 < 2:
                time.sleep(0.01)
            self.assertEqual([r.get("dropped") for r in out], [True, True])
        finally:
            cam.lock.release()
        for t in ts:
            t.join(5)
        self.assertEqual((len(out), out[2].get("dropped"), cam.frame_id), (3, None, 2))

    # 🤖 AI 追記 (2026-12-29): チラシ誤読の未定義No除外・自動学習防止 + 複雑背景上のカード補完検出テスト
    def test_rejects_nonofficial_ocr_card_no(self):
        self.eng.catalog.official = {"SD37-001": "実在カード"}
        self.eng.catalog.official_sets = {"SD37"}
        self.eng.set_profile("hybrid")
        self.stub_ocr(title="10005日", no="SD37-897")
        im, _ = scene([card(777)], GRID[:1])
        r = self.eng.recognize(im)
        self.assertEqual(r["cards"][0]["no"], None)
        self.assertEqual(r["cards"][0]["cardNo"], "UNK")

    def test_locate_in_scene_rescues_card_on_flyer(self):
        """大きな白紙(チラシ模擬)の上に重なったカタログ登録カードをタイルSIFTで救済し、大枠UNKを除去できること。"""
        im, _ = scene([card(3), card(7)], [(380, 340), (760, 340)], size=(960, 1280), scale=0.45)
        # 左のカードの背後にチラシ相当の大きな白長方形を描画して色差分離を妨害
        bg_flyer = np.full_like(im, (96, 104, 88))
        cv2.rectangle(bg_flyer, (140, 100), (660, 740), (242, 242, 245), -1)
        for y in range(130, 720, 40):
            cv2.line(bg_flyer, (160, y), (640, y), (180, 190, 220), 2)
        fg, _ = scene([card(3), card(7)], [(380, 340), (960, 480)], size=(960, 1280), scale=0.45, bg=(0, 0, 0), noise=0)
        m = fg.max(2) > 0
        bg_flyer[m] = fg[m]
        r = self.eng.recognize(bg_flyer)
        found_nos = {c["no"] for c in r["cards"] if c["no"]}
        self.assertTrue({"BS01-003", "BS01-007"}.issubset(found_nos), r["cards"])

    # 🤖 AI 追記 (2026-12-30): Fable 参考のカード名 OCR -> 公式辞書あいまい照合テスト
    def test_ocr_name_identifies_uncataloged_card_via_official_names(self):
        self.eng.catalog.official = {
            "26RBS01-039": "ハンマーグラウ",
            "BS72-035": "ムーンライト・レッサーパンダ",
            "BS61-022": "G∴B モンカラー",
        }
        self.eng.catalog.official_sets = {"26RBS01", "BS72", "BS61"}
        self.eng.catalog._name_idx = None
        self.eng.set_profile("hybrid")

        class NameOcr:
            def read_region(self, *a, **k):
                return {"no": None, "conf": 0.0, "texts": [], "ms": 0.0}

            def read_card(self, *a, **k):
                return {"no": None, "conf": 0.0, "texts": [], "ms": 0.0, "flip": False}

            def read_title_candidates(self, *a, **k):
                return [("パンマーグラウ", 0.88, False)]

        self.eng._ocr = NameOcr()
        im, _ = scene([card(777)], GRID[:1])
        r = self.eng.recognize(im)
        self.assertEqual(r["cards"][0]["no"], "26RBS01-039")
        self.assertEqual(r["cards"][0]["name"], "ハンマーグラウ")
        self.assertEqual(r["cards"][0]["sources"], ["ocr_name"])

    # 🤖 AI 追記 (2026-12-30): カードが 50% 重なって一部しか見えない場合でも可視領域マスク相関で両枚判定できること
    def test_overlapped_cards_identified_via_masked_similarity(self):
        c_bot, c_top = card(3), card(7)
        im = np.full((900, 1100, 3), (96, 104, 88), np.uint8)
        im[200:704, 200:560] = c_bot
        dx = 180  # 50% 重なり
        im[225:729, 200 + dx:560 + dx] = c_top
        r = self.eng.recognize(im)
        found_nos = {c["no"] for c in r["cards"] if c["no"]}
        self.assertTrue({"BS01-003", "BS01-007"}.issubset(found_nos), r["cards"])

    # 🤖 AI 追記 (2026-12-30): 画面端で切れたカードが番号なしになる不具合 (実機で同じ束が 12 回続けて発生) の再発防止
    def test_card_cut_by_the_screen_edge_gets_its_number(self):
        for side, at in (("上", (640, 60)), ("下", (640, 900)), ("左", (40, 480)), ("右", (1240, 480))):
            im, q = scene([card(3)], [at], scale=0.8)
            with self.subTest(side=side, path="スチル"):
                r = self.eng.recognize(im)
                self.assertEqual([c["no"] for c in r["cards"] if c["no"]], ["BS01-003"], r["cards"])
            with self.subTest(side=side, path="全画面探索"):
                hits = self.eng.catalog.locate_in_scene(im, [])
                self.assertEqual([m.no for _, m in hits], ["BS01-003"], self.eng.catalog.last_locate_diag)
                self.assertGreater(quad_iou(hits[0][0], q[0]), 0.85)

    # 🤖 AI 追記 (2026-12-30): 動きぶれで特徴点が合わず、枠はあるのに番号なしになる不具合 (実機で発生) の再発防止
    def test_motion_blurred_card_gets_its_number(self):
        im, _ = scene([card(3), card(777)], GRID[:2])                # 777 はカタログに無い -> ぶれていても番号を付けない
        k = np.zeros((21, 21), np.float32); k[10] = 1 / 21
        r = self.eng.recognize(cv2.filter2D(im, -1, k))
        self.assertEqual([c["no"] for c in r["cards"]], ["BS01-003", None], r["cards"])

    def test_visible_part_shared_with_another_card_gives_no_number(self):
        """見えている範囲が別のカードと同じ時や、絵柄が写っていない時は番号を決めない (誤った番号は UNK より悪い)。"""
        a, b = card(3), card(7); b[:, 180:] = a[:, 180:]                  # 右半分が同じ別カード
        th = [cv2.resize(x, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA) for x in (a, b, card(11))]
        right, low = np.zeros((2, THUMB_H, THUMB_W), np.uint8); right[:, THUMB_W // 2:] = 255; low[THUMB_H // 2:] = 255
        sim = lambda i, vis: visible_similarity(th[i], th, np.arange(3), i, vis)  # noqa: E731
        self.assertEqual(sim(0, right), -1.0)
        self.assertGreater(sim(0, np.full_like(low, 255)), 0.9)
        self.assertGreater(sim(2, right), 0.9)
        self.assertEqual(sim(2, low), -1.0)


# 🤖 AI 追記 (2026-12-28): 複数カードが並んでも No・カード名が隠れないこと
class Labels(unittest.TestCase):
    # 🤖 AI 追記 (2026-12-29): 識別不可の表示は UNK、識別処理中だけ「識別中」
    def test_unidentified_card_is_labelled_unk(self):
        q = [[20, 20], [220, 20], [220, 300], [20, 300]]; seen, orig = [], overlay._label
        try:
            overlay._label = lambda text, *a: seen.append(text) or orig(text, *a)
            for st, no in (("unknown", None), ("pending", None), ("identified", "BS72-084")):
                overlay.draw(np.zeros((400, 400, 3), np.uint8), [{"slot": 1, "no": no, "name": "", "status": st, "quad": q}])
        finally:
            overlay._label = orig
        self.assertEqual(seen, ["1 ？ UNK", "1 … 識別中", "1 ○ BS72-084"])

    NAMES = ["ムーンライト・レッサーパンダ", "月光聖鹿メガケイローダ", "サンダー・Z・ジャンガリア", "ハンマーグラウ", "甲手スクィード", "G∴B モンカラー"]

    def test_wrap_keeps_every_character(self):
        for name in self.NAMES:
            for lim in (30, 55, 80, 200):
                with self.subTest(name=name, lim=lim):
                    ls = overlay.wrap(name, lim, lambda t: 11 * len(t))
                    self.assertEqual("".join(ls).replace(" ", ""), name.replace(" ", ""))
                    if lim >= 55:                                                          # 2文字幅では行頭の長音などを避けきれない (実際の下限は4文字以上)
                        self.assertFalse(any(x[0] in "ー・ッィ" for x in ls[1:]))

    def test_neighbouring_labels_do_not_overlap(self):
        """実スナップショット (540x960、カード幅約110px、間隔約150px) と同じ密度の 3x2 枚。"""
        for w, h, cw, dx, dy in ((540, 960, 110, 150, 175), (540, 960, 90, 105, 130), (1280, 960, 200, 230, 300)):
            with self.subTest(w=w, cw=cw):
                q = [np.float32([[0, 0], [cw, 0], [cw, cw * 1.4], [0, cw * 1.4]]) + [30 + dx * (i % 3), 200 + dy * (i // 3)] for i in range(6)]
                cards = [{"slot": i + 1, "no": "26RSD03-X01", "name": n, "status": "identified", "quad": x.tolist()} for i, (n, x) in enumerate(zip(self.NAMES, q))]
                seen, orig = [], overlay.place
                try:
                    overlay.place = lambda c, s, W, H: seen.append((s, orig(c, s, W, H))) or seen[-1][1]
                    overlay.draw(np.zeros((h, w, 3), np.uint8), cards)
                finally:
                    overlay.place = orig
                (sizes, pos), = seen
                r = [(x, y, x + sw, y + sh) for (x, y), (sw, sh) in zip(pos, sizes)]
                for i, a in enumerate(r):
                    self.assertTrue(0 <= a[0] and a[2] <= w and 0 <= a[1] and a[3] <= h, a)
                    for b in r[:i]:
                        self.assertTrue(a[0] >= b[2] or b[0] >= a[2] or a[1] >= b[3] or b[1] >= a[3], (a, b))


if __name__ == "__main__":
    unittest.main()
