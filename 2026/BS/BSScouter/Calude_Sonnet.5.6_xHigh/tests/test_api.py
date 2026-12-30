# 🤖[AI 生成 (Claude)]
"""HTTP API の結合試験 (OCR を含むため数十秒かかる)。"""

import cv2
import pytest
from conftest import MODELS, TRUTH
from fastapi.testclient import TestClient

from bsscouter.pipeline import Config, Scout
from bsscouter.security import Guard
from bsscouter.server import create_app

TOKENS = {"admin": "admin-token", "camera": "camera-token"}
BASE = "http://127.0.0.1:8101"


def jpeg(image, quality=90):
    return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


@pytest.fixture(scope="module")
def scout(tmp_path_factory):
    s = Scout(tmp_path_factory.mktemp("data"), MODELS, Config(llm_fallback=False))
    yield s
    s.close()


@pytest.fixture(scope="module")
def client(scout):
    with TestClient(create_app(scout, Guard(TOKENS)), base_url=BASE, client=("127.0.0.1", 50000)) as c:
        yield c


def remote(scout, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return TestClient(create_app(scout, Guard(TOKENS)), base_url=BASE, client=("192.168.1.20", 50000),
                      headers=headers)


def test_remote_client_needs_token_and_camera_role_is_limited(scout):
    assert remote(scout).get("/api/v1/diag").status_code == 401
    assert remote(scout, "wrong").get("/api/v1/diag").status_code == 401
    camera = remote(scout, "camera-token")
    assert camera.get("/api/v1/diag").status_code == 403
    assert camera.get("/api/v1/gallery").status_code == 403
    assert camera.get("/api/v1/cameras/default/state").status_code == 200
    assert remote(scout, "admin-token").get("/api/v1/diag").status_code == 200


def test_foreign_host_and_origin_are_rejected(client):
    assert client.get("/api/v1/health", headers={"Host": "attacker.example"}).status_code == 421
    response = client.post("/api/v1/verdict", json={"pass": True}, headers={"Origin": "http://attacker.example"})
    assert response.status_code == 403


def test_token_in_page_url_becomes_cookie(client):
    response = client.get("/camera?token=camera-token", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/camera"
    assert "HttpOnly" in response.headers["set-cookie"]
    client.cookies.clear()


def test_pages_and_static_files(client):
    for path in ("/", "/camera", "/viewer", "/static/camera.js", "/static/viewer.js", "/static/style.css"):
        assert client.get(path).status_code == 200, path
    assert client.get("/static/..%2Fserver.py").status_code == 404
    assert client.get("/static/camera.html").status_code == 404


def test_bad_input(client):
    assert client.post("/api/v1/frames", content=b"junk").status_code == 400
    assert client.post("/api/v1/frames?camera=../x", content=b"junk").status_code == 400
    assert client.post("/api/v1/frames?kind=x", content=b"junk").status_code == 400
    assert client.post("/api/v1/config", json={"engine": "nope"}).status_code == 400
    assert client.post("/api/v1/verdict", json={"pass": "yes"}).status_code == 400


def test_uncertain_reading_is_kept_as_a_suggestion_for_later_frames(client, scout, still, video_frames):
    client.post("/api/v1/frames?camera=early&kind=hires", content=jpeg(still, 95))
    assert scout.wait_idle(180)
    for frame in video_frames[:3]:
        body = client.post("/api/v1/frames?camera=early", content=jpeg(frame)).json()
    unsure = [c for c in body["cards"] if c["status"] == "tentative"]
    assert len([c for c in body["cards"] if c["status"] == "recognized"]) >= 4
    assert all(c["card_no"] for c in unsure)
    assert [c["index"] for c in body["cards"] if c["card_no"] is None] == []
    for number in TRUTH:  # 後続の試験は登録が無い状態から始める
        scout.gallery.remove(number)


def test_live_recognition_confirmation_and_diagnostics(client, scout, still, video_frames):
    # 1) 低解像度の映像だけでは番号を読めないので高解像度写真を要求する
    needs = False
    for frame in video_frames[:6]:
        body = client.post("/api/v1/frames?camera=t1", content=jpeg(frame)).json()
        needs |= body["need_hires"]
    assert len(body["cards"]) == 6
    assert all(c["card_no"] is None for c in body["cards"])
    assert needs
    low = client.post("/api/v1/frames?camera=t1&kind=hires", content=jpeg(video_frames[0])).json()
    assert (low["queued"], low["low_res"]) == (0, 6)

    # 2) 写真を送ると読み取って登録し、映像側に番号が付く
    hires = client.post("/api/v1/frames?camera=t1&kind=hires", content=jpeg(still, 95)).json()
    assert hires["detected"] == 6 and hires["queued"] == 6
    # 映像を受けていないカメラでも読取待ちの件数が分かる
    assert client.get("/api/v1/cameras/other/state").json()["reading"] > 0
    assert scout.wait_idle(180)
    for frame in video_frames[6:14]:
        body = client.post("/api/v1/frames?camera=t1", content=jpeg(frame)).json()
    assert len(body["cards"]) == 6
    sure = {c["index"]: c["card_no"] for c in body["cards"] if c["status"] == "recognized"}
    assert len(sure) >= 4
    assert all(TRUTH[i - 1] == number for i, number in sure.items()), sure

    # 3) 読み切れないカードは利用者が確定する
    pending = [c for c in body["cards"] if c["status"] != "recognized"]
    assert client.post("/api/v1/confirm",
                       json={"camera": "t1", "track_id": 999, "card_no": "BS72-063"}).status_code == 404
    assert client.post("/api/v1/confirm", json={"camera": "t1", "track_id": pending[0]["track_id"] if pending else 1,
                                                "card_no": "hello"}).status_code == 400
    for card in pending:
        response = client.post("/api/v1/confirm", json={"camera": "t1", "track_id": card["track_id"],
                                                        "card_no": TRUTH[card["index"] - 1].lower()})
        assert response.status_code == 200, response.text
    for frame in video_frames[14:24]:
        body = client.post("/api/v1/frames?camera=t1", content=jpeg(frame)).json()
    assert [c["card_no"] for c in body["cards"]] == TRUTH

    # 4) 出力と診断
    assert client.get("/api/v1/cameras/t1/frame.jpg").content[:2] == b"\xff\xd8"
    stream = client.get("/api/v1/cameras/t1/overlay.mjpg?seconds=0.3").content
    assert b"--frame" in stream and b"image/jpeg" in stream
    assert client.get(f"/api/v1/cameras/t1/tracks/{body['cards'][0]['track_id']}/crop.jpg").status_code == 200

    client.post("/api/v1/diag/client", json={"camera": "t1", "battery": 12, "charging": False, "evil": "x" * 1000})
    report = client.get("/api/v1/diag/report.md").text
    assert "電池残量 12%" in report and "BS72-063" in report
    assert "evil" not in scout.cameras["t1"].client
    frames = client.get("/api/v1/diag/frames?camera=t1").json()["frames"]
    seq = frames[-1]["seq"]
    assert client.get(f"/api/v1/diag/frames/t1/{seq}.jpg?overlay=1").status_code == 200
    replay = client.post(f"/api/v1/diag/replay?camera=t1&seq={seq}&engine=match").json()["replay"]
    assert [c["card_no"] for c in replay["cards"]] == TRUTH
    events = {e["type"] for e in client.get("/api/v1/diag/events").json()["events"]}
    assert {"need_hires", "hires", "read", "identified", "confirmed"} <= events

    verdict = client.post("/api/v1/verdict", json={"pass": False, "comment": "テスト記録"}).json()
    assert verdict["pass"] is False
    assert client.get("/api/v1/verdict").json()["verdicts"][-1]["comment"] == "テスト記録"
    assert {c["card_no"] for c in client.get("/api/v1/gallery").json()["cards"]} == set(TRUTH)
