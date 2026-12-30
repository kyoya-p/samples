# 🤖[AI 生成 (Claude)]
"""サンプル画像を使う検出・照合の試験。"""

import struct

import cv2
import numpy as np
import pytest

from conftest import TRUTH

from bsscouter import images
from bsscouter.detector import CardDetector
from bsscouter.gallery import Gallery
from bsscouter.rectify import flip180, rectify


def test_detects_six_cards_in_still(still):
    dets = CardDetector().detect(still)
    assert len(dets) == 6
    # 読み順: 3 段 x 左右
    xs = [d.center[0] for d in dets]
    ys = [d.center[1] for d in dets]
    assert all(xs[i] < xs[i + 1] for i in (0, 2, 4))
    assert ys[1] < ys[2] and ys[3] < ys[4]


def test_detects_six_cards_in_every_video_frame(video_frames):
    detector = CardDetector()
    counts = [len(detector.detect(f)) for f in video_frames]
    assert counts == [6] * len(video_frames)


def test_empty_table_has_no_cards():
    rng = np.random.default_rng(0)
    table = np.clip(rng.normal((110, 120, 90), 6, (960, 540, 3)), 0, 255).astype(np.uint8)
    assert CardDetector().detect(table) == []


@pytest.fixture(scope="module")
def enrolled(still):
    gallery = Gallery(None)
    for number, det in zip(TRUTH, CardDetector().detect(still)):
        assert gallery.add(number, rectify(still, det.quad), confirmed=True, source="test")
    return gallery


def test_video_cards_match_gallery_enrolled_from_still(enrolled, video_frames):
    detector = CardDetector()
    wrong, unknown, total = 0, 0, 0
    for frame in video_frames[::5]:
        for number, det in zip(TRUTH, detector.detect(frame)):
            match = enrolled.match(rectify(frame, det.quad, 504))
            total += 1
            unknown += match is None
            wrong += match is not None and match.card_no != number
    assert total >= 200
    assert wrong == 0
    assert unknown <= total * 0.02


def test_upside_down_card_still_matches(enrolled, still):
    det = CardDetector().detect(still)[0]
    match = enrolled.match(flip180(rectify(still, det.quad, 504)))
    assert match.card_no == TRUTH[0] and match.orientation == 180


def test_unregistered_cards_are_not_matched(still):
    dets = CardDetector().detect(still)
    gallery = Gallery(None)
    gallery.add(TRUTH[0], rectify(still, dets[0].quad), confirmed=True, source="test")
    for det in dets[1:]:
        assert gallery.match(rectify(still, det.quad, 504)) is None


def test_gallery_persists_and_user_confirmation_replaces_auto_entry(tmp_path, still):
    det = CardDetector().detect(still)[1]
    card = rectify(still, det.quad)
    gallery = Gallery(tmp_path)
    assert gallery.add("BS72-053", card, confirmed=False, source="ocr")
    assert gallery.add("BS72-063", card, confirmed=True, source="user")
    reloaded = Gallery(tmp_path)
    assert [c["card_no"] for c in reloaded.summary()] == ["BS72-063"]
    assert reloaded.match(rectify(still, det.quad, 504)).confirmed
    assert reloaded.remove("BS72-063") == 1
    assert len(Gallery(tmp_path)) == 0


def test_user_confirmed_entry_wins_over_lookalike_auto_entry(still):
    det = CardDetector().detect(still)[1]
    card = rectify(still, det.quad)
    gallery = Gallery(None)
    gallery.add("BS72-063", card, confirmed=True, source="user")
    gallery.add("BS72-053", card, confirmed=False, source="ocr")  # 確認後に届いた誤読
    match = gallery.match(rectify(still, det.quad, 504))
    assert match.card_no == "BS72-063" and match.confirmed


def test_gallery_refuses_non_card_numbers(tmp_path, still):
    assert not Gallery(tmp_path).add("../../x", still, confirmed=True, source="user")


def test_image_headers_are_checked_before_decoding():
    ok, jpg = cv2.imencode(".jpg", np.zeros((48, 64, 3), np.uint8))
    assert images.image_size(jpg.tobytes()) == (64, 48)
    huge = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 60000, 60000) + b"\0" * 8
    with pytest.raises(images.BadImage):
        images.decode(huge)
    with pytest.raises(images.BadImage):
        images.decode(b"not an image")
