# 🤖 AI生成 (Claude Opus 5.6): 誤った番号が残る・覚え込まれる・二重に出る不具合の再発防止 (2026-12-31 の並行レビューで再現した物)
import sys
import time
import unittest
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bscouter import engine as E  # noqa: E402
from bscouter import occlude, still  # noqa: E402
from bscouter.catalog import Catalog, features_from_card, similarity  # noqa: E402
from bscouter.detect import Detection, is_piece, order_quad, quad_dims, quad_iou  # noqa: E402
from bscouter.diag import findings  # noqa: E402
from bscouter.occlude import inject_still_occluded_tracks, still_to_live  # noqa: E402
from bscouter.tracker import CONFIRMED, IDENTIFIED, UNKNOWN, VERIFIED, Track, Tracker, look_corr, look_of  # noqa: E402
from tests import test_core as C  # noqa: E402  (クラスを直接 import すると、そのテストがここでも実行される)
from tests.test_core import GRID, card, scene  # noqa: E402

NAMES = {"BS72-063": "弓魔神", "BS72-083": "マジックバレット", "BS72-084": "G∴B モンカラー", "BS01-X01": "龍皇ジークフリード", "26RBS03-X02": "龍皇ジークフリード"}


def small_of(im):
    s = 320 / max(im.shape[:2])
    return cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), s


