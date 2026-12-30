# 🤖 AI生成 (Claude Opus 5.6 設計レビュー P0/P1/P2): 重なり・部分遮蔽認識とライブ遮蔽保持の単体テスト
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
from bscouter.catalog import Catalog, THUMB_H, THUMB_W, features_from_card  # noqa: E402
from bscouter.detect import Detection  # noqa: E402
from bscouter.occlude import inject_still_occluded_tracks, masked_similarity_norm  # noqa: E402
from bscouter.tracker import IDENTIFIED, TENTATIVE, UNKNOWN, VERIFIED, Tracker  # noqa: E402
from tests.test_core import GRID, card, scene  # noqa: E402


class OccludeP0P1P2(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "config").mkdir()
        (d / "config/models.json").write_text((ROOT / "config/models.json").read_text("utf-8"), "utf-8")
        cat = Catalog(d / "data/catalog")
        (d / "data/catalog").mkdir(parents=True)
        Catalog.save_npz(
            d / "data/catalog/T.npz",
            [(f"BS01-{i:03d}", f"card{i}", *features_from_card(card(i))) for i in range(1, 31)],
        )
        self.eng = E.Engine(d, cat.load())
        self.eng.set_profile("visual")

    def tearDown(self):
        self.eng.close()
        self.tmp.cleanup()

    def test_p0_masked_similarity_norm_prevents_top_card_bleed(self):
        """P0.3: マスク外を極端な白で塗りつぶしても、正規化平滑化により露出25%帯の相関が劣化しないこと。"""
        ref = cv2.resize(card(3), (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
        other = cv2.resize(card(7), (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
        occluded = ref.copy()
        vis = np.zeros((THUMB_H, THUMB_W), np.uint8)
        vis[:, :8] = 255          # 左 25% (8列) のみ露出
        occluded[:, 8:] = 255     # 上側カード相当の白で 75% を遮蔽
        same_sim = masked_similarity_norm(occluded, ref, vis)
        diff_sim = masked_similarity_norm(occluded, other, vis)
        self.assertGreater(same_sim, 0.90)
        self.assertLess(diff_sim, 0.40)

    def test_p0_auto_learn_rejects_abnormal_aspect_merged_quad(self):
        """P0.4: 2枚連結等で縦横比が 1.40 から大きく外れた枠は OCR 読取できても自動学習しないこと。"""
        im = np.full((900, 1100, 3), (96, 104, 88), np.uint8)
        c = card(777)
        im[150:654, 200:560] = c
        # 縦横比 1.85 の異常連結枠を模擬
        bad_q = np.float32([[200, 150], [450, 150], [450, 612], [200, 612]])
        dets = [Detection(bad_q, 0.9, "color", False)]
        rs = [{"no": "BS72-084", "name": "テスト", "conf": 0.95, "status": IDENTIFIED, "sources": ["ocr"], "stages": []}]
        self.eng._after_still("c", im, dets, rs)
        reloaded = Catalog(self.eng.catalog.root).load()
        self.assertEqual(reloaded.sources.count("learned"), 0)

    def test_p1_deep_overlap_70pct_and_tentative_status(self):
        """P1+P0.6: 70% 重なりで下側カードを局所再探索により検出し、部分露出は tentative になること。"""
        im = np.full((1000, 1200, 3), (96, 104, 88), np.uint8)
        c_bot, c_top = card(3), card(7)
        im[220:724, 280:640] = c_bot
        dx = round(360 * 0.30)  # 70% 重なり (左 30% 露出)
        im[235:739, 280 + dx:640 + dx] = c_top
        r = self.eng.recognize(im)
        by_no = {c["no"]: c for c in r["cards"] if c["no"]}
        self.assertEqual(set(by_no.keys()), {"BS01-003", "BS01-007"}, r["cards"])
        self.assertEqual(by_no["BS01-003"]["status"], TENTATIVE)
        self.assertTrue(by_no["BS01-003"].get("occluded"))
        self.assertIn("locate_diag", r)

    def test_p0_ocr_verify_upgrades_occluded_card_to_verified(self):
        """P0.6: 下側カードの右下 No 領域が露出しており OCR が一致すれば verified へ昇格すること。"""
        self.eng.set_profile("hybrid")

        class VerifyOcr:
            min_card_h = 300

            def read_region(self, img, card_quad, set_codes, expect=None):
                return {"no": expect, "conf": 0.92, "texts": [[expect, 0.92]], "ms": 5.0}

            def read_card(self, *a, **k):
                return {"no": None, "conf": 0.0, "texts": [], "ms": 1.0, "flip": False}

            def read_title_candidates(self, *a, **k):
                return []

        self.eng._ocr = VerifyOcr()
        im = np.full((1000, 1200, 3), (96, 104, 88), np.uint8)
        c_bot, c_top = card(3), card(7)
        # 上側カードを左上に重ね、下側カードの右側＋右下 No 領域を露出させる (65% 重なり)
        im[240:744, 420:780] = c_bot
        dx = round(360 * 0.35)
        im[225:729, 420 - dx:780 - dx] = c_top
        r = self.eng.recognize(im)
        by_no = {c["no"]: c for c in r["cards"] if c["no"]}
        self.assertIn("BS01-003", by_no, r["cards"])
        self.assertEqual(by_no["BS01-003"]["status"], VERIFIED)
        self.assertEqual(by_no["BS01-003"]["sources"], ["visual", "ocr"])

    def test_p1_same_card_two_copies_overlap(self):
        """P1.3: 同一カード 2 枚が 65% 重なっていても、上側ピクセルマスクにより 2 枚とも検出できること。"""
        im = np.full((1000, 1200, 3), (96, 104, 88), np.uint8)
        c = card(3)
        im[220:724, 280:640] = c
        dx = round(360 * 0.35)  # 65% 重なり
        im[240:744, 280 + dx:640 + dx] = c
        r = self.eng.recognize(im)
        nos = [c["no"] for c in r["cards"] if c["no"]]
        self.assertEqual(nos.count("BS01-003"), 2, r["cards"])

    def test_p1_three_card_staircase(self):
        """P0.5+P1: 3 枚の階段状重なり (60%) で全 3 枚を誤答ゼロで検出できること。"""
        im = np.full((1050, 1400, 3), (96, 104, 88), np.uint8)
        dx = round(360 * 0.40)  # 60% 重なり
        im[220:724, 200:560] = card(3)
        im[240:744, 200 + dx:560 + dx] = card(7)
        im[260:764, 200 + 2 * dx:560 + 2 * dx] = card(11)
        r = self.eng.recognize(im)
        nos = [c["no"] for c in r["cards"] if c["no"]]
        self.assertEqual(set(nos), {"BS01-003", "BS01-007", "BS01-011"}, r["cards"])

    def test_p1_uncataloged_bottom_card_emits_unk_without_false_positive(self):
        """P1.4: 未登録カードが登録カードの下に 60% 重なった時、誤答を出さず部分遮蔽 UNK を出力すること。"""
        im = np.full((1000, 1200, 3), (96, 104, 88), np.uint8)
        im[220:724, 280:640] = card(777)  # 未登録
        dx = round(360 * 0.40)
        im[235:739, 280 + dx:640 + dx] = card(7)  # 登録済み (BS01-007)
        r = self.eng.recognize(im)
        nos = [c["no"] for c in r["cards"] if c["no"]]
        self.assertEqual(nos, ["BS01-007"], r["cards"])
        unks = [c for c in r["cards"] if c["cardNo"] == "UNK"]
        self.assertGreaterEqual(len(unks), 1, r["cards"])

    def test_p2_tracker_occluded_persistence_and_uncover_expiry(self):
        """P2.1: 識別済みカードが他カードで覆われても keep_s を超えて保持され、上側除去後に下側が無ければ失効すること。"""
        trk = Tracker({"min_hits": 2, "keep_s": 1.2, "occluded_keep_s": 10.0, "swap_corr": 0.45, "swap_frames": 3})
        small = np.full((240, 320, 3), 100, np.uint8)
        q_a = np.float32([[100, 100], [280, 100], [280, 352], [100, 352]])
        # 2フレーム出現させ識別済みにする
        trk.update([Detection(q_a, 0.95, "color", False)], small, 0.25, 1.0)
        vis = trk.update([Detection(q_a, 0.95, "color", False)], small, 0.25, 1.1)
        t_a = vis[0]
        t_a.no, t_a.name, t_a.status, t_a.conf = "BS01-003", "card3", IDENTIFIED, 0.95
        t_a.look = np.zeros((34, 24), np.float32)

        # 上から別カード(ずれた枠)が覆い、q_a 自体は未検出になっても 5 秒間保持される
        q_top = q_a + np.float32([90, 20])
        for ts in (1.5, 2.5, 4.0, 6.0):
            vis = trk.update([Detection(q_top, 0.95, "color", False)], small, 0.25, ts)
            a_now = next((t for t in vis if t.id == t_a.id), None)
            self.assertIsNotNone(a_now, f"t={ts} で遮蔽保持が切れた")
            self.assertEqual(a_now.no, "BS01-003")
            self.assertTrue(a_now.occluded)

        # 上側カードも画面から消えると遮蔽解除され、速やかに失効する (残留防止)
        trk.update([], small, 0.25, 6.5)
        vis_after = trk.update([], small, 0.25, 7.5)
        self.assertFalse(any(t.id == t_a.id for t in vis_after))

    def test_p2_still_occluded_card_injected_into_live_tracks(self):
        """P2.3: 静止画で見つかった部分遮蔽カードがライブ追跡枠へ追加されること。"""
        im, _ = scene([card(7)], GRID[:1])
        b = cv2.imencode(".jpg", im)[1].tobytes()
        self.eng.submit_frame("c", b)
        self.eng.submit_frame("c", b)
        cam = self.eng.cam("c")
        q_bot = np.float32([[120, 140], [320, 140], [320, 420], [120, 420]])
        dets = [Detection(q_bot, 0.8, "visual_neighbor", False)]
        rs = [{"no": "BS01-003", "name": "card3", "conf": 0.85, "status": TENTATIVE, "sources": ["visual"], "occluded": True}]
        with cam.lock:
            added = inject_still_occluded_tracks(cam, im, dets, rs, set(), self.eng.params["min_hits"])
        self.assertEqual(added, 1)
        self.assertTrue(any(t.no == "BS01-003" and t.occluded for t in cam.trk.visible()))

    def test_partial_crop_exact_reverify_and_ocr_dedupe(self):
        """不完全枠(カード下半分)の visual 高inlier を元画像 exact 再照合で救済し、重複認識と不要 OCR を回避できること。"""
        im, quads = scene([card(3)], [(500, 500)], scale=0.8)
        q = quads[0]
        # 下半分だけの不完全枠を直接 identify へ渡す
        mid_l = 0.5 * (q[0] + q[3])
        mid_r = 0.5 * (q[1] + q[2])
        half_q = np.float32([mid_l, mid_r, q[2], q[3]])
        r = self.eng.identify(im, half_q, self.eng.profile)
        self.assertEqual(r["no"], "BS01-003")
        self.assertEqual(r["sources"], ["visual"])
        self.assertIn("exact", r)
        # また、非 visual (ocr_name) の部分枠と同一 No の visual_scene 枠が重なった場合は重複除外されること
        from bscouter.occlude import rescue_still
        dets = [Detection(half_q, 0.7, "color", False)]
        rs = [{"no": "BS01-003", "name": "card3", "conf": 0.84, "status": IDENTIFIED, "sources": ["ocr_name"], "ms": 900.0, "stages": []}]
        ndets, nrs, _ = rescue_still(self.eng, im, dets, rs, self.eng.profile, {"bg_ratio": 0.4})
        nos = [x["no"] for x in nrs if x["no"]]
        self.assertEqual(nos.count("BS01-003"), 1, nrs)


if __name__ == "__main__":
    unittest.main()
