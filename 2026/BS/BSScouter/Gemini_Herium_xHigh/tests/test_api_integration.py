from __future__ import annotations

from pathlib import Path
import shutil

from fastapi.testclient import TestClient

from server.main import TELEMETRY, TOKENS, app  # 🤖 自動採取テスト後のクリーンアップ用に TELEMETRY を参照

SAMPLE_STILL = Path(r"C:\Users\kyoya\projs\samples\2026\BS\BSScouter\Gemini_Herium\samples\sample_still.jpg")


def test_health_and_security_headers():
    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["ports"]["http"] == 8103
    assert data["ports"]["https"] == 8503
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Cache-Control") == "no-store"
    assert r.headers.get("X-Request-ID")


def test_ui_pages_served_offline():
    client = TestClient(app)
    idx = client.get("/")
    assert idx.status_code == 200
    assert "BSCardScouter" in idx.text
    # Guarantee zero external CDN URLs
    assert "cdn.jsdelivr" not in idx.text and "fonts.googleapis" not in idx.text

    cam = client.get("/camera")
    assert cam.status_code == 200
    assert "定点カメラ" in cam.text


def test_rbac_auth_enforcement():
    client = TestClient(app)
    # Force strict auth check even from loopback TestClient
    r_unauth = client.post(
        "/api/config/model",
        json={"model": "fast_feature"},
        headers={"X-Strict-Auth": "true"},
    )
    assert r_unauth.status_code == 401

    # Viewer token cannot switch models (admin only -> 403)
    r_forbid = client.post(
        "/api/config/model",
        json={"model": "fast_feature"},
        headers={"X-Strict-Auth": "true", "Authorization": f"Bearer {TOKENS.viewer}"},
    )
    assert r_forbid.status_code == 403

    # Camera token cannot switch models (admin only -> 403)
    r_cam_forbid = client.post(
        "/api/config/model",
        json={"model": "fast_feature"},
        headers={"X-Strict-Auth": "true", "Authorization": f"Bearer {TOKENS.camera}"},
    )
    assert r_cam_forbid.status_code == 403

    # Admin token succeeds
    r_ok = client.post(
        "/api/config/model",
        json={"model": "hybrid", "power_mode": "balanced"},
        headers={"X-Strict-Auth": "true", "Authorization": f"Bearer {TOKENS.admin}"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["config"]["active_model"] == "hybrid"


def test_recognize_model_switch_diagnostics_and_feedback():
    client = TestClient(app)
    # Reject invalid image bytes cleanly
    r_bad = client.post(
        "/api/recognize/image",
        files={"file": ("bad.jpg", b"not-an-image", "image/jpeg")},
    )
    assert r_bad.status_code == 400

    # Real still recognition
    img_bytes = SAMPLE_STILL.read_bytes()
    r_img = client.post(
        "/api/recognize/image?include_overlay=true",
        files={"file": ("sample_still.jpg", img_bytes, "image/jpeg")},
    )
    assert r_img.status_code == 200
    body = r_img.json()
    assert body["card_count"] == 6
    assert body["overlay_image_b64"]
    assert body["snapshot_id"]

    # Binary overlay endpoint
    r_ov = client.get("/api/latest/overlay.jpg")
    assert r_ov.status_code == 200
    assert r_ov.headers["content-type"] == "image/jpeg"

    # Track crop endpoint
    tid = body["cards"][0]["track_id"]
    r_crop = client.get(f"/api/diagnostics/crops/{tid}")
    assert r_crop.status_code == 200

    # Model switching (fast_feature -> local_vlm check -> back to hybrid)
    assert client.post("/api/config/model", json={"model": "fast_feature"}).status_code == 200
    assert client.post("/api/config/model", json={"model": "invalid_model"}).status_code == 400
    assert client.post("/api/config/model", json={"model": "hybrid", "power_mode": "eco"}).status_code == 200
    assert client.post("/api/config/model", json={"model": "hybrid", "power_mode": "balanced"}).status_code == 200

    # LLM diagnostics endpoints
    r_sum = client.get("/api/diagnostics/summary")
    assert r_sum.status_code == 200
    assert "recommendations" in r_sum.json()
    assert "memory" in r_sum.json()

    r_rep = client.get("/api/diagnostics/report")
    assert r_rep.status_code == 200
    assert "BSCardScouter 診断レポート" in r_rep.text

    r_snaps = client.get("/api/diagnostics/snapshots")
    assert r_snaps.status_code == 200
    assert r_snaps.json()["count"] >= 1

    # Human verdict feedback endpoint
    r_fb = client.post(
        "/api/diagnostics/feedback",
        json={"verdict": "pass", "comment": "integration smoke test", "expected_cards": ["BS72-063"], "source": "pytest"},
    )
    assert r_fb.status_code == 200
    assert r_fb.json()["status"] == "saved"

    # Synthetic benchmark endpoint
    r_b = client.post("/api/diagnostics/benchmark", json={"model": "hybrid", "repeats": 2, "source": "synthetic_6cards"})
    assert r_b.status_code == 200
    assert r_b.json()["est_fps"] > 0


# 🤖 ライブ/スチルモード、リモートスチル要求ヘッダ、UNK統一、fail判定自動採取APIを検証
def test_still_live_modes_unk_and_fail_auto_capture():
    client = TestClient(app)
    img_bytes = SAMPLE_STILL.read_bytes()
    created_caps = []
    try:
        # 1. Still mode via /api/recognize/image
        r_still = client.post(
            "/api/recognize/image?include_overlay=false",
            files={"file": ("sample_still.jpg", img_bytes, "image/jpeg")},
        )
        assert r_still.status_code == 200
        b_still = r_still.json()
        assert b_still["mode"] == "still"
        assert b_still["card_count"] == 6
        assert all(c["card_no"] != "UNKNOWN" for c in b_still["cards"])
        assert all(c["card_name"] for c in b_still["cards"])
        if b_still.get("capture_id"):
            created_caps.append(b_still["capture_id"])

        # 2. Remote still request -> delivered via X-Request-Still header on next live camera frame
        r_req = client.post("/api/still/request")
        assert r_req.status_code == 200 and r_req.json()["still_requested"] is True
        r_live = client.post(
            "/api/recognize/frame?include_overlay=false&from_camera=true&allow_skip=false",
            files={"file": ("frame.jpg", img_bytes, "image/jpeg")},
        )
        assert r_live.status_code == 200
        assert r_live.json()["mode"] == "live"
        assert r_live.headers.get("X-Request-Still") == "1"
        assert client.get("/api/still/status").json()["still_requested"] is False

        # 3. Fail verdict triggers automatic diagnostic capture bundle
        r_fail = client.post(
            "/api/diagnostics/feedback",
            json={
                "verdict": "fail",
                "comment": "pytest fail auto-capture check",
                "expected_cards": ["BS72-063"],
                "source": "pytest",
                "mode": "still",
            },
        )
        assert r_fail.status_code == 200
        cid = r_fail.json()["capture_id"]
        assert cid is not None
        created_caps.append(cid)

        # 4. Captures API listing, detail, file download, and path traversal guard
        r_list = client.get("/api/diagnostics/captures")
        assert r_list.status_code == 200
        assert any(c["capture_id"] == cid for c in r_list.json()["captures"])

        r_det = client.get(f"/api/diagnostics/captures/{cid}")
        assert r_det.status_code == 200
        det_json = r_det.json()
        assert det_json["trigger"] == "fail_verdict"
        assert det_json["comment"] == "pytest fail auto-capture check"
        assert det_json["file_urls"]["overlay"]
        assert det_json["file_urls"]["original"]

        r_ov = client.get(det_json["file_urls"]["overlay"])
        assert r_ov.status_code == 200 and r_ov.headers["content-type"] == "image/jpeg"

        # Reject path traversal strictly
        r_trav = client.get(f"/api/diagnostics/captures/{cid}/files/../../access_tokens.json")
        assert r_trav.status_code in (400, 404)
    finally:
        for cid in created_caps:
            shutil.rmtree(TELEMETRY.captures_dir / cid, ignore_errors=True)