class Follow(unittest.TestCase):
    """追跡だけの確認 (検出と照合は使わない)。"""

    def start(self, cards, at, **k):
        """cards を識別済みにした状態から始める。"""
        self.trk, self.now = Tracker(dict(E.PARAMS)), 100.0
        im, qs = scene([card(i) for i in cards], at, **k)
        self.step(im, qs, 4)
        small, s = small_of(im)
        for t in self.trk.visible():
            i = max(range(len(qs)), key=lambda i: quad_iou(qs[i], t.quad))
            t.take({"no": f"C{cards[i]}", "name": "x", "conf": 0.9, "status": IDENTIFIED, "sources": ["visual"]}, look_of(small, t.quad * s))
        return qs

    def step(self, im, qs, n=1, moved=False):
        small, s = small_of(im)
        for _ in range(n):
            self.trk.update([Detection(order_quad(q), 0.95, "color", False) for q in qs], small, s, self.now, None, moved)
            self.now += 0.1; moved = False
        return [t.no for t in self.trk.visible()]

    def seconds(self, im, qs, no):
        """no の表示が消えるまでの秒数"""
        t = self.now
        while no in self.step(im, qs) and self.now - t < 20:
            pass
        return self.now - t

    def test_card_turned_in_place_stays_one_card(self):
        """その場で 90 度回すと、前の枠が 12 秒残って同じ番号が 2 つ出た。縦横も入れ替わったままになり、訂正時に潰れた絵柄を覚えた。"""
        self.start([3, 7], GRID[:2])
        for angle in (90, 45, 180):
            with self.subTest(angle=angle):
                im, qs = scene([card(3), card(7)], GRID[:2], angle=angle)
                self.assertEqual(self.step(im, qs), ["C3", "C7"])
                self.assertTrue(all(quad_dims(t.quad)[0] < quad_dims(t.quad)[1] for t in self.trk.tracks))

    def test_numbers_follow_the_cards_when_the_view_moves(self):
        """撮影範囲がカード 1 枚分ずれた時や、端末の回転・送信サイズの変更で、番号が別のカードに残らない。"""
        ids = [3, 7, 19, 23]; at = [(230, 260), (620, 260), (230, 690), (620, 690)]
        self.start(ids, at)
        im, qs = scene([card(i) for i in ids], [(x + 260, y) for x, y in at])
        self.assertEqual(self.step(im, qs), [f"C{i}" for i in ids])
        half = cv2.resize(im, None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA)
        self.assertEqual(self.step(half, [q * 0.75 for q in qs], moved=True), [f"C{i}" for i in ids], "送信サイズの変更")
        tall, qs = scene([card(i) for i in ids], [(200, 300), (600, 300), (200, 800), (600, 800)], size=(1280, 960))
        self.assertEqual(self.step(tall, qs, moved=True), [f"C{i}" for i in ids], "縦持ちへ")

    def test_replaced_card_under_a_neighbour_is_noticed(self):
        """隣の枠が 3 割かぶっていると、差し替えても前の番号が残り続けた (120 秒以上)。"""
        self.start([3, 7], [(420, 480), (560, 500)])
        im, qs = scene([card(11), card(7)], [(420, 480), (560, 500)])
        self.assertLess(self.seconds(im, qs, "C3"), 2.0)

    def test_removed_card_does_not_linger_beside_a_new_one(self):
        """取り除いた場所のすぐ横へ別のカードを置くと、前のカードが「隠れている」扱いで 12 秒残った。"""
        self.start([3], [(420, 480)])
        self.assertLess(self.seconds(*scene([card(11)], [(520, 480)]), "C3"), 2.0)

    def test_covered_card_is_kept(self):
        """本当に上へ重ねた時は、下のカードの番号を保つ。"""
        self.start([3], [(420, 480)])
        im, qs = scene([card(3), card(11)], [(420, 480), (520, 500)])
        self.assertGreater(self.seconds(im, qs[1:], "C3"), 11)

    def test_completely_covered_card_is_not_shown_beside_the_new_one(self):
        """束の一番上を替えると、何も見えていない前のカードの番号が、新しいカードと並んで 12 秒残った。"""
        old, qo = scene([card(3)], [(420, 480)]); self.start([3], [(420, 480)])
        im, qs = scene([card(11)], [(425, 482)], scale=0.74)
        self.assertLess(self.seconds(im, qs, "C3"), 2.0); self.step(im, qs, 30)
        self.assertIn("C3", self.step(old, qo, 2), "上のカードをどければ、番号はすぐに戻る")

    def test_piece_of_a_card_is_not_shown_twice(self):
        """1 枚のカードに大きい枠と断片の枠が付き、どちらにも同じ番号が出た (実機で発生)。"""
        (q,) = self.start([3], [(420, 480)]); im, _ = scene([card(3)], [(420, 480)])
        part = np.float32([q[0], (q[0] + q[1]) / 2, (q[2] + q[3]) / 2, q[3]])
        self.step(im, [q, part], 3); t = self.trk.tracks[-1]; t.no, t.status = "C3", IDENTIFIED
        self.assertEqual(self.step(im, [q, part]), ["C3"])

    def test_unknown_piece_of_a_card_is_not_shown(self):
        """反射した所などにも枠が付き、番号の付いたカードの上に UNK が 3 つ出た (実機で発生)。カードを取り除けば、残った枠は出す。"""
        (q,) = self.start([3], [(420, 480)]); im, _ = scene([card(3)], [(420, 480)]); blank, _ = scene([], [])
        part = np.float32([q[0], (q[0] + q[1]) / 2, q.mean(0), (q[0] + q[3]) / 2])
        self.assertEqual(self.step(im, [q, part], 5), ["C3"])
        self.assertEqual(self.step(blank, [part], 40)[-1:], [None])

    def test_what_counts_as_a_piece(self):
        """スリーブの縁に付いた断片は除き、下から見えている別のカードの帯と、上に載った別のカードは残す。"""
        c = np.float32([[0, 0], [100, 0], [100, 140], [0, 140]]); at = lambda x0, y0, x1, y1: np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        for want, name, q in ((True, "内側の半分", at(0, 0, 50, 140)), (True, "スリーブの縁を含む角", at(-7, -9, 40, 50)), (False, "下のカードの帯 (幅 20%)", at(100, 0, 120, 140)),
                              (False, "80% 重なった別のカード", at(20, 0, 120, 140)), (False, "同じ大きさで少しずれた枠", at(16, 0, 116, 140)), (False, "角だけ触れた枠", at(-40, -40, 20, 30))):
            with self.subTest(name):
                self.assertEqual(is_piece(q, c), want)
        half = at(-30, 0, 45, 60)                         # 映像が急に動いた直後に、断片の枠が 4 割はみ出して残った (サンプル動画のつなぎ目で発生)
        self.assertEqual((is_piece(half, c), is_piece(half, c, True), is_piece(at(100, 0, 120, 140), c, True)), (False, True, False))


