# 🤖 AI生成 (Claude Opus 5.6 設計レビュー P0/P1/P2): 重なり・部分遮蔽認識とライブ遮蔽保持の単体テスト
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
from bscouter.catalog import Catalog, THUMB_H, THUMB_W, features_from_card  # noqa: E402
from bscouter.detect import Detection, order_quad, quad_iou  # noqa: E402
from bscouter.occlude import inject_still_occluded_tracks, masked_similarity_norm, rescue_still  # noqa: E402
from bscouter.tracker import IDENTIFIED, TENTATIVE, UNKNOWN, VERIFIED, Tracker  # noqa: E402
from tests.test_core import GRID, card, scene  # noqa: E402


def with_text(top: np.ndarray, seed: int) -> np.ndarray:
    """🤖 AI 追記 (2026-12-31): 下半分が文章の欄のカード。欄の体裁は全て同じで、文字 (seed) だけが違う"""
    im, r = top.copy(), np.random.default_rng(seed)
    im[252:484, 16:344] = (205, 222, 232); cv2.rectangle(im, (16, 252), (343, 283), (70, 60, 150), -1); cv2.rectangle(im, (16, 456), (343, 483), (60, 60, 60), -1)
    for y in range(300, 450, 22):
        for x in range(26, 330, 17):
            cv2.polylines(im, [(r.integers(0, 14, (4, 2)) + [x, y]).astype(np.int32)], False, (40, 40, 40), 2)
    return im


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

    def test_uncatalogued_card_showing_only_its_text_gets_no_wrong_number(self):
        """未登録のカードの文章の欄だけが見えていると、文章の似た別の番号を付けた (実物のカードで発生)。印字を読めた時は、その番号にする。"""
        cat = self.eng.catalog
        for i in range(1, 9):                        # 401: 未登録のカードと文章が同じ。他は体裁だけが同じ
            cat._append(f"BS01-{400 + i}", f"text{i}", "official", *features_from_card(with_text(card(400 + i), i)))
        cat._flat = None
        im = np.full((1000, 1200, 3), (96, 104, 88), np.uint8); im[236:740, 420:780] = with_text(card(777), 1); im[60:564, 410:770] = card(7)

        def nos():
            cs = self.eng.recognize(im)["cards"]
            for c in cs:
                if not c["no"]:                      # 番号を決められない時も、カードの場所は UNK で示す
                    self.assertGreater(quad_iou(np.float32(c["quad"]), np.float32([[420, 236], [780, 236], [780, 740], [420, 740]])), 0.9)
            return sorted(c["cardNo"] for c in cs)
        self.assertEqual(nos(), ["BS01-007", "UNK"])
        read = {"no": None}

        class Reader:
            min_card_h = 300
            read_region = lambda s, *a, **k: {"no": read["no"], "conf": 0.95, "texts": [], "ms": 1.0}  # noqa: E731
            read_card = lambda s, *a, **k: {"no": None, "conf": 0.0, "texts": [], "ms": 1.0, "flip": False}  # noqa: E731
            read_title_candidates = lambda s, *a, **k: []  # noqa: E731
        self.eng.set_profile("hybrid"); self.eng._ocr = Reader()
        self.assertEqual(nos(), ["BS01-007", "UNK"])
        for read["no"] in ("BS01-401", "BS01-499"):
            self.assertEqual(nos(), ["BS01-007", read["no"]])
        # 同じカードの 2 枚目なら、文章の欄だけでも番号を付ける
        self.eng.set_profile("visual"); im[236:740, 420:780] = with_text(card(401), 1); im[60:564, 410:770] = with_text(card(401), 1)
        self.assertEqual([c["no"] for c in self.eng.recognize(im)["cards"]], ["BS01-401"] * 2)

    def test_uncatalogued_card_between_two_known_cards_is_unk(self):
        """登録済みのカードの上に載り、下半分も別のカードに隠れた未登録のカードが、下のカードの断片とみなされて消えた。"""
        im = np.full((1100, 1000, 3), (96, 104, 88), np.uint8)
        for k, i in enumerate((3, 777, 7)):
            im[60 + 252 * k:564 + 252 * k, 300:660] = card(i)
        cs = self.eng.recognize(im)["cards"]
        self.assertEqual([c["no"] for c in cs], ["BS01-003", None, "BS01-007"], cs)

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
        q_bot = np.float32([[40, 140], [240, 140], [240, 420], [40, 420]])      # 🤖 AI 修正 (2026-12-31): 上側カードと同じ位置だった (同じ位置の未識別の枠には、新しい枠を作らず番号を付ける)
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

    # 🤖 AI 追記 (2026-12-30): 「スチルで同じカードが何件も出力される」の再発防止 (画像認識を通す確認)
    def recognize_pieces(self, im, quad, cells):
        """検出器が 1 枚のカードを断片 (u0, v0, u1, v1) に分けて返した状況 (detect._split_even で発生) で recognize() を通す。"""
        p0, p1, p2, p3 = quad

        def at(u, v):
            return (p0 * (1 - u) + p1 * u) * (1 - v) + (p3 * (1 - u) + p2 * u) * v

        class Pieces(E.Detector):
            def detect(self, img, debug=False):
                super().detect(img)                       # 背景色などの診断値は本物を使う
                return [Detection(order_quad(np.float32([at(a, b), at(c, b), at(c, d), at(a, d)])), 0.65, "split", False) for a, b, c, d in cells]

        orig, E.Detector = E.Detector, Pieces
        try:
            return self.eng.recognize(im)["cards"]
        finally:
            E.Detector = orig

    def test_pieces_of_one_card_are_output_once(self):
        """等分された断片が同じカード全体の四隅へ合わされても 1 件だけ出力し、照合できない小片の UNK も残さないこと。"""
        im, (q,) = scene([card(3)], [(620, 480)], angle=8, scale=1.2)
        cs = self.recognize_pieces(im, q, [(0, 0, .5, 1), (.5, 0, 1, 1), (0, 0, 1, .5), (.42, .62, .6, .74)])
        self.assertEqual([c["cardNo"] for c in cs], ["BS01-003"])


