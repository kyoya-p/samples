"""🤖 AI 新規作成 (2026-12-28): 撮影モード(ライブ/スチル)・UNK表記・未登録カード日本語名抽出・自動情報採取の自動検証テスト。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from server.main import create_app
from server.storage import ScouterStorage
from server.vision import bs_parser
from server.vision.detector import CardDetector
from server.vision.overlay import _get_jp_font, render_overlay
from server.vision.title_ocr import JapaneseTitleExtractor

SAMPLE_STILL = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_still.jpg")
TOKENS = {
    "admin": "bsa_v2_admin_token_1234",
    "camera": "bsc_v2_camera_token_1234",
    "viewer": "bsv_v2_viewer_token_1234",
}


def _make_unrecognized_card_jpeg() -> bytes:
    """高コントラスト矩形カード（番号なし -> UNK になる画像）を生成する。"""
    canvas = np.full((720, 960, 3), 70, dtype=np.uint8)
    rng = np.random.default_rng(42)
    card = rng.integers(90, 230, (440, 300, 3), dtype=np.uint8)
    # 枠線をつけて検出安定化
    cv2.rectangle(card, (0, 0), (299, 439), (245, 245, 245), 6)
    canvas[140:580, 330:630] = card
    ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    return buf.tobytes()


def _make_synthetic_unregistered_bs61_card() -> np.ndarray:
    """KNOWN_CARD_TITLES 未登録の旧枠カード(BS61-022 / G∴B モンカラー)風の正規化カード画像を生成する。"""
    card = np.full((1290, 885, 3), 235, dtype=np.uint8)
    # 上部タイトル帯(白背景黒文字)
    cv2.rectangle(card, (160, 36), (820, 140), (248, 248, 248), -1)
    pil = Image.fromarray(cv2.cvtColor(card, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)
    f_title = _get_jp_font(48)
    draw.text((220, 56), "G∴B モンカラー", font=f_title, fill=(15, 15, 15))
    return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)


def test_still_mode_and_live_resume(tmp_path: Path):
    storage = ScouterStorage(db_path=tmp_path / "mode.db")
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
    client = TestClient(app)
    h_viewer = {"Authorization": f"Bearer {TOKENS['viewer']}"}

    # 初期状態は live モード
    r0 = client.get("/api/v1/capture/mode", headers=h_viewer)
    assert r0.status_code == 200
    assert r0.json()["mode"] == "live"

    # PC側からスチル撮影APIを叩くと still モードへ遷移し、オーバーレイが /api/v1/still/overlay.jpg で取得可能
    still_jpg = SAMPLE_STILL.read_bytes() if SAMPLE_STILL.exists() else _make_unrecognized_card_jpeg()
    r_still = client.post(
        "/api/v1/capture/still?include_overlay_base64=true",
        files={"file": ("still.jpg", still_jpg, "image/jpeg")},
        headers=h_viewer,
    )
    assert r_still.status_code == 200
    d_still = r_still.json()
    assert d_still["source"] == "still_capture"
    assert d_still["capture_mode"] == "still"
    assert d_still["overlay_url"] == "/api/v1/still/overlay.jpg"
    assert d_still.get("overlay_jpeg_base64")

    assert client.get("/api/v1/capture/mode", headers=h_viewer).json()["mode"] == "still"
    r_ov = client.get("/api/v1/still/overlay.jpg", headers=h_viewer)
    assert r_ov.status_code == 200 and r_ov.content[:3] == b"\xff\xd8\xff"

    # ライブ復帰 API
    r_live = client.post("/api/v1/capture/mode", json={"mode": "live"}, headers=h_viewer)
    assert r_live.status_code == 200
    assert r_live.json()["mode"] == "live"

    # スマホカメラ WS からの still_next -> still_ack & resume_live -> mode_changed
    with client.websocket_connect(f"/ws/camera?token={TOKENS['camera']}") as ws:
        ws.send_json({"type": "still_next", "request_id": "req-001"})
        ws.send_bytes(_make_unrecognized_card_jpeg())
        ack = ws.receive_json()
        assert ack["type"] == "still_ack"
        assert ack["mode"] == "still"
        assert ack["overlay_url"] == "/api/v1/still/overlay.jpg"
        assert ack["detected_count"] >= 1
        assert ack["cards"][0]["cardNo"] == "UNK"

        ws.send_json({"type": "resume_live"})
        m_ack = ws.receive_json()
        assert m_ack["type"] == "mode_changed"
        assert m_ack["mode"] == "live"


def test_unk_label_and_japanese_overlay_rendering(tmp_path: Path):
    storage = ScouterStorage(db_path=tmp_path / "unk.db")
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
    client = TestClient(app)
    h_viewer = {"Authorization": f"Bearer {TOKENS['viewer']}"}

    # 識別不可カードで cardNo == "UNK" となること
    r = client.post(
        "/api/v1/recognize?include_overlay_base64=false",
        files={"file": ("unk.jpg", _make_unrecognized_card_jpeg(), "image/jpeg")},
        headers=h_viewer,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["detected_count"] == 1
    assert data["cards"][0]["card_no"] is None
    assert data["cards"][0]["cardNo"] == "UNK"

    # 日本語カード名 + UNK の PIL オーバーレイ描画が正常かつ差分ピクセルを生成すること
    blank = np.full((600, 800, 3), 40, dtype=np.uint8)
    cards = [
        {
            "index": 1,
            "card_no": "BS61-022",
            "cardNo": "BS61-022",
            "card_name": "G∴B モンカラー",
            "cardName": "G∴B モンカラー",
            "confidence": 0.91,
            "engine_short": "OCR",
            "needs_keyframe": False,
            "polygon": [[60, 80], [340, 80], [340, 480], [60, 480]],
        },
        {
            "index": 2,
            "card_no": None,
            "cardNo": "UNK",
            "card_name": "",
            "cardName": "",
            "confidence": 0.0,
            "engine_short": "OCR",
            "needs_keyframe": True,
            "polygon": [[420, 80], [700, 80], [700, 480], [420, 480]],
        },
    ]
    rendered, dt_ms = render_overlay(
        blank,
        cards,
        {"fps": 15.0, "detect_ms": 18.0, "infer_ms_per_card": 1.2, "model_id": "hybrid_v2", "mode": "STILL"},
    )
    assert rendered.shape == blank.shape
    assert dt_ms < 250.0
    assert int(np.abs(rendered.astype(np.int16) - blank.astype(np.int16)).sum()) > 10000


def test_unregistered_card_japanese_title_ocr_and_visual_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # 1. 合成した未登録旧枠カード (BS61-022 / G∴B モンカラー) からタイトル帯OCRがカタカナ名を抽出できること
    extractor = JapaneseTitleExtractor(onnx_threads=2)
    synth_card = _make_synthetic_unregistered_bs61_card()
    extracted = extractor.extract_titles_batch([synth_card], ["BS61-022"])
    title_txt, title_score, _crop = extracted[0]
    print(f"\n[SYNTH BS61-022 TITLE] extracted='{title_txt}' score={title_score}")
    # カタカナ「ン/ソ」の微細なOCR揺らぎを許容しつつ未登録タイトル帯抽出を検証
    assert "モ" in title_txt and "カラー" in title_txt

    # 2. 実画像 sample_still.jpg でも KNOWN_CARD_TITLES を空にした状態で未登録カード名をOCR抽出し VisualMemory に保持できること
    if SAMPLE_STILL.exists():
        monkeypatch.setattr(bs_parser, "KNOWN_CARD_TITLES", {})
        storage = ScouterStorage(db_path=tmp_path / "unreg.db")
        app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
        client = TestClient(app)
        h_admin = {"Authorization": f"Bearer {TOKENS['admin']}"}

        r = client.post(
            "/api/v1/recognize?include_overlay_base64=false",
            files={"file": ("still.jpg", SAMPLE_STILL.read_bytes(), "image/jpeg")},
            headers=h_admin,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["recognized_count"] == 6
        names = {c["cardNo"]: c["cardName"] for c in d["cards"]}
        print(f"[UNREGISTERED STILL OCR TITLES] {names}")
        # 既知辞書ゼロでも複数枚の日本語カード名が直接OCR抽出されること
        non_empty = [v for v in names.values() if v]
        assert len(non_empty) >= 4
        assert any("アルテミス" in v for v in non_empty)
        assert any("ダブルヴォーテックス" in v or "ヴォーテックス" in v for v in non_empty)

        # VisualMemoryIndex にも抽出したカード名が永続化されていること
        idx_entries = client.get("/api/v1/index", headers=h_admin).json()["entries"]
        assert len(idx_entries) == 6
        assert sum(1 for e in idx_entries if e.get("card_name")) >= 4


def test_auto_snapshot_on_fail_and_still_unresolved(tmp_path: Path):
    snaps_dir = tmp_path / "snapshots"
    storage = ScouterStorage(db_path=tmp_path / "snap.db")
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=snaps_dir)
    client = TestClient(app)
    h_viewer = {"Authorization": f"Bearer {TOKENS['viewer']}"}

    # 1. スチル未認識(UNK含む)時に data/snapshots/ へ自動採取されること
    r_still = client.post(
        "/api/v1/capture/still?include_overlay_base64=false",
        files={"file": ("unk.jpg", _make_unrecognized_card_jpeg(), "image/jpeg")},
        headers=h_viewer,
    )
    assert r_still.status_code == 200
    d_still = r_still.json()
    snap_id_1 = d_still.get("snapshot_id")
    assert snap_id_1, "Expected automatic snapshot_id on unresolved still capture"

    # 詳細APIと個別ファイル取得APIを検証（原画像・オーバーレイ・両向きカード・両向きROI・analysis.json）
    det1 = client.get(f"/api/v1/diag/snapshots/{snap_id_1}", headers=h_viewer)
    assert det1.status_code == 200
    manifest1 = det1.json()
    assert manifest1["trigger"] == "still_unresolved"
    for required_file in ("raw.jpg", "overlay.jpg", "card_1_0deg.jpg", "card_1_180deg.jpg", "roi_1_0deg.jpg", "roi_1_180deg.jpg", "analysis.json"):
        assert required_file in manifest1["files"], f"Missing {required_file} in {manifest1['files']}"
        rf = client.get(f"/api/v1/diag/snapshots/{snap_id_1}/files/{required_file}", headers=h_viewer)
        assert rf.status_code == 200 and len(rf.content) > 50

    # パストラバーサル防御確認
    assert client.get(f"/api/v1/diag/snapshots/{snap_id_1}/files/..%2F..%2Fsecret", headers=h_viewer).status_code == 404

    # 2. 不合格(fail)判定送信時にも自動採取されること
    r_fail = client.post(
        "/api/v1/eval/judgment",
        json={"verdict": "fail", "comment": "カード番号がUNKになった", "frame_id": d_still["frame_id"]},
        headers=h_viewer,
    )
    assert r_fail.status_code == 200
    d_fail = r_fail.json()
    snap_id_2 = d_fail.get("snapshot_id")
    assert snap_id_2 and snap_id_2 != snap_id_1

    # 一覧APIに2件とも現れること & diag/summary にも反映されること
    snaps = client.get("/api/v1/diag/snapshots", headers=h_viewer).json()["snapshots"]
    ids = {s["snapshot_id"] for s in snaps}
    assert {snap_id_1, snap_id_2}.issubset(ids)
    summary = client.get("/api/v1/diag/summary", headers=h_viewer).json()
    assert len(summary["recent_snapshots"]) >= 2


# 🤖 AI 追記 (2026-12-29): re-ck 回帰テスト — 26Rサフレアリティ/公式辞書補完・350KB超ライブWS高速維持・実機スナップショット再認識
def test_parser_modern_26r_subrarity_and_official_catalog():
    p = bs_parser.parse_bs_card_no("26RSD03-X01", 0.92)
    assert p is not None and p.card_no == "26RSD03-X01"
    p77 = bs_parser.parse_bs_card_no("BS77-001", 0.90)
    assert p77 is not None and p77.card_no == "BS77-001"
    assert bs_parser.lookup_known_title("BS61-022") == "G∴B モンカラー"
    assert bs_parser.lookup_known_title("26RSD03-X01") == "甲手スクィード"
    assert bs_parser.lookup_known_title("BS72-035") == "ムーンライト・レッサーパンダ"


def test_ws_large_live_frame_stays_fast_live_mode(tmp_path: Path):
    """350KB超の通常1080pライブフレームが誤ってstill扱いにならず、ライブ高速モード(<100ms/枚)を維持すること。"""
    storage = ScouterStorage(db_path=tmp_path / "live_fast.db")
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
    client = TestClient(app)

    # 400KB超になる高エントロピー1080x1920画像を生成
    rng = np.random.default_rng(7)
    canvas = rng.integers(30, 220, (1920, 1080, 3), dtype=np.uint8)
    cv2.rectangle(canvas, (150, 300), (500, 810), (245, 245, 245), 8)
    ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    assert ok and len(buf.tobytes()) > 350_000

    with client.websocket_connect(f"/ws/camera?token={TOKENS['camera']}") as ws:
        ws.send_bytes(buf.tobytes())
        ack = ws.receive_json()
        assert ack["type"] == "ack"
        assert ack["timings_ms"]["infer_per_card"] <= 100.0

    # 直近フレームソースが "still" ではなく "ws_camera" であること
    frames = app.state.diag.list_frames(limit=5)
    assert frames and frames[0]["source"] == "ws_camera"


REAL_SNAP_164744 = Path(
    r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Neon_xHigh\data\snapshots\20261228_164744_still_unresolved_f_1798444060393_397b7e\raw.jpg"
)
REAL_SNAP_164730 = Path(
    r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Neon_xHigh\data\snapshots\20261228_164730_still_unresolved_f_1798444047333_1bc7cc\raw.jpg"
)
REAL_TABLE_GROUND_TRUTH = {
    "BS72-035",
    "BS73-X04",
    "BS73-038",
    "26RBS01-039",
    "26RSD03-X01",
    "BS61-022",
}


@pytest.mark.skipif(not REAL_SNAP_164744.exists(), reason="Real-device snapshot 164744 not present")
def test_real_device_snapshots_recognition_and_zero_false_positives(tmp_path: Path):
    storage = ScouterStorage(db_path=tmp_path / "real_snap.db")
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
    client = TestClient(app)
    h_viewer = {"Authorization": f"Bearer {TOKENS['viewer']}"}

    r1 = client.post(
        "/api/v1/capture/still?include_overlay_base64=false",
        files={"file": ("raw.jpg", REAL_SNAP_164744.read_bytes(), "image/jpeg")},
        headers=h_viewer,
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["detected_count"] == 6
    rec1 = {c["cardNo"]: c["cardName"] for c in d1["cards"] if c["cardNo"] != "UNK"}
    assert len(rec1) >= 3
    assert set(rec1.keys()).issubset(REAL_TABLE_GROUND_TRUTH), f"Unexpected false positive: {rec1}"
    assert all(bool(v) for v in rec1.values())

    if REAL_SNAP_164730.exists():
        # VisualMemoryをクリアしてコールド評価
        app.state.pipeline.visual_engine.clear()
        r2 = client.post(
            "/api/v1/capture/still?include_overlay_base64=false",
            files={"file": ("raw2.jpg", REAL_SNAP_164730.read_bytes(), "image/jpeg")},
            headers=h_viewer,
        )
        assert r2.status_code == 200
        d2 = r2.json()
        rec2 = {c["cardNo"]: c["cardName"] for c in d2["cards"] if c["cardNo"] != "UNK"}
        assert len(rec2) >= 4
        assert set(rec2.keys()).issubset(REAL_TABLE_GROUND_TRUTH), f"Unexpected false positive: {rec2}"