class Numbers(unittest.TestCase):
    """仮カタログ 40 枚での通し確認。"""
    setUp, tearDown, feed, until, saved = C.Pipeline.setUp, C.Pipeline.tearDown, C.Pipeline.feed, C.Pipeline.until, C.Pipeline.saved

    def ocr(self, no=None, conf=0.95, title=None, flip=False, region=None):
        """OCR の代役と、公式名の表。"""
        class O:
            min_card_h = 200

            def read_region(self, *a, expect=None, **k):
                return {"no": region, "conf": conf if region else 0.0, "texts": [], "ms": 0.0}

            def read_card(self, *a, **k):
                return {"no": no, "conf": conf if no else 0.0, "texts": [], "ms": 0.0, "flip": flip}

            def read_title_candidates(self, *a, **k):
                return [(title, 0.95, flip)] if title else []

            def read_title_scored(self, *a, **k):
                return bool(title), 0.9, title or ""
        c = self.eng.catalog
        c.official.update(NAMES); c.official_sets |= {k.split("-")[0] for k in NAMES}; c._name_idx = None
        if self.eng.profile["id"] != "hybrid":
            self.eng.set_profile("hybrid")
        self.eng._ocr = O()

    # ---- 差し替え ----
    def alike(self, seed, k=1.0):
        """card(1) と明暗の配置が同じで、絵柄だけが違うカード (同じ弾のカードどうしの代わり)。k: 絵柄の濃さ"""
        def low(im):
            return cv2.GaussianBlur(im, (0, 0), 25).astype(np.float32)
        c = card(seed)
        return np.clip(low(card(1)) + (c.astype(np.float32) - low(c)) * k, 0, 255).astype(np.uint8)

    def swap(self, new, gap=2, least=0.45, most=0.85):
        """card(1) を識別させてから new に差し替える。gap: 間に入る、カードの無いフレームの数。least, most: 見た目の相関の範囲 (既定は、急変では気付けない範囲)。戻り値: 差し替え後の画像"""
        (a, q), (b, _) = scene([card(1)], GRID[:1]), scene([new], GRID[:1])
        (sa, s), (sb, _) = small_of(a), small_of(b)
        c = look_corr(look_of(sa, q[0] * s), look_of(sb, q[0] * s))
        self.assertTrue(least < c < most, f"見た目の相関 {c:.2f}")
        self.until(a, lambda cs: cs and cs[0]["no"] == "BS01-001")
        if gap:
            self.feed(scene([], [])[0], gap)              # 手で取り除く間の途切れ
        return b

    def test_swap_to_a_similar_card_updates_the_number(self):
        new = self.alike(140); c = self.eng.catalog
        c._append("BS01-099", "new", "official", *features_from_card(new)); c._flat = None
        self.until(self.swap(new), lambda cs: [x["no"] for x in cs] == ["BS01-099"])

    def test_swap_to_a_card_that_looks_the_same_updates_the_number(self):
        """見た目の相関が 0.85 以上のカード (実物では 26RSD03-002 と 26RBS01-116 の 0.90) へ替えると、照合し直さず、前の番号が残り続けた。"""
        new = self.alike(142, 0.7); c = self.eng.catalog
        c._append("BS01-099", "new", "official", *features_from_card(new)); c._flat = None
        self.until(self.swap(new, 0, 0.86, 0.97), lambda cs: [x["no"] for x in cs] == ["BS01-099"], 8)
        t = self.eng.cam("c").trk.tracks[0]; t.status = CONFIRMED
        for v, want in ((0.6, False), (0.4, True)):       # 人が確かめた番号は、絵柄がはっきり違う時だけ照合し直す
            t.pic_c = v; self.assertEqual(t.recheck_due(time.time() + 60, self.eng.params), want)

    def test_swap_to_an_unknown_similar_card_drops_the_number(self):
        self.until(self.swap(self.alike(141)), lambda cs: [x["cardNo"] for x in cs] == ["UNK"] and cs[0]["status"] == UNKNOWN, 20)

    def test_swap_without_a_gap_drops_the_number(self):
        """枠が途切れずに別のカードへ替わり、新しいカードの番号を決められないと、前の番号が残り続けた。"""
        c = self.eng.catalog; new = self.alike(141)
        for i in range(6):                                # 新しいカードに似た番号がいくつもあり、1 つに決められない
            xy, des, _ = features_from_card(card(500 + i))
            c._append(f"BS01-2{i:02d}", "", "official", xy, des, features_from_card(new)[2])
        c._flat = None
        for im, want in ((card(1), False), (cv2.rotate(card(1), cv2.ROTATE_180), False), (new, True)):
            self.assertEqual(c.unlike(im, "BS01-001"), want)
        self.assertFalse(c.unlike(new, "BS99-001"), "絵柄を持っていない番号は判断しない")
        self.until(self.swap(new, 0), lambda cs: [x["cardNo"] for x in cs] == ["UNK"] and cs[0]["status"] == UNKNOWN, 20)

    def test_changing_light_keeps_the_number(self):
        im, _ = scene([card(1)], GRID[:1]); self.until(im, lambda cs: cs and cs[0]["no"] == "BS01-001"); seen = set()
        for k in np.linspace(0, 1, 40):                   # 片側からの光が少しずつ強くなる
            lit = im.astype(np.float32) * (1 - 0.3 * k) + np.linspace(0, 170 * k, im.shape[1], dtype=np.float32)[None, :, None]
            seen |= {c["no"] for c in self.feed(np.clip(lit, 0, 255).astype(np.uint8))["cards"]}
        self.assertEqual(seen, {"BS01-001"})

    # ---- 1 枚の識別 ----
    def test_neighbour_in_the_frame_does_not_give_its_number(self):
        """枠に隣のカードが 2〜5 割入ると、隣のカードの番号がその枠に付いた。"""
        im, (a, b) = scene([card(3), card(777)], [(400, 480), (620, 480)]); a, b = order_quad(a), order_quad(b)
        for k in (0.8, 0.7, 0.5):
            with self.subTest(share=k):
                self.assertIsNone(self.eng.identify(im, a * (1 - k) + b * k, self.eng.profile)["no"])
        self.assertEqual(self.eng.identify(im, a * 0.9 + b * 0.1, self.eng.profile)["no"], "BS01-003")

    def test_title_shared_by_several_numbers_gives_no_number(self):
        """公式辞書には同じ名称で番号の違うカードが 869 組ある。題名だけ読めた時に、その中の 1 つへ決め打ちしていた。"""
        im, _ = scene([card(777)], GRID[:1])
        self.ocr(title="龍皇ジークフリード")
        for _ in range(2):
            c = self.eng.recognize(im, camera="c")["cards"][0]
            self.assertEqual((c["cardNo"], c["name"], sorted(c["candidates"])), ("UNK", "龍皇ジークフリード", ["26RBS03-X02", "BS01-X01"]))
        self.assertEqual(self.saved(), {}, "覚えない")
        c = self.until(im, lambda cs: cs and cs[0]["name"])[0]; self.assertEqual((c["cardNo"], len(c["candidates"])), ("UNK", 2), "ライブも同じ")
        self.ocr(title="弓魔神")
        self.assertEqual(self.eng.recognize(im)["cards"][0]["no"], "BS72-063", "1 つに決まる名称は従来どおり")

    # ---- 自動学習 ----
    def test_one_misread_is_not_learned(self):
        """確度の低い 1 回の誤読を覚え、以後は「識別」と表示し続けた。"""
        im, _ = scene([card(777)], [(500, 500)])
        for no, conf, title, want in (("BS72-083", 0.56, None, {}), ("BS72-083", 0.56, None, {}), ("BS72-083", 0.95, "弓魔神", {}), ("BS72-063", 0.6, "弓魔神", {"BS72-063": "弓魔神"})):
            with self.subTest(no=no, conf=conf, title=title):
                self.ocr(no, conf, title); self.eng.recognize(im, camera="c"); self.assertEqual(self.saved(), want)

    def test_same_reading_twice_is_learned(self):
        im, _ = scene([card(777)], [(500, 500)]); self.ocr("BS72-063", 0.9)
        self.eng.recognize(im, camera="c"); self.assertEqual(self.saved(), {})
        self.eng.recognize(im, camera="c"); self.assertEqual(self.saved(), {"BS72-063": "弓魔神"})

    def test_wrong_auto_learning_is_withdrawn(self):
        """自動で覚えた番号と違う印字がはっきり読めたら、印字を採って登録を取り消す。人の訂正で覚えた登録は残す。"""
        im, _ = scene([card(777)], [(500, 500)]); c = self.eng.catalog
        for human, want in ((False, "BS72-063"), (True, "BS72-083")):
            with self.subTest(human=human):
                c.learn("BS72-083", "", card(777), human=human)
                self.ocr("BS72-063", 0.95, region="BS72-063")
                self.assertEqual(self.eng.recognize(im)["cards"][0]["no"], want)
                self.assertEqual(list(self.saved()), [want] if human else [])

    def test_upside_down_card_is_learned_upright(self):
        """題名で識別した時は向きの記録が無く、上下逆の絵柄を覚えた (実機の 3 件中 2 件)。公式画像があればそれに合わせ、違う絵柄なら覚えない。"""
        up = features_from_card(card(777))[2]
        for no, title in (("BS72-063", None), (None, "弓魔神")):
            with self.subTest(no=no, title=title):
                self.eng.catalog._keep(list(range(40))); self.eng.readings = still.Readings()
                im, _ = scene([card(777)], [(500, 500)], angle=180 if order_quad(scene([card(777)], [(500, 500)])[1][0])[0][1] < 500 else 0)
                flip = self.eng.identify(im, E.Detector().detect(im)[0].quad, {"stages": ["visual"]})["no"] is None and self.upside_down(im)
                self.ocr(no, 0.95, title, flip=flip)
                for _ in range(2):
                    self.eng.recognize(im, camera="c")
                self.assertGreater(similarity(self.eng.catalog._thumb[-1], up), 0.7)
        crop = cv2.resize(card(3), (580, 840)); turn = self.eng.catalog.learn_turn
        self.assertEqual([turn("BS01-003", crop, True, 0.64), turn("BS01-003", cv2.rotate(crop, cv2.ROTATE_180), False, 0.64), turn("BS01-004", crop, False, 0.64)], [False, True, None])

    def upside_down(self, im):
        """検出した枠の先頭が、カードの右下にあるか。"""
        q = E.Detector().detect(im)[0].quad
        crop = E.crop_quad(im, q, 580, 840)[0]; up = features_from_card(card(777))[2]
        th = features_from_card(crop)[2]
        return similarity(cv2.rotate(th, cv2.ROTATE_180), up) > similarity(th, up)

    # ---- 人の訂正 ----
    def test_correcting_a_covered_card_teaches_nothing(self):
        """重なったカードの下側を訂正すると、上のカードの絵柄ごと覚え、上のカードを別の番号と答えた。"""
        self.until(scene([card(3)], GRID[:1])[0], lambda cs: cs and cs[0]["no"] == "BS01-003")
        t = self.eng.cam("c").trk.tracks[0]; t.occluded = True
        r = self.eng.correct("c", t.id, t.gen, "BS72-084"); self.assertEqual((r["no"], r["features"]), ("BS72-084", 0))
        self.assertEqual((t.no, t.status, self.saved()), ("BS72-084", CONFIRMED, {}))

    def test_correction_beats_the_same_official_picture(self):
        """公式画像と同じ絵柄を別の番号に訂正すると、見せる角度によって元の番号へ戻った。"""
        im, _ = scene([card(3), card(2)], GRID[:2])
        c = self.until(im, lambda cs: len(cs) == 2 and cs[1]["no"] == "BS01-002")[1]
        self.eng.correct("c", c["track"], c["gen"], "BS72-084")
        for angle in (0, 35, 100, 180):
            with self.subTest(angle=angle):
                self.assertEqual([x["no"] for x in self.eng.recognize(scene([card(2)], [(600, 480)], angle=angle, scale=0.6)[0])["cards"]], ["BS72-084"])

    # ---- 静止画の反映 ----
    def live(self, *ids, wrong=None):
        """ids のカードが映り、先頭に誤った番号 wrong が付いた状態"""
        im, qs = scene([card(i) for i in ids], GRID[:len(ids)]); cs = self.until(im, lambda cs: len(cs) == len(ids) and all(c["status"] not in ("pending",) for c in cs))
        ts = [next(t for t in self.eng.cam("c").trk.tracks if t.id == c["track"]) for c in cs]
        if wrong:
            ts[0].take({"no": wrong, "name": "誤", "conf": 0.96, "status": IDENTIFIED, "sources": ["ocr_name"]}, ts[0].look)
        return im, [Detection(order_quad(q), 0.95, "color", False) for q in qs], ts

    def r(self, no, status=IDENTIFIED, src=("ocr",)):
        return {"no": no, "name": NAMES.get(no, ""), "conf": 0.95, "status": status, "sources": list(src), "stages": []}

    def test_still_replaces_a_wrong_live_number(self):
        """映像が先に誤った番号を付けると、静止画で正しい番号を読んでも直らなかった。"""
        im, ds, (t,) = self.live(777, wrong="26RBS03-X02")
        self.eng._after_still("c", im, ds, [self.r("BS01-X01")]); self.assertEqual((t.no, t.sources), ("BS01-X01", ["ocr"]))
        t.status = CONFIRMED
        self.eng._after_still("c", im, ds, [self.r("BS72-063")]); self.assertEqual(t.no, "BS01-X01", "人の訂正は変えない")

    def test_still_that_disagrees_makes_live_look_again(self):
        """映像の方が確かでも、静止画と番号が食い違えば照合し直す (次のフレームで条件が消えて、始まらなかった)。"""
        im, ds, (t,) = self.live(777, wrong="26RBS03-X02"); t.status, t.sources, t.look, asked = VERIFIED, ["visual", "ocr"], None, []
        self.eng._safe_identify = lambda im, q, prof, stages=None: asked.append(stages) or self.r("BS72-063", src=("visual",)) | {"ms": 1.0}
        small, s = small_of(im); t.sure(look_of(small, t.quad * s)); self.feed(im); self.assertEqual(asked, [])
        self.eng._after_still("c", im, ds, [self.r("BS72-063", src=("visual",))]); self.assertEqual(t.no, "26RBS03-X02")
        self.until(im, lambda cs: cs[0]["no"] == "BS72-063", 3); self.assertEqual(asked[0], ["visual"])

    def test_older_live_result_does_not_undo_the_still(self):
        """静止画で確定した後に、先に始まっていた映像側の識別が終わって上書きした。"""
        im, ds, (t,) = self.live(777); small, s = small_of(im); at = time.time() - 1
        self.eng._after_still("c", im, ds, [self.r("BS72-063", VERIFIED, ("visual", "ocr"))])
        self.eng._safe_identify = lambda *a, **k: self.r("26RBS03-X02", src=("ocr_name",)) | {"ms": 1.0}
        self.eng._identify_track(self.eng.cam("c"), t, t.gen, im, t.quad, small, s, self.eng.profile, ["visual"], at)
        self.assertEqual((t.no, t.status), ("BS72-063", VERIFIED))

    def test_verified_number_does_not_spread_to_another_frame(self):
        """1 枚が照合一致になると、同じ番号の別の枠まで照合一致になった。"""
        im, ds, ts = self.live(3, 777); ts[1].take({"no": "BS01-003", "name": "", "conf": 0.5, "status": IDENTIFIED, "sources": ["visual"]}, ts[1].look)
        self.eng._after_still("c", im, ds, [self.r("BS01-003", VERIFIED, ("visual", "ocr")), self.r(None, UNKNOWN, ())])
        self.assertEqual([t.status for t in ts], [VERIFIED, IDENTIFIED])

    def test_still_is_not_applied_to_a_card_placed_later(self):
        """静止画の認識中 (1.5〜20 秒) に差し替えたカードへ、前のカードの番号を付けない。"""
        im, ds, (t,) = self.live(777); cam = self.eng.cam("c"); other, _ = scene([self.alike(141)], GRID[:1])
        still_im, _ = scene([card(1)], GRID[:1]); t.since = time.time(); cam.frame = other
        self.eng._after_still("c", still_im, ds, [self.r("BS01-001", src=("visual",))], None, t.since - 5)
        self.assertIsNone(t.no)

    def test_still_number_reaches_a_live_box_that_is_off(self):
        """束の厚みなどで映像の枠がカードからずれると、静止画が毎回読めても、映像は UNK のままだった。"""
        im, (q, _) = scene([card(777), card(3)], GRID[:2]); q = order_quad(q); off = q + np.float32([[0, 0], [70, -50], [100, 80], [0, 70]])
        A = np.float32([[1.6, 0, 340], [0, 1.6, 300]]); wide = cv2.warpAffine(im, A, (2900, 2200), borderValue=(96, 104, 88))      # 静止画は画角も大きさも違う
        ds = [Detection(cv2.transform(q[:, None], A)[:, 0], 0.9, "color", False)]; self.eng.params["auto_learn"] = False
        # d: 撮った後に別のカードへ替わった。e: 画面端で切れたカード (一部だけ見えている印が付く。隠れたカードとして足すと、1 秒足らずで消えた)
        for cam, now, want, part in (("c", im, "BS72-063", False), ("d", scene([card(778), card(3)], GRID[:2])[0], None, False), ("e", im, "BS72-063", True)):
            with self.subTest(cam):
                self.eng.cam(cam).det.detect = lambda *a, **k: [Detection(off.copy(), 0.9, "color", False)]
                here = lambda n: [c for c in self.feed(now, n, cam)["cards"] if quad_iou(np.float32(c["quad"]), off) >= 0.3]      # noqa: E731  (隣のカードは全画面探索で見つかることがある)
                for _ in range(100):
                    cs = here(1)
                    if cs and cs[0]["status"] == UNKNOWN:
                        break
                self.assertEqual([c["no"] for c in cs], [None])
                self.eng._after_still(cam, wide, ds, [self.r("BS72-063") | ({"occluded": True} if part else {})]); t = time.time()
                while time.time() - t < 1.5:
                    cs = here(1)
                self.assertEqual([c["no"] for c in cs], [want])
                if want:
                    self.assertGreater(quad_iou(np.float32(cs[0]["quad"]), q), 0.9, "枠もカードの位置に直る")

    def test_hidden_card_from_the_still_lands_on_the_right_place(self):
        """静止画は映像と画角が違う。画像の大きさの比で移していたため、下側のカードの番号が別の場所に出た。"""
        ids, at = [3, 7, 777], [(300, 300), (800, 300), (380, 330)]
        im, qs = scene([card(i) for i in ids], at); cam = self.eng.cam("c"); cam.frame = im
        A = np.float32([[1.6, 0, 340], [0, 1.6, 700]]); wide = cv2.warpAffine(im, A, (2900, 2900), borderValue=(96, 104, 88))      # 周りが広く写る静止画
        sq = [cv2.transform(q[:, None], A)[:, 0] for q in qs]; ds = [Detection(q, 0.9, "color", False) for q in sq]
        rs = [{**self.r("BS01-003", src=("visual",)), "occluded": True}, self.r("BS01-007", src=("visual",)), self.r(None, UNKNOWN, ())]
        self.assertEqual(inject_still_occluded_tracks(cam, wide, ds, rs, {1, 2}, 2), 0, "位置が合わない時は付けない")
        self.assertEqual(inject_still_occluded_tracks(cam, wide, ds, rs, {1, 2}, 2, still_to_live([(sq[1], qs[1]), (sq[2], qs[2])])), 1)
        self.assertEqual(cam.trk.tracks[-1].no, "BS01-003"); self.assertGreater(quad_iou(cam.trk.tracks[-1].quad, qs[0]), 0.9)

    # ---- 表示の遅れ ----
    def test_number_appears_at_once_after_many_swaps(self):
        """差し替えるたびに前の番号の履歴が残り、5 枚目からは表示まで 6 秒以上かかった。"""
        for i in (3, 7, 11, 19, 23, 31):
            im, _ = scene([card(i)], GRID[:1]); n = self.eng.metrics.counts["identify"]
            self.until(im, lambda cs: cs and cs[0]["no"] == f"BS01-{i:03d}")
            self.assertLessEqual(self.eng.metrics.counts["identify"] - n, 3, f"{i} 枚目の識別回数")

    def test_known_card_on_an_unknown_place_is_not_kept_waiting(self):
        """番号の出ない枠は最大 10 秒間隔でしか識別しない。カードを替えたら待たずに識別する。"""
        im, _ = scene([card(777)], GRID[:1]); self.until(im, lambda cs: cs and cs[0]["status"] == UNKNOWN)
        for t in self.eng.cam("c").trk.tracks:
            t.next_try = time.time() + 60
        self.until(scene([card(3)], GRID[:1])[0], lambda cs: cs and cs[0]["no"] == "BS01-003", 10)

    # ---- 保存 ----
    def test_damaged_files_do_not_stop_the_server(self):
        """学習内容の書き込み中に終了すると、書きかけのファイルを読もうとして次から起動できなかった。"""
        root = self.eng.catalog.root; self.eng.catalog.learn("BS72-084", "名", card(777)); good = (root / "learned.npz").read_bytes()
        for f, data in (("learned.tmp.npz", b""), ("learned.tmp.npz", good[:900]), ("learned.npz", good[:900])):
            with self.subTest(file=f, size=len(data)):
                (root / f).write_bytes(data); c = Catalog(root).load()
                self.assertEqual(c.sources.count("official"), 40); self.assertEqual(bool(c.broken), f == "learned.npz")
        c.learn("BS72-063", "別", card(778)); self.assertEqual((root / "learned.npz.bad").read_bytes(), good[:900], "読めなかった内容は残す")
        self.assertEqual((Catalog(root).load().sources.count("learned"), c.broken), (1, []))

    def test_recognition_continues_when_learning_cannot_be_saved(self):
        """空き容量不足などで保存に失敗すると、静止画の認識そのものが失敗していた。"""
        im, _ = scene([card(777)], [(500, 500)]); self.ocr("BS72-063", 0.95, "弓魔神"); cat = self.eng.catalog; keep = Catalog.save_npz

        def full(*a, **k):
            raise OSError(28, "No space left on device")
        try:
            Catalog.save_npz = staticmethod(full)
            self.assertEqual(self.eng.recognize(im, camera="c")["cards"][0]["no"], "BS72-063")
        finally:
            Catalog.save_npz = staticmethod(keep)
        self.assertIn("learn_not_saved", {f["code"] for f in findings(self.eng.state())}); self.assertEqual(self.saved(), {})
        cat.learn("BS72-084", "", card(778)); self.assertEqual(sorted(self.saved()), ["BS72-063", "BS72-084"], "次の学習でまとめて保存")
        self.assertEqual(cat.save_error, "")

    # ---- 未登録・枠なし ----
    # 🤖 AI 追記 (2026-12-30): ライブ映像でも、枠を作れないカードを全画面探索で見つけて番号を出すこと
    def test_live_finds_card_without_a_box(self):
        im = np.full((960, 1280, 3), (96, 104, 88), np.uint8)
        cv2.rectangle(im, (140, 100), (660, 740), (242, 242, 245), -1)      # 色差で切り出せないよう、白いチラシの上に置く
        for y in range(130, 720, 40):
            cv2.line(im, (160, y), (640, y), (180, 190, 220), 2)
        fg, _ = scene([card(3)], [(380, 340)], size=(960, 1280), scale=0.45, bg=(0, 0, 0), noise=0)
        im[fg.max(2) > 0] = fg[fg.max(2) > 0]
        b = cv2.imencode(".jpg", im)[1].tobytes(); t0 = time.time(); nos = set()
        while time.time() - t0 < 12 and "BS01-003" not in nos:
            nos |= {c["no"] for c in self.eng.submit_frame("c", b)["cards"]}; time.sleep(0.03)
        self.assertIn("BS01-003", nos)
        blank = cv2.imencode(".jpg", np.full_like(im, (96, 104, 88)))[1].tobytes()      # 取り除いたら番号も消える
        for _ in range(60):
            r = self.eng.submit_frame("c", blank); time.sleep(0.03)
        self.assertEqual(r["cards"], [])

    def test_repeated_search_does_not_add_frames(self):
        """探索で見つけた場所を通常の照合で確かめられない時、探すたびに同じカードの UNK 枠が 1 つずつ増えた (60 秒で 5 枠)。"""
        im, _ = scene([card(3), card(7)], [(380, 340), (860, 340)]); cam = self.eng.cam("c"); s = 320 / max(im.shape[:2])
        small = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        for k in range(1, 4):
            occlude.live_scene_search(self.eng, cam, im, small, s, []); self.assertEqual(len(cam.scene["hits"]), 2, f"{k} 回目")

    def test_unknown_card_on_top_is_still_reported(self):
        """識別済みカードの上に未登録カードが重なっている時、その UNK を断片として消さないこと。"""
        im = np.full((1000, 1200, 3), (96, 104, 88), np.uint8)
        im[220:724, 300:660] = card(7)
        im[420:924, 420:780] = card(777)
        cs = self.eng.recognize(im)["cards"]
        self.assertIn("BS01-007", [c["no"] for c in cs])
        self.assertIn("UNK", [c["cardNo"] for c in cs])

    def test_scrap_at_the_edge_of_the_frame_is_not_a_card(self):
        """画面の隅に写った床や物の端を、UNK のカードとして表示した (要求仕様のサンプル動画で発生)。1/3 より大きく写った物は残す。"""
        base, _ = scene([card(3), card(7)], GRID[:2])     # 1 枚は 198 x 277 px
        for w, h, want in ((90, 110, 0), (160, 230, 1)):
            with self.subTest(w=w, h=h):
                im = base.copy(); im[-h:, -w:] = (40, 60, 120)
                self.assertEqual([c["cardNo"] for c in self.eng.recognize(im)["cards"]], ["BS01-003", "BS01-007"] + ["UNK"] * want)
                self.eng.cams.clear(); self.until(im, lambda cs: {"BS01-003", "BS01-007"} <= {c["no"] for c in cs})
                self.assertEqual([c["cardNo"] for c in self.feed(im, 12)["cards"]], ["BS01-003", "BS01-007"] + ["UNK"] * want)


if __name__ == "__main__":
    unittest.main()