# 🤖 AI 追記 (2026-12-30): スチルの多重出力の整理 (rescue_still) だけを、検出・識別を省いて短時間で確かめる
class StillSameCard(unittest.TestCase):
    # 実機の記録 (2026-12-30 21:21:53)。4 枚の重なりのうち一番上の 013 が 3 件になり、002 と 013 の内側に UNK 断片が 1 件ずつ付いた
    TOP = [[[966, 347], [1261, 320], [1313, 740], [1012, 771]], [[965, 345], [1260, 322], [1317, 749], [1012, 781]],
           [[969, 345], [1262, 315], [1313, 742], [1014, 771]]]
    RECORD = [("26RSD03-007", [[570, 358], [869, 368], [855, 801], [556, 791]]), (None, [[844, 529], [720, 551], [682, 334], [821, 326]]),
              ("26RSD03-002", [[685, 335], [979, 307], [1020, 733], [726, 761]]), ("26RSD03-001", [[828, 265], [1123, 232], [1171, 660], [876, 692]]),
              *(("26RSD03-013", q) for q in TOP), (None, [[1281, 525], [1136, 545], [1114, 345], [1256, 334]])]

    def rescue(self, cards, img=None, cat=None, **over):
        """cards: [(No, 四隅)]。絵柄で確定した枠として渡す。over: {"r番目": 上書きする項目}。cat を省くと新しいカードは見つからない"""
        cat = cat or SimpleNamespace(_index=lambda: None, locate_in_scene=lambda *a, **k: [], last_locate_diag={})
        img = np.zeros((1800, 2400, 3), np.uint8) if img is None else img
        dets = [Detection(np.float32(q), 0.65, "split", False) for _, q in cards]
        rs = [{"no": no, "name": "", "conf": 0.9, "status": IDENTIFIED if no else UNKNOWN, "sources": ["visual"] if no else [], "ms": 1.0,
               "stages": [], "exact": q if no else None, **over.get(f"r{i}", {})} for i, (no, q) in enumerate(cards)]
        _, out, _ = rescue_still(SimpleNamespace(catalog=cat, params={"min_sim": 0.64}), img, dets, rs, {"stages": ["visual"]}, {"bg_ratio": 0.9})
        return out

    def test_recorded_four_cards_are_output_once_each(self):
        """実機の記録の 8 枠が、実物どおり 4 枚になること。"""
        self.assertEqual(sorted(r["no"] or "UNK" for r in self.rescue(self.RECORD)), ["26RSD03-001", "26RSD03-002", "26RSD03-007", "26RSD03-013"])

    def test_most_certain_result_is_kept(self):
        """まとめる時は、番号の読取まで一致した枠 (verified) を残すこと。"""
        out = self.rescue([("26RSD03-013", q) for q in self.TOP], r1={"status": VERIFIED, "conf": 0.8, "sources": ["visual", "ocr"]})
        self.assertEqual([r["status"] for r in out], [VERIFIED])

    def test_number_read_from_a_piece_is_not_a_second_card(self):
        """絵柄で確定したカードの内側の断片から、OCR が同じ No を読んでも 2 件目にしないこと。"""
        q = np.float32(self.TOP[0])
        low = order_quad(np.float32([(q[0] + q[3]) / 2, (q[1] + q[2]) / 2, q[2], q[3]]))
        out = self.rescue([("26RSD03-013", q), ("26RSD03-013", low)], r1={"sources": ["ocr"], "exact": None, "conf": 0.95})
        self.assertEqual([r["sources"] for r in out], [["visual"]])

    def test_staircase_is_followed_to_the_bottom_from_one_anchor(self):
        """階段状に重なった 5 枚のうち一番上だけが確定した時、重複した起点が無くても一番下の 1 枚までたどれること。"""
        im = np.full((1500, 2100, 3), (96, 104, 88), np.uint8)
        ids, dx = [3, 7, 11, 19, 23], round(360 * 0.40)       # 60% 重なり
        for i, k in enumerate(ids):
            im[400 + 20 * i:904 + 20 * i, 500 + i * dx:860 + i * dx] = card(k)
        x, y = 500 + 4 * dx, 480
        with TemporaryDirectory() as d:
            Catalog.save_npz(Path(d) / "T.npz", [(f"BS01-{k:03d}", f"card{k}", *features_from_card(card(k))) for k in ids])
            out = self.rescue([("BS01-023", [[x, y], [x + 360, y], [x + 360, y + 504], [x, y + 504]])], im, Catalog(Path(d)).load())
        self.assertEqual([r["no"] for r in out], [f"BS01-{k:03d}" for k in ids])

    def test_real_cards_overlapping_up_to_80pct_are_kept(self):
        """実物が 2 枚ある場合は、50〜80% 重なっていても消さないこと (同じカード 2 枚、確定カードの上に載った未登録カード)。"""
        q = np.float32([[0, 0], [300, 0], [300, 425], [0, 425]]) + 700
        for ov in (0.5, 0.65, 0.8):
            for d in ((300 * (1 - ov), 0), (300 * (ov - 1), 0), (0, 425 * (1 - ov)), (0, 425 * (ov - 1))):
                for err in (-4, 0, 4):                    # 四隅の推定誤差
                    c = q.mean(0)
                    top = (q - c) * (1 + err / 212) + c + np.float32(d)
                    with self.subTest(ov=ov, d=d, err=err):
                        self.assertEqual([r["no"] for r in self.rescue([("26RSD03-013", q), ("26RSD03-013", top)])], ["26RSD03-013"] * 2)
                        self.assertEqual(sorted(r["no"] or "UNK" for r in self.rescue([("26RSD03-013", q), (None, top)])), ["26RSD03-013", "UNK"])


if __name__ == "__main__":
    unittest.main()
