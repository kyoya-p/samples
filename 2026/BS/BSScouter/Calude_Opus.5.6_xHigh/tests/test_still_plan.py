# 🤖 AI生成 (2026-12-30): 自動スチルの時機と、その結果を映像へ付ける判断の単体テスト (実機で処理 fps が落ちた原因と、その対策で起き得る誤りの再発防止)
"""検出と識別を代役にし、時刻も模擬にして、追跡と自動スチルの判断だけを動かす (画像認識をしないため軽い)。"""
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bscouter import engine as E  # noqa: E402
from bscouter.catalog import THUMB_H, THUMB_W, Catalog, features_from_card, similarity  # noqa: E402
from bscouter.detect import Detection  # noqa: E402
from bscouter.tracker import IDENTIFIED, TENTATIVE, UNKNOWN, VERIFIED, StillPlan, Track, Tracker, look_of  # noqa: E402
from tests.test_core import GRID, card, scene  # noqa: E402


class Clock:
    """エンジンの時刻だけを自由に進める。sleep・perf_counter などは本物を使う。"""
    now = time.time()

    def time(self):
        return self.now

    def __getattr__(self, k):
        return getattr(time, k)


class AutoStill(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); d = Path(self.tmp.name)
        (d / "config").mkdir(); (d / "config/models.json").write_text((ROOT / "config/models.json").read_text("utf-8"), "utf-8"); (d / "data/catalog").mkdir(parents=True)
        Catalog.save_npz(d / "data/catalog/T.npz", [("BS01-001", "card1", *features_from_card(card(1)))])
        self.eng = E.Engine(d, Catalog(d / "data/catalog").load(), persist=False); self.addCleanup(self.eng.close)
        self.eng.set_profile("hybrid"); self.eng._safe_identify = lambda *a: E._blank(); self.eng.catalog.locate_in_scene = lambda *a, **k: []
        self.clk = E.time = Clock(); self.addCleanup(setattr, E, "time", time)

    def live(self, *cards):
        """戻り値: カメラ, 1 枚送る関数 (見せる (カード, 位置) の組, 進める秒)"""
        self.eng.cams.clear(); cam = self.eng.cam("c"); cam.still_ok = True; pics = {}

        def step(*show, sec=1.0):
            if show not in pics:
                im, q = scene([cards[i] for i, _ in show], [(115 + 195 * p, 130) for _, p in show], size=(480, 640), scale=0.3)
                pics[show] = cv2.imencode(".jpg", im)[1].tobytes(), [Detection(x, 0.9, "color", False) for x in q]
            self.clk.now += sec; cam.det = SimpleNamespace(detect=lambda im: pics[show][1])
            r = self.eng.submit_frame("c", pics[show][0]); t = time.time()
            while any(x.inflight for x in cam.trk.tracks) and time.time() - t < 30:
                time.sleep(0.002)
            return r
        return cam, step

    def test_live_continues_during_auto_still(self):
        """自動スチルの処理中 (実機で 1 回 1.5〜20 秒) もライブを処理する。間引くのは、利用者が押したスチルの結果を待つ間だけ。"""
        cam, step = self.live(card(3)); step((0, 0)); n = cam.frame_id
        cam.still_busy = True
        self.assertNotIn("dropped", step((0, 0))); self.assertEqual(cam.frame_id, n + 1)
        cam.shot = E.Shot(1, cam.frame); cam.shot.claim("still")
        self.assertTrue(step((0, 0)).get("dropped"))
        cam.shot.done.set(); self.assertNotIn("dropped", step((0, 0)), "結果を渡した後の診断保存は待たない")

    def test_still_result_is_not_given_to_cards_that_came_after_the_request(self):
        """処理中もライブが進むため、撮影を頼んだ後に替わった・現れた枠へ、撮った時の No・確認済み・下側カードを付けない。替わっていなければ付ける。"""
        a, b = card(3), cv2.addWeighted(card(3), 0.5, card(5), 0.5, 0)
        s = similarity(*(cv2.resize(x, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA) for x in (a, b)))
        self.assertTrue(self.eng.params["still_sim"] < s < 0.7, f"b は a によく似た別のカード: {s:.2f}")
        still, q = scene([a, card(7)], [(230, 260), (620, 260)], size=(960, 1280), scale=0.6)
        dets = [Detection(x, 0.9, "color", False) for x in (*q, q[0] + np.float32([60, 30]))]
        rs = [{**E._blank(), "no": no, "name": no, "status": st, "conf": 0.9, "sources": ["visual"], **k}
              for no, st, k in (("BS01-003", VERIFIED, {}), ("BS01-007", VERIFIED, {}), ("BS01-009", TENTATIVE, {"occluded": True}))]
        for later, want in ((((0, 0), (1, 1)), {("BS01-003", VERIFIED), ("BS01-007", VERIFIED), ("BS01-009", TENTATIVE)}),
                            (((2, 0), (3, 1)), {(None, UNKNOWN)})):      # 🤖 AI 修正 (2026-12-31): 差し替えた後も BS01-007 が残っていた
            with self.subTest(later=later):
                cam, step = self.live(a, card(7), b, card(11))
                self.assertTrue(any(step((0, 0), (1, 1))["want_still"] for _ in range(6)))
                t = cam.trk.visible()[1]; t.no, t.name, t.status = "BS01-007", "card7", IDENTIFIED      # 映像で識別済みのカード
                for _ in range(3):
                    step(*later)
                self.eng._after_still("c", still, dets, rs)
                self.assertEqual({(c["no"], c["status"]) for c in cam.cards}, want)

    def test_limit_is_not_reset_by_a_new_track_id(self):
        """検出が途切れて追跡番号が変わっても、同じ物の自動スチルは上限 (8 回) まで。従来は 10 分で 100 回を超えた。新しいカードが加わったら数え直す。"""
        cam, step = self.live(card(777), card(778))
        n = sum(step(*([] if i % 45 < 2 else [(0, 0)]))["want_still"] for i in range(600))
        self.assertGreater(cam.trk.seq, 9, "追跡番号は途切れるたびに変わっている"); self.assertEqual(n, self.eng.params["still_max"])
        self.assertTrue(any(step((0, 0), (1, 1))["want_still"] for _ in range(6)), "新しいカード")

    def test_interval_grows_while_nothing_is_gained(self):
        """撮っても何も得られない間は間隔を延ばす (実機では 207 秒に 20 回)。0 枚検出は従来どおり回数に数えないため、間隔でも抑える。"""
        cam, step = self.live(card(777)); n = 0
        for i in range(96):
            if step(*([] if i % 8 >= 6 else [(0, 0)]))["want_still"]:
                n += 1; self.eng._after_still("c", cam.frame, [], [])
        self.assertIn(n, (3, 4, 5))

    def test_interval_returns_when_something_is_gained(self):
        plan = StillPlan(); cam = SimpleNamespace(still_ok=True, still_busy=False, shot=None, last_still=0.0, still_n=0, still_for=frozenset())
        im, q = scene([card(777)], GRID[:1]); t = Track(1, q[0], 0, 0, status=UNKNOWN); now = 1000.0

        def wait():
            """次に撮るまでの秒数"""
            nonlocal now
            a = now
            while not plan.ask(cam, [t], im, 0.25, now, E.PARAMS, ["visual", "ocr"]):
                now += 1
                self.assertLess(now - a, 200)
            return now - a
        got = [wait()]
        for nos in ([], [], [], ["BS01-003"], []):                       # 4 回目の撮影で、表示に無いカードが見つかる
            plan.result([{"no": n} for n in nos], [t], now); got.append(wait())
        self.assertEqual(got, [0, 9, 17, 33, 5, 9])

    def test_live_ocr_is_not_repeated_for_the_same_object(self):
        """映像の題名 OCR (1 回 0.6〜2.5 秒) は、読めない物には 2 度まで。特徴照合は続ける。"""
        cam, step = self.live(card(777), card(778)); calls = []

        def identify(img, quad, prof, stages=None):
            calls.append("ocr" in stages); return {**E._blank(), "stages": [{"stage": "ocr_name", "ms": 900.0}] if "ocr" in stages else []}
        self.eng._safe_identify = identify
        for _ in range(40):
            step((0, 0))
        self.assertEqual(calls[:2], [True, True]); self.assertFalse(any(calls[2:])); self.assertGreaterEqual(len(calls), 6)
        n = len(calls)
        for show in ((1, 0),), (), (), ((1, 0),), ((1, 0),), ((1, 0),):
            step(*show)
        self.assertTrue(any(calls[n:]), "別の物は読む")

    def test_covered_card_is_kept_while_the_view_is_unchanged(self):
        """覆われたカードは、見えている部分が変わらない間は期限を過ぎても保持し、変わったら 1 秒で消す (表示し直すための自動スチルが実機で 22% あった)。"""
        trk = Tracker({"min_hits": 2, "keep_s": 1.2, "occluded_keep_s": 10.0, "swap_corr": 0.45, "swap_frames": 3})
        view, other = (np.random.default_rng(k).integers(0, 255, (48, 64, 3), np.uint8).repeat(5, 0).repeat(5, 1) for k in (1, 2))
        q = np.float32([[100, 100], [280, 100], [280, 352], [100, 352]]); top = [Detection(q + np.float32([90, 20]), 0.95, "color", False)]
        t = Track(1, q, 0, 0, hits=2, status=IDENTIFIED, no="BS01-003", look=look_of(view, q * 0.25), occluded=True, occluded_since=0.0); trk.tracks, trk.seq = [t], 1

        def shown(im, a, b):
            return [any(x is t for x in trk.update(top, im, 0.25, s)) for s in range(a, b)]
        self.assertTrue(all(shown(view, 1, 60)))
        self.assertLessEqual(sum(shown(other, 60, 80)), 2)      # 🤖 AI 修正 (2026-12-31): 期限 (10 秒) まで残していた


if __name__ == "__main__":
    unittest.main()
