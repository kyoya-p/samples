"""Real end-to-end live-video & WebSocket camera verification on sample_video.mp4."""

from __future__ import annotations

from pathlib import Path

import cv2
import pytest
from fastapi.testclient import TestClient

from server.main import create_app
from server.storage import ScouterStorage

SAMPLE_STILL = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_still.jpg")
SAMPLE_VIDEO = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_video.mp4")
EXPECTED_CARDS = {
    "26RBS01-116",
    "BS72-063",
    "26RBS01-039",
    "BS72-CX03",
    "26RSD03-002",
    "BS72-084",
}
TOKENS = {
    "admin": "bsa_video_admin_1234",
    "camera": "bsc_video_camera_1234",
    "viewer": "bsv_video_viewer_1234",
}


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample_video.mp4 not available")
def test_video_cold_vs_warm_and_ws_streaming(tmp_path: Path):
    storage = ScouterStorage(db_path=tmp_path / "video.db")
    # 🤖 AI 修正 (2026-12-28): テスト用スナップショットを tmp_path へ分離
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
    client = TestClient(app)
    h_admin = {"Authorization": f"Bearer {TOKENS['admin']}"}

    # 1. Cold video (no prior keyframe): should still detect 6 cards at >=10 FPS and request keyframe honestly
    cold = app.state.pipeline.analyze_video_path(str(SAMPLE_VIDEO), max_frames=30, render_every=5, reset_tracker=True)
    print(f"\n[VIDEO COLD] fps={cold['achieved_fps']} det={cold['avg_detected_cards']} det_ms={cold['detect_ms_avg']}")
    assert cold["avg_detected_cards"] >= 5.5
    assert cold["achieved_fps"] >= 10.0
    assert cold["last_frame"]["needs_keyframe"] is True

    # 2. Simulate Camera App responding to request_keyframe with 1 high-res still frame
    if SAMPLE_STILL.exists():
        r_kf = client.post(
            "/api/v1/recognize?include_overlay_base64=false",
            files={"file": ("still.jpg", SAMPLE_STILL.read_bytes(), "image/jpeg")},
            headers=h_admin,
        )
        assert r_kf.status_code == 200
        assert r_kf.json()["recognized_count"] == 6

        # 3. Warm live video over all frames: should detect & identify all 6 cards at >=10 FPS and <100ms/card!
        warm = app.state.pipeline.analyze_video_path(str(SAMPLE_VIDEO), max_frames=60, render_every=3, reset_tracker=True)
        print(
            f"[VIDEO WARM] fps={warm['achieved_fps']} det={warm['avg_detected_cards']} "
            f"rec={warm['avg_recognized_cards']} det_ms={warm['detect_ms_avg']} "
            f"inf_ms={warm['infer_ms_per_card_avg']} cards={warm['recognized_card_frequencies']}"
        )
        assert warm["achieved_fps"] >= 10.0
        assert warm["detect_ms_avg"] <= 100.0
        assert warm["infer_ms_per_card_avg"] <= 100.0
        assert warm["avg_detected_cards"] >= 5.8
        assert set(warm["recognized_card_frequencies"].keys()) == EXPECTED_CARDS

    # 4. Test real WebSocket /ws/camera streaming + ACK pacing hints
    cap = cv2.VideoCapture(str(SAMPLE_VIDEO))
    ok, frame = cap.read()
    cap.release()
    assert ok
    ok_enc, jpg = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    assert ok_enc

    with client.websocket_connect(f"/ws/camera?token={TOKENS['camera']}") as ws:
        ws.send_bytes(jpg.tobytes())
        ack = ws.receive_json()
        assert ack["type"] == "ack"
        assert ack["detected_count"] == 6
        assert "client_hints" in ack
