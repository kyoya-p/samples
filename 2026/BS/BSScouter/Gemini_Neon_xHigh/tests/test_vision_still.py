"""Real end-to-end verification on sample_still.jpg (6 Battle Spirits cards, zero prior index)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.main import create_app
from server.storage import ScouterStorage

SAMPLE_STILL = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_still.jpg")
EXPECTED_CARDS = {
    "26RBS01-116",
    "BS72-063",
    "26RBS01-039",
    "BS72-CX03",
    "26RSD03-002",
    "BS72-084",
}
TOKENS = {
    "admin": "bsa_still_admin_1234",
    "camera": "bsc_still_camera_1234",
    "viewer": "bsv_still_viewer_1234",
}


@pytest.mark.skipif(not SAMPLE_STILL.exists(), reason="sample_still.jpg not available")
def test_still_6_cards_cold_recognition_and_overlay(tmp_path: Path):
    storage = ScouterStorage(db_path=tmp_path / "still.db")
    # 🤖 AI 修正 (2026-12-28): テスト用スナップショットを tmp_path へ分離
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {TOKENS['admin']}"}

    # Ensure cold start (empty visual index)
    assert client.get("/api/v1/index", headers=headers).json()["count"] == 0

    still_bytes = SAMPLE_STILL.read_bytes()
    resp = client.post(
        "/api/v1/recognize?include_overlay_base64=true",
        files={"file": ("sample_still.jpg", still_bytes, "image/jpeg")},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["detected_count"] == 6, f"Expected 6 cards, got {data['detected_count']}"
    recognized = {c["card_no"] for c in data["cards"] if c.get("card_no")}
    # 🤖 AI 追記 (2026-12-28): cardNo / cardName 出力項目を検証
    card_names = {c["cardNo"]: c["cardName"] for c in data["cards"]}
    print(f"\n[STILL] recognized={sorted(recognized)} names={card_names} timings={data['timings_ms']}")
    assert recognized == EXPECTED_CARDS, f"Mismatch: got {recognized}, expected {EXPECTED_CARDS}"
    assert all(c["cardNo"] in EXPECTED_CARDS and bool(c["cardName"]) for c in data["cards"])
    assert data.get("overlay_jpeg_base64"), "Overlay base64 missing"

    # Verify latest overlay JPEG & debug crop endpoints work
    r_ov = client.get("/api/v1/latest/overlay.jpg", headers=headers)
    assert r_ov.status_code == 200 and r_ov.content[:3] == b"\xff\xd8\xff"

    fid = data["frame_id"]
    r_card = client.get(f"/api/v1/diag/frames/{fid}/card/1.jpg", headers=headers)
    r_roi = client.get(f"/api/v1/diag/frames/{fid}/roi/1.jpg", headers=headers)
    assert r_card.status_code == 200 and r_card.content[:3] == b"\xff\xd8\xff"
    assert r_roi.status_code == 200 and r_roi.content[:3] == b"\xff\xd8\xff"

    # Verify hybrid_v2 auto-learned all 6 cards into VisualMemoryIndex
    idx = client.get("/api/v1/index", headers=headers).json()
    assert idx["count"] == 6
