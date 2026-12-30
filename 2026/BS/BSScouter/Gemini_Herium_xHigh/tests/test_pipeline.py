from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from server.catalog import CardCatalog, extract_card_codes
from server.config import RuntimeConfig, load_raw_config
from server.detector import CardDetector
from server.pipeline import RecognitionPipeline
from server.recognizers.ocr_engine import WinOCRRecognizer, extract_title_candidate  # 🤖 未登録カード名抽出テスト用
from server.telemetry import TelemetryStore

SAMPLE_STILL = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_still.jpg")
SAMPLE_VIDEO = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_video.mp4")


def test_extract_card_codes_classic_and_modern():
    assert extract_card_codes("BS72-063")[0][0] == "BS72-063"
    assert extract_card_codes("BS72 CX03")[0][0] == "BS72-CX03"
    assert extract_card_codes("BS72-084")[0][0] == "BS72-084"
    assert extract_card_codes("26RBS01-116")[0][0] == "26RBS01-116"
    assert extract_card_codes("26RSD03002")[0][0] == "26RSD03-002"
    # OCR confusion tolerance (O->0, 8->B)
    res = extract_card_codes("TO26R8S01-116")
    assert any(code == "26RBS01-116" for code, _ in res)


def test_catalog_title_fuzzy_match():
    cat = CardCatalog()
    hit1 = cat.match_title(["ダブルヴォーテックス"])
    assert hit1 is not None and hit1[0].card_no == "26RBS01-116"
    hit2 = cat.match_title(["ー弓麗神"])
    assert hit2 is not None and hit2[0].card_no == "BS72-063"
    hit3 = cat.match_title(["ハンマーグラウ"])
    assert hit3 is not None and hit3[0].card_no == "26RBS01-039"
    hit4 = cat.match_title(["′、ツファー"])
    assert hit4 is not None and hit4[0].card_no == "26RSD03-002"


def test_detector_sample_still_6_cards():
    img = cv2.imread(str(SAMPLE_STILL))
    assert img is not None
    det = CardDetector()
    cards, ms = det.detect(img, fast_mode=False)
    assert len(cards) == 6
    assert ms > 0
    for c in cards:
        assert c.crop_bgr.shape[0] > c.crop_bgr.shape[1]  # normalized portrait orientation
        assert c.score >= 0.70


def test_pipeline_hybrid_still_and_video_tracking():
    raw = load_raw_config()
    cfg = RuntimeConfig.from_raw(raw)
    cat = CardCatalog()
    tel = TelemetryStore()
    pipe = RecognitionPipeline(cfg, cat, tel)

    still = cv2.imread(str(SAMPLE_STILL))
    assert still is not None
    res_still = pipe.process_frame(still, is_still=True, include_overlay_b64=True, save_snapshot=True, allow_skip=False)
    assert res_still.card_count == 6
    assert res_still.overlay_image_b64 is not None
    assert res_still.snapshot_id is not None

    # Video warm pass (first 20 frames)
    cap = cv2.VideoCapture(str(SAMPLE_VIDEO))
    frame_results = []
    for _ in range(20):
        ok, frame = cap.read()
        if not ok:
            break
        r = pipe.process_frame(frame, is_still=False, include_overlay_b64=False, save_snapshot=False, allow_skip=False)
        frame_results.append(r)
    cap.release()

    assert len(frame_results) == 20
    assert all(r.card_count == 6 for r in frame_results)
    mean_det = float(np.mean([r.detect_ms for r in frame_results]))
    assert mean_det < 150.0
    # Feature enrollment + tracking should keep memory bounded
    assert tel.memory_stats()["snapshots_buffer_len"] <= raw["memory"]["max_snapshots"]


# 🤖 未登録カードでもタイトル帯OCRからカード名を汎用抽出でき、識別不可時は "UNK" を返すことを確認
def test_unk_and_unregistered_card_name_extraction(tmp_path):
    # Empty catalog ensures zero hardcoded card dependency
    empty_cat = CardCatalog(path=tmp_path / "empty_catalog.json")
    assert len(empty_cat.by_no) == 0

    name, sc = extract_title_candidate(["ドラゴンブレイク", "フラッシュ: コスト4以下を破壊する。"])
    assert name == "ドラゴンブレイク" and sc >= 0.50

    # Run real WinOCR against sample_still.jpg with EMPTY catalog
    still = cv2.imread(str(SAMPLE_STILL))
    assert still is not None
    det = CardDetector()
    cards, _ = det.detect(still, fast_mode=False)
    win = WinOCRRecognizer(empty_cat)
    extracted_names = []
    for c in cards:
        r = win.recognize(c.crop_bgr)
        # Never emit legacy "UNKNOWN"
        assert r.card_no != "UNKNOWN"
        if r.card_name:
            extracted_names.append(r.card_name)
    # At least 4 of 6 cards should yield real Japanese titles directly from OCR with empty catalog
    assert len(extracted_names) >= 4
    assert any("ダブルヴォーテックス" in n for n in extracted_names)
    assert any("ハンマーグラウ" in n for n in extracted_names)
    assert any("キズナフィールド" in n for n in extracted_names)


# 🤖 未認識スチル時の原画像・マスク・オーバーレイ・切出/番号ROI・解析ログ自動保存を検証
def test_auto_capture_on_unrecognized_still(tmp_path):
    raw = load_raw_config()
    cfg = RuntimeConfig.from_raw(raw)
    cat = CardCatalog()
    tel = TelemetryStore(max_captures=5)
    tel.captures_dir = tmp_path / "captures"
    tel.captures_dir.mkdir(parents=True, exist_ok=True)
    pipe = RecognitionPipeline(cfg, cat, tel)
    pipe.registry.switch("fast_feature")  # cold -> all 6 cards UNK

    still = cv2.imread(str(SAMPLE_STILL))
    res = pipe.process_frame(still, is_still=True, include_overlay_b64=True, save_snapshot=True, allow_skip=False)
    assert res.mode == "still"
    assert res.card_count == 6
    assert all(c.card_no == "UNK" for c in res.cards)
    assert res.capture_id is not None

    meta = tel.get_capture(res.capture_id)
    assert meta is not None
    assert meta["trigger"] == "unrecognized_still"
    assert meta["unk_count"] == 6
    cdir = tel.captures_dir / res.capture_id
    assert (cdir / "original.jpg").is_file()
    assert (cdir / "overlay.jpg").is_file()
    assert any(p.name.startswith("mask_") and p.suffix == ".png" for p in cdir.iterdir())
    assert (cdir / "cards" / "card_1_crop.jpg").is_file()
    assert (cdir / "cards" / "card_1_code_roi.jpg").is_file()
    assert (cdir / "cards" / "card_1_title_roi.jpg").is_file()
    assert (cdir / "meta.json").is_file()
