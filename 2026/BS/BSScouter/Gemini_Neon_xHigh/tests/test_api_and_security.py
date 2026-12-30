"""Unit & integration tests for RBAC security, model switching, Local VLM, diagnostics, eval, and parser."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from server.main import create_app
from server.storage import ScouterStorage
from server.vision.bs_parser import parse_bs_card_no

TOKENS = {
    "admin": "bsa_test_admin_token_1234",
    "camera": "bsc_test_camera_token_1234",
    "viewer": "bsv_test_viewer_token_1234",
}


def _make_dummy_jpeg() -> bytes:
    img = np.full((320, 480, 3), 60, dtype=np.uint8)
    cv2.rectangle(img, (80, 50), (220, 250), (220, 220, 220), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def test_bs_parser_modern_and_classic():
    assert parse_bs_card_no("26RBS01-116", 0.8).card_no == "26RBS01-116"
    assert parse_bs_card_no("26R8501-116", 0.75).card_no == "26RBS01-116"
    assert parse_bs_card_no("26RB501039", 0.75).card_no == "26RBS01-039"
    assert parse_bs_card_no("26RSD03002", 0.8).card_no == "26RSD03-002"
    assert parse_bs_card_no("26ASD03-002", 0.75).card_no == "26RSD03-002"
    assert parse_bs_card_no("YBS72CX03", 0.9).card_no == "BS72-CX03"
    assert parse_bs_card_no("8572-063", 0.72).card_no == "BS72-063"
    assert parse_bs_card_no("8572084", 0.85).card_no == "BS72-084"
    assert parse_bs_card_no("SD55-011", 0.9).card_no == "SD55-011"
    assert parse_bs_card_no("BSC44-XV01", 0.9).card_no == "BSC44-XV01"
    assert parse_bs_card_no("HELLO", 0.9) is None


def test_rbac_auth_and_model_switching(tmp_path: Path):
    storage = ScouterStorage(db_path=tmp_path / "test.db")
    # 🤖 AI 修正 (2026-12-28): テスト用スナップショットを tmp_path へ分離
    app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
    client = TestClient(app)

    # Public health & UI pages work without token
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/camera").status_code == 200

    # Protected routes reject unauthenticated requests
    assert client.get("/api/v1/models").status_code == 401
    assert client.post("/api/v1/models/select", json={"model_id": "ocr_fast"}).status_code == 401

    h_viewer = {"Authorization": f"Bearer {TOKENS['viewer']}"}
    h_camera = {"Authorization": f"Bearer {TOKENS['camera']}"}
    h_admin = {"Authorization": f"Bearer {TOKENS['admin']}"}

    # Viewer can read models & diagnostics, CANNOT switch models or push camera frames
    r_models = client.get("/api/v1/models", headers=h_viewer)
    assert r_models.status_code == 200
    model_ids = {m["id"] for m in r_models.json()["models"]}
    assert {"hybrid_v2", "ocr_fast", "ocr_dbnet", "visual_hash", "local_vlm"}.issubset(model_ids)

    assert client.post("/api/v1/models/select", json={"model_id": "ocr_fast"}, headers=h_viewer).status_code == 403
    assert client.post("/api/v1/frames", content=_make_dummy_jpeg(), headers=h_viewer).status_code == 403

    # Camera can post frames & telemetry, CANNOT switch models
    assert client.post("/api/v1/frames", content=_make_dummy_jpeg(), headers=h_camera).status_code == 200
    r_tel = client.post(
        "/api/v1/diag/client-telemetry",
        json={
            "device_id": "pixel-test-1",
            "battery_pct": 18.0,
            "temperature_c": 42.5,
            "thermal_status": "MODERATE",
            "camera_fps": 9.8,
        },
        headers=h_camera,
    )
    assert r_tel.status_code == 200
    assert r_tel.json()["client_hints"]["recommended_fps"] <= 5.0
    assert client.post("/api/v1/models/select", json={"model_id": "ocr_fast"}, headers=h_camera).status_code == 403

    # Admin can switch across all model specs & patch config
    for mid in ("ocr_fast", "visual_hash", "ocr_dbnet", "local_vlm", "hybrid_v2"):
        r = client.post("/api/v1/models/select", json={"model_id": mid}, headers=h_admin)
        assert r.status_code == 200
        assert r.json()["active_model_id"] == mid

    # Invalid image bytes rejected with 415
    assert client.post("/api/v1/frames", content=b"not-an-image", headers=h_camera).status_code == 415

    # Human Pass/Fail acceptance evaluation API
    r_eval = client.post(
        "/api/v1/eval/judgment",
        json={"verdict": "pass", "comment": "全6枚正確に識別できた"},
        headers=h_viewer,
    )
    assert r_eval.status_code == 200
    assert r_eval.json()["verdict"] == "pass"
    r_exp = client.get("/api/v1/eval/export.md", headers=h_viewer)
    assert r_exp.status_code == 200
    assert "[x] 合格" in r_exp.text

    # LLM diagnostics summary + markdown report include thermal hints & human judgment
    r_sum = client.get("/api/v1/diag/summary", headers=h_viewer)
    assert r_sum.status_code == 200
    summary = r_sum.json()
    assert summary["schema_version"] == "bs-diag-v1"
    assert len(summary["connected_devices"]) == 1
    assert any("thermal_status=MODERATE" in h for h in summary["llm_diagnostic_hints"])

    r_md = client.get("/api/v1/diag/report.md", headers=h_viewer)
    assert r_md.status_code == 200
    assert "BSCardScouter Real-Device Diagnostic Report" in r_md.text
    assert "pixel-test-1" in r_md.text


def test_local_vlm_openai_vision_integration(tmp_path: Path):
    """Verify LocalVLMEngine against an in-process OpenAI-compatible Vision HTTP server."""

    class MockVLMHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path == "/v1/models":
                body = json.dumps({"data": [{"id": "mock-qwen2.5-vl"}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            req = json.loads(raw.decode("utf-8"))
            # Verify image_url base64 payload was sent
            content = req["messages"][1]["content"]
            assert any(item.get("type") == "image_url" for item in content)
            resp = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"card_no": "BS72-CX03", "card_name": "月光の契約神アルテミス"},
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }
            body = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), MockVLMHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        storage = ScouterStorage(db_path=tmp_path / "vlm.db")
        # 🤖 AI 修正 (2026-12-28): テスト用スナップショットを tmp_path へ分離
        app = create_app(storage=storage, auth_mode="token", tokens=TOKENS, snapshots_dir=tmp_path / "snaps")
        client = TestClient(app)
        h_admin = {"Authorization": f"Bearer {TOKENS['admin']}"}

        r = client.post(
            "/api/v1/models/select",
            json={
                "model_id": "local_vlm",
                "params": {
                    "vlm_base_url": f"http://127.0.0.1:{port}/v1",
                    "vlm_model": "mock-qwen2.5-vl",
                    "vlm_timeout_sec": 5.0,
                },
            },
            headers=h_admin,
        )
        assert r.status_code == 200
        assert r.json()["health"]["available"] is True

        # Create a synthetic image with 1 high-contrast card rectangle
        canvas = np.full((600, 800, 3), 75, dtype=np.uint8)
        card = np.random.randint(100, 240, (292, 200, 3), dtype=np.uint8)
        canvas[150:442, 300:500] = card
        ok, buf = cv2.imencode(".jpg", canvas)
        assert ok

        r_rec = client.post(
            "/api/v1/recognize",
            files={"file": ("card.jpg", buf.tobytes(), "image/jpeg")},
            headers=h_admin,
        )
        assert r_rec.status_code == 200
        data = r_rec.json()
        assert data["detected_count"] == 1
        assert data["cards"][0]["card_no"] == "BS72-CX03"
        assert data["cards"][0]["engine"] == "local_vlm"
    finally:
        srv.shutdown()
        srv.server_close()


# 🤖 AI 追記 (2026-12-29): スマホ接続QRコードPNGエンドポイントの権限とデコード検証
def test_pairing_qr_png_admin_only_and_decodable(tmp_path: Path):
    toks = {"admin": "bsa_qr_admin", "camera": "bsc_qr_cam", "viewer": "bsv_qr_view"}
    storage = ScouterStorage(db_path=tmp_path / "qr.db")
    app = create_app(storage=storage, auth_mode="token", tokens=toks)
    client = TestClient(app)

    assert client.get("/api/v1/pairing/qr.png").status_code == 401
    assert client.get("/api/v1/pairing/qr.png", headers={"Authorization": f"Bearer {toks['viewer']}"}).status_code == 403
    assert client.get("/api/v1/pairing/qr.png", headers={"Authorization": f"Bearer {toks['camera']}"}).status_code == 403

    r = client.get("/api/v1/pairing/qr.png", headers={"Authorization": f"Bearer {toks['admin']}"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/png")
    img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
    assert img is not None
    decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    assert f"/camera?token={toks['camera']}" in decoded
