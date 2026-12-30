# 🤖 AI 作成 (Claude Fable 5.2): ブラウザでの結合試験 (PC の確認 UI + スマホ用カメラページ + 認識サーバ)
"""本物の Chrome (ヘッドレス) で 2 つの画面を開き、利用者の操作どおりに確かめる。

- PC の確認 UI に出た QR コードを画面の写しから読み、その URL をスマホ用ページで開く (トークンつき・HTTPS・LAN アドレス)
- カメラ映像は Chrome の偽カメラ (標本動画から作った MJPEG)
- ライブの重ね描き、スチル (PC から / スマホから / 画像ファイル)、ライブ復帰、合否判定の記録、仕様の切り替え、診断
- 静止した場面: 枠の位置合わせと、動きがないときの省電力 (送信の間引き) と復帰
"""
from __future__ import annotations

import re
import statistics
import time

import cv2
import pytest

from browser import (JS_LINE_AT, JS_PAINTED, JS_ROWS, Console, chrome, decode_qr, open_pc_ui, rect, wait_qr)
from conftest import HTTPS_PORT
from loadcheck import ATTEMPTS, Meter, settle, wait_quiet
from scenes import encode_jpeg

pytestmark = [pytest.mark.slow, pytest.mark.e2e]

CONFIRMED = [46, 229, 157]          # 確定したカードの枠の色 (#2ee59d)
STILL_TRIES = 5                     # 6 枚写った静止画が撮れるまでの撮り直しの上限


@pytest.fixture(scope="module")
def camera_files(tmp_path_factory, sample_video) -> dict:
    """Chrome の偽カメラへ流す映像 (30 fps の MJPEG として読まれる)。"""
    cap = cv2.VideoCapture(str(sample_video))
    jpgs = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        jpgs.append(encode_jpeg(frame, 92))
    cap.release()
    assert len(jpgs) > 150
    out = tmp_path_factory.mktemp("camera")
    moving = out / "moving.mjpeg"            # 標本動画そのまま (15 fps の各フレームを 2 回ずつ = 実時間)
    moving.write_bytes(b"".join(j + j for j in jpgs))
    mixed = out / "mixed.mjpeg"              # 8 秒の静止 → 4 秒の動き、の繰り返し
    mixed.write_bytes(jpgs[100] * 240 + b"".join(j + j for j in jpgs[:60]))
    return {"moving": moving, "mixed": mixed}


@pytest.fixture(autouse=True)
def start_from_live(server):
    """どの試験も「ライブ・hybrid 仕様」から始める。"""
    state = server.get_json("/api/state")
    if state["mode"] != "live":
        server.post_json("/api/live")
    if state["spec"] != "hybrid":
        server.post_json("/api/config", {"spec": "hybrid"})
    yield
    if server.get_json("/api/state")["mode"] != "live":
        server.post_json("/api/live")


def wait_until(check, timeout: float, what: str, interval: float = 0.2):
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        last = check()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"{what} が {timeout} 秒以内に起きない (最後の値: {last!r})")


def confirmed(page) -> dict:
    return {r["no"]: r["name"] for r in page.evaluate(JS_ROWS) if r["state"] == "confirmed"}


def open_phone(browser, url: str, console: Console, allow: bool = True):
    ctx = browser.new_context(ignore_https_errors=True,            # 利用者が証明書の警告で「アクセスする」を選んだ状態
                              viewport={"width": 412, "height": 800}, device_scale_factor=2, has_touch=True,
                              permissions=["camera"] if allow else [])
    page = ctx.new_page()
    console.attach(page, "phone")
    page.goto(url)
    return ctx, page


def still_with_all_cards(server, pc, phone, press, want: dict, wait_done: bool) -> list:
    """スチルを撮り、6 枚写った静止画の結果 (確認 UI の行) を返す。press はスチルのボタンを押す操作。

    偽カメラは手持ちの動画で、カードが画面の外へ出ている瞬間がある (171 フレーム中 26 フレーム)。その瞬間に撮ると、
    写っているカードだけの結果になる (正しい動作)。その場合も「正解以外を確定していない」ことを確かめ、ライブへ戻して撮り直す。
    wait_done は、確認 UI のボタンで撮ったときに、重い認識 (OCR) が終わるまで待つ指定。
    """
    counts = []
    for _ in range(STILL_TRIES):
        before = (server.get_json("/api/state")["still"] or {}).get("id")
        wait_until(lambda: pc.inner_text("#badgeMode") == "ライブ" and pc.inner_text("#resultInfo").startswith("(ライブ")
                   and pc.inner_text("#mCards") == "6", 30, "6 枚の表示 (スチルの前)", interval=0.05)
        press()
        wait_until(lambda: pc.inner_text("#badgeMode") == "スチル表示中" and pc.inner_text("#resultInfo").startswith("(スチル"),
                   15, "スチル表示 (確認 UI)")
        wait_until(lambda: phone.is_visible("#frozen") and phone.is_visible("#btnLive"), 10, "スチル表示 (スマホ)")
        if wait_done:
            def done() -> bool:
                still = server.get_json("/api/state")["still"] or {}
                return still.get("id") != before and still.get("done") is True
            wait_until(done, 120, "スチルの認識完了")
            wait_until(lambda: pc.inner_text("#notice") == "スチルの認識が完了しました", 10, "スチルの認識完了の表示")
        rows = pc.evaluate(JS_ROWS)
        got = {r["no"]: r["name"] for r in rows if r["state"] == "confirmed"}
        assert got.items() <= want.items(), f"スチルで正解以外が確定された: {rows}"
        counts.append(len(rows))
        if len(rows) == 6:
            if len(counts) > 1:
                print(f"\nbrowser still: 6 枚写った静止画まで {len(counts)} 回撮影 (写っていた枚数 {counts})")
            return rows
        pc.click("#btnLive")
        wait_until(lambda: pc.inner_text("#badgeMode") == "ライブ" and phone.is_visible("#video"), 15, "撮り直しのためのライブ復帰")
    raise AssertionError(f"6 枚写った静止画が {STILL_TRIES} 回撮っても得られない (写っていた枚数: {counts})")


def number_in(text: str) -> float:
    found = re.search(r"(\d+(?:\.\d+)?)", text)
    return float(found.group(1)) if found else 0.0


def camera_client(server) -> dict:
    cams = [c for c in server.get_json("/api/diag/summary")["clients"] if c["role"] == "camera"]
    assert len(cams) == 1, cams
    return cams[0]


def edge_points(quads: list) -> list:
    """各カードの 4 辺それぞれの、角から 15% の点 (ラベルは中央に出るので、ここには枠の線だけがある)。"""
    out = []
    for q in quads:
        for i in range(4):
            a, b = q[i], q[(i + 1) % 4]
            out.append([a[0] + (b[0] - a[0]) * 0.15, a[1] + (b[1] - a[1]) * 0.15])
    return out


def test_pc_ui_and_phone_page_work_together(server, camera_files, truth, sample_still, tmp_path):
    if not server.lan:
        pytest.skip("LAN 側のアドレスがありません (QR コードを表示できない)")
    want = {t["cardNo"]: t["name"] for t in truth}
    console = Console()
    with chrome(camera_files["moving"]) as browser:
        # ---------------------------------------------------------------- PC の確認 UI と接続 QR
        pc_ctx, pc = open_pc_ui(browser, server.http)
        console.attach(pc, "pc")
        pc.goto(server.http + "/")
        wait_qr(pc)
        wait_until(lambda: "on" in pc.get_attribute("#badgeServer", "class"), 10, "サーバ接続の表示")
        assert pc.inner_text("#badgeCamera") == "カメラ未接続"
        shown = pc.inner_text("#connectUrl")
        assert server.token not in shown and "token=…" in shown, shown       # 画面の文字ではトークンを伏せる
        png = pc.locator("#qrImage").screenshot()
        (tmp_path / "pc-ui-qr.png").write_bytes(png)
        url = decode_qr(png)
        info = server.get_json("/api/connect")
        assert url == info["urls"][0]["url"], f"QR の内容が接続 URL と違う: {url!r}"
        assert url.startswith(f"https://{server.lan[0]}:{HTTPS_PORT}/cam#token=")
        # 合否判定の部品
        assert pc.is_visible("#vPass") and pc.is_visible("#vFail") and pc.is_visible("#vComment")
        assert pc.is_disabled("#btnVerdict")

        # ---------------------------------------------------------------- スマホ用ページ (QR の URL を開く)
        phone_ctx, phone = open_phone(browser, url, console)
        wait_until(lambda: phone.inner_text("#hudConn") == "接続中", 10, "スマホ用ページの接続")
        assert "token" not in phone.url and phone.url.endswith("/cam")       # トークンはアドレス欄に残さない
        assert phone.evaluate("window.isSecureContext") is True
        assert "外部には送信されません" in phone.inner_text("#camMessageText")
        phone.click("#btnStart")
        wait_until(lambda: phone.is_visible("#camControls") and phone.evaluate("document.getElementById('video').videoWidth") > 0,
                   15, "カメラの開始")
        size = phone.evaluate("[document.getElementById('video').videoWidth, document.getElementById('video').videoHeight]")
        wait_until(lambda: pc.inner_text("#badgeCamera") == "カメラ接続 1 台", 10, "カメラ接続の表示")

        # ---------------------------------------------------------------- ライブ: 映像の上に認識結果
        wait_until(lambda: confirmed(pc) == want, 40, "6 枚の確定 (確認 UI)")
        seen: dict = {}
        # 8 秒間の表示を 1 秒ごとに読む。PC がほかの処理で混んでいると落ちるので、静かになるのを待ってから測り、
        # 目標に届かなければ 2 回まで測り直す (測った値はすべて表示する。扱いは loadcheck.py)
        windows, loads = [], []
        for attempt in range(ATTEMPTS):
            wait_quiet()
            view_fps, recog_fps, send_fps, total_ms = [], [], [], []
            with Meter() as meter:
                for _ in range(8):
                    time.sleep(1.0)
                    seen.update(confirmed(pc))
                    view_fps.append(number_in(pc.inner_text("#mView")))
                    recog_fps.append(number_in(pc.inner_text("#mFps")))
                    send_fps.append(number_in(phone.inner_text("#hudFps")))
                    total_ms.append(number_in(pc.inner_text("#mDetect")) + number_in(pc.inner_text("#mIdentify")))
            window = {"view": statistics.median(view_fps), "recog": statistics.median(recog_fps),
                      "send": statistics.median(send_fps), "totalMs": statistics.median(total_ms), "viewSeries": view_fps,
                      "othersCpuPct": meter.others}
            windows.append(window)
            loads.append(meter.others)
            fast = window["view"] >= 9.0 and window["recog"] >= 9.0 and window["totalMs"] < 100
            if fast:
                break
        assert seen == want, f"ライブ中に正解以外が確定された: {seen}"
        cam = camera_client(server)
        print(f"\nbrowser live: カメラ映像 {size[0]}x{size[1]}, 表示 fps 中央 {window['view']:.1f}, 認識 fps 中央 {window['recog']:.1f}, "
              f"スマホ送信 fps 中央 {window['send']:.1f}, 処理 ms 中央 {window['totalMs']:.0f}, {phone.inner_text('#hudRtt')}, "
              f"測定 {len(windows)} 回 (各回の表示 fps: {[w['viewSeries'] for w in windows]}, ほかの処理の CPU {loads} %)")
        assert abs(size[0] / size[1] - 540 / 960) < 0.01, f"映像の縦横比が変わっている: {size}"
        # 速度 (表示・認識が 9 fps 以上、1 枚の処理時間が 100 ms 未満) の合否は、ほかの確認を終えてから最後に決める
        speed = (fast, f"表示・認識が目標 (10 fps の 9 割, 100 ms/枚) に届かない: {windows}", loads)
        assert cam["app"] == "web" and cam["status"]["idle"] is False
        assert "省電力" not in phone.inner_text("#hudFps")                     # 動いている場面では間引かない
        # 手持ちの動画なので 6 枚そろわないフレームもある。そろった時点の表示を確かめる
        wait_until(lambda: pc.inner_text("#mCards") == "6" and pc.inner_text("#resultInfo").startswith("(ライブ / hybrid / 6"),
                   15, "6 枚の表示", interval=0.05)
        wait_until(lambda: "確定 6" in phone.inner_text("#hudCards"), 10, "スマホ側の確定数の表示")
        assert phone.evaluate(JS_PAINTED, "overlay") > 500, "スマホの映像に認識結果が重ねて描かれていない"
        assert pc.evaluate("document.getElementById('placeholder').classList.contains('hidden')") is True
        canvas = pc.evaluate("[document.getElementById('view').width, document.getElementById('view').height]")
        assert canvas == size, f"確認 UI の表示 {canvas} がカメラ映像 {size} と違う"

        # ---------------------------------------------------------------- スチル: PC のボタン → スマホが撮影 → 両方に表示
        rows = still_with_all_cards(server, pc, phone, lambda: pc.click("#btnStill"), want, wait_done=True)
        assert not phone.is_visible("#video") and not phone.is_visible("#btnStill")
        assert {r["no"]: r["name"] for r in rows if r["state"] == "confirmed"} == want, rows
        assert pc.inner_text("#resultInfo").startswith("(スチル / hybrid / 6") and "スチル" in pc.inner_text("#mTotal")
        assert phone.inner_text("#hudMode").startswith("スチル") and "確定 6" in phone.inner_text("#hudCards")
        still = server.get_json("/api/state")["still"]
        assert still["source"] == "camera" and still["done"] is True
        # スマホ側: 静止画の上、カードの位置に枠が描かれている
        frozen, overlay = rect(phone, "#frozen"), rect(phone, "#overlay")
        assert all(abs(frozen[k] - overlay[k]) <= 1 for k in "xywh"), (frozen, overlay)
        snap = server.post_json("/api/diag/snapshot", {"note": "browser e2e: still"})
        quads = [c["quad"] for c in server.get_json(f"/api/diag/snapshots/{snap['id']}")["result"]["cards"]]
        assert len(quads) == 6
        assert all(phone.evaluate(JS_LINE_AT, ["overlay", edge_points(quads), CONFIRMED, 4])), "スマホの静止画で枠がずれている"
        assert all(pc.evaluate(JS_LINE_AT, ["view", edge_points(quads), CONFIRMED, 3])), "確認 UI の静止画で枠がずれている"

        # ---------------------------------------------------------------- 合否判定 (不合格 + 誤りのカード + コメント)
        boxes = pc.locator("#cardRows input[type=checkbox]")
        assert boxes.count() == 6
        boxes.nth(1).check()                                   # 2 行目を「誤」に → 自動で「不合格」が選ばれる
        assert pc.is_checked("#vFail") and not pc.is_disabled("#btnVerdict")
        comment = "ブラウザ結合試験: 2 枚目を誤りとして記録"
        pc.fill("#vComment", comment)
        pc.click("#btnVerdict")
        wait_until(lambda: pc.inner_text("#verdictMsg").startswith("記録しました"), 10, "判定の記録")
        item = server.get_json("/api/verdicts?limit=1")["items"][0]
        assert (item["verdict"], item["comment"], item["wrongCards"], item["target"]) == ("fail", comment, [1], "still")
        assert item["snapshot"] in pc.inner_text("#verdictMsg")
        status, _h, body = server.request("GET", f"{server.http}/api/diag/snapshots/{item['snapshot']}/frame.jpg")
        assert status == 200 and body[:3] == b"\xff\xd8\xff"                # 不合格にした画像が残っている
        first = pc.locator("#verdictHistory li").first.inner_text()
        assert first.startswith("不合格") and comment in first
        assert pc.input_value("#vComment") == "" and not pc.is_checked("#vFail") and pc.is_disabled("#btnVerdict")
        pc.check("#vPass")                                     # 合格も記録できる
        pc.click("#btnVerdict")
        wait_until(lambda: pc.locator("#verdictHistory li").first.inner_text().startswith("合格"), 10, "合格の記録")
        stats = server.get_json("/api/verdicts?limit=1")["stats"]
        assert pc.inner_text("#verdictStats") == f"累計: 合格 {stats['pass']} / 不合格 {stats['fail']}"

        # ---------------------------------------------------------------- スマホの「ライブへ戻る」→ 両方ライブへ
        phone.click("#btnLive")
        wait_until(lambda: pc.inner_text("#badgeMode") == "ライブ", 10, "ライブ復帰 (確認 UI)")
        assert phone.is_visible("#video") and not phone.is_visible("#frozen") and phone.is_visible("#btnStill")
        wait_until(lambda: pc.inner_text("#resultInfo").startswith("(ライブ") and confirmed(pc) == want, 30, "ライブの認識再開")

        # ---------------------------------------------------------------- スマホのスチルボタン → PC にも表示 → PC の「ライブ」
        still_with_all_cards(server, pc, phone, lambda: phone.click("#btnStill"), want, wait_done=False)
        assert phone.is_visible("#frozen")
        wait_until(lambda: phone.evaluate(JS_PAINTED, "overlay") > 500, 10, "スマホの静止画への重ね描き")
        pc.click("#btnLive")
        wait_until(lambda: phone.is_visible("#video") and not phone.is_visible("#frozen"), 10, "PC からのライブ復帰 (スマホ)")
        wait_until(lambda: pc.inner_text("#badgeMode") == "ライブ" and confirmed(pc) == want, 30, "ライブの認識再開 (2 回目)")

        # ---------------------------------------------------------------- PC で画像ファイルを指定 (カメラなしでも確認できる)
        pc.set_input_files("#fileInput", str(sample_still))
        wait_until(lambda: pc.inner_text("#resultInfo").startswith("(スチル") and len(pc.evaluate(JS_ROWS)) == 6, 60, "画像ファイルのスチル")
        wait_until(lambda: pc.inner_text("#notice") == "スチルの認識が完了しました", 180, "画像ファイルの認識完了")
        assert confirmed(pc) == want
        assert server.get_json("/api/state")["still"]["source"] == "upload"
        # スマホはその画像を撮っていないので、映像のまま・枠は重ねない・戻るボタンだけ出す
        wait_until(lambda: phone.is_visible("#btnLive") and not phone.is_visible("#btnStill"), 10, "スマホの戻るボタン")
        assert phone.is_visible("#video") and not phone.is_visible("#frozen")
        wait_until(lambda: phone.evaluate(JS_PAINTED, "overlay") == 0, 5, "スマホの枠の消去")
        assert phone.inner_text("#hudCards") == "PC でスチルを表示中"
        phone.click("#btnLive")
        wait_until(lambda: pc.inner_text("#badgeMode") == "ライブ" and confirmed(pc) == want, 30, "ライブの認識再開 (3 回目)")

        # ---------------------------------------------------------------- 実行中のモデル仕様の切り替え
        options = pc.evaluate("[...document.getElementById('specSelect').options].map((o) => o.value)")
        assert {"classic", "embed", "ocr", "hybrid", "llm", "hybrid-llm"} <= set(options)
        pc.select_option("#specSelect", "classic")
        wait_until(lambda: pc.inner_text("#badgeSpec") == "仕様: classic", 20, "仕様の切り替え")
        wait_until(lambda: pc.inner_text("#resultInfo").startswith("(ライブ / classic / 6") and confirmed(pc) == want, 30, "classic での認識")
        assert phone.inner_text("#hudMode") == "ライブ / classic"
        pc.select_option("#specSelect", "hybrid")
        wait_until(lambda: pc.inner_text("#badgeSpec") == "仕様: hybrid" and "切り替えました" in pc.inner_text("#notice"), 30, "hybrid へ戻す")

        # ---------------------------------------------------------------- 診断
        wait_until(lambda: pc.inner_text("#dFrames") != "-" and "web 送信" in pc.inner_text("#dDevice"), 10, "診断の表示")
        assert re.match(r"[\d.]+% / [\d.]+% / [\d.]+%", pc.inner_text("#dCpu")), pc.inner_text("#dCpu")   # PC の混み具合
        pc.click("#btnSnap")
        wait_until(lambda: pc.inner_text("#notice").startswith("保存しました:"), 10, "手動スナップショット")
        wait_until(lambda: pc.locator("#snapList li").count() >= 3, 10, "スナップショットの一覧")
        with pc_ctx.expect_page() as popup:
            pc.click("#btnReport")
        report = popup.value
        wait_until(lambda: "# BSCardScouter 診断報告" in report.inner_text("body"), 10, "診断報告の表示")
        assert comment in report.inner_text("body")
        report.close()

        # ---------------------------------------------------------------- トークンなしで開いたスマホ用ページ
        other_ctx, other = open_phone(browser, f"https://{server.lan[0]}:{HTTPS_PORT}/cam", Console())
        wait_until(lambda: "QR コードから開いてください" in other.inner_text("#hudConn"), 10, "未接続の案内")
        other_ctx.close()
        assert camera_client(server)["framesIn"] > 100                        # 先に接続したスマホは影響を受けない

        phone_ctx.close()
        wait_until(lambda: pc.inner_text("#badgeCamera") == "カメラ未接続", 10, "カメラ切断の表示")
        pc_ctx.close()
    assert not console.errors(), f"ブラウザでエラー: {console.errors()[:5]}"
    client_errors = [e for e in server.get_json("/api/diag/events?limit=2000")["events"] if e["kind"] == "clientError"
                     and e.get("source") in ("viewer", "camera-web")]
    assert not client_errors, client_errors[:3]
    settle(*speed)


def test_static_scene_alignment_power_saving_and_wake_up(server, camera_files):
    """静止した場面: 枠がカードの位置に重なること、動きがなければ送信を間引き、動きが出たらすぐ戻ること。"""
    if not server.lan:
        pytest.skip("LAN 側のアドレスがありません")
    console = Console()
    url = server.get_json("/api/connect")["urls"][0]["url"]
    with chrome(camera_files["mixed"]) as browser:
        pc_ctx, pc = open_pc_ui(browser, server.http)
        console.attach(pc, "pc")
        pc.goto(server.http + "/")
        phone_ctx, phone = open_phone(browser, url, console)
        wait_until(lambda: phone.inner_text("#hudConn") == "接続中", 10, "接続")
        phone.click("#btnStart")
        wait_until(lambda: phone.evaluate("document.getElementById('video').videoWidth") > 0, 15, "カメラの開始")

        def idle() -> bool:
            return "省電力" in phone.inner_text("#hudFps")

        # 静止が 2 秒続くと省電力になる
        wait_until(idle, 20, "省電力への移行")
        t_idle = time.monotonic()
        # 省電力中も結果は届き続け、枠はカードの位置にある (スマホ: 映像の上 / PC: 画像の上)
        video, overlay = rect(phone, "#video"), rect(phone, "#overlay")
        assert all(abs(video[k] - overlay[k]) <= 1 for k in "xywh"), (video, overlay)
        size = phone.evaluate("[document.getElementById('video').videoWidth, document.getElementById('video').videoHeight]")
        assert abs(video["w"] / video["h"] - size[0] / size[1]) < 0.01, "映像が枠いっぱいに表示されていない (余白があると枠がずれる)"
        snap = server.post_json("/api/diag/snapshot", {"note": "browser e2e: static"})
        cards = server.get_json(f"/api/diag/snapshots/{snap['id']}")["result"]["cards"]
        quads = [c["quad"] for c in cards if c["state"] == "confirmed"]
        assert len(quads) == 6, [(c["cardNo"], c["state"]) for c in cards]
        phone_hits = phone.evaluate(JS_LINE_AT, ["overlay", edge_points(quads), CONFIRMED, 4])
        pc_hits = pc.evaluate(JS_LINE_AT, ["view", edge_points(quads), CONFIRMED, 3])
        assert all(phone_hits), f"スマホの映像で枠がずれている: {phone_hits}"
        assert all(pc_hits), f"確認 UI で枠がずれている: {pc_hits}"
        # 省電力中の送信は毎秒 2 枚程度
        before = camera_client(server)["framesIn"]
        time.sleep(2.0)
        sent = camera_client(server)["framesIn"] - before
        assert 2 <= sent <= 6, f"省電力中の送信 {sent} 枚 / 2 秒"
        # 動きが出たら 10 fps に戻り、また静止すれば省電力に戻る (映像は 8 秒静止 → 4 秒動き の繰り返し)
        series = [(0.0, True)]
        while time.monotonic() - t_idle < 22:
            time.sleep(0.5)
            series.append((round(time.monotonic() - t_idle, 1), idle()))
        states = [s for _, s in series]
        changes = [(t, s) for (t, s), prev in zip(series[1:], states) if s != prev]
        print(f"browser idle: 省電力中の送信 {sent} 枚 / 2 秒, 切り替わり {changes}")
        assert any(not s for _, s in changes), "動きが出ても省電力のまま"
        assert any(s for _, s in changes), "静止に戻っても省電力にならない"
        status = camera_client(server)["status"]
        assert "idle" in status and "sendFps" in status
        phone_ctx.close()
        pc_ctx.close()
    assert not console.errors(), f"ブラウザでエラー: {console.errors()[:5]}"


def test_phone_page_explains_when_camera_is_not_allowed(server):
    """カメラの使用を許可しなかった場合: 理由と対処を表示し、やり直せる。"""
    if not server.lan:
        pytest.skip("LAN 側のアドレスがありません")
    url = server.get_json("/api/connect")["urls"][0]["url"]
    console = Console()
    with chrome(allow_camera=False) as browser:
        ctx, phone = open_phone(browser, url, console, allow=False)
        session = ctx.new_cdp_session(phone)
        session.send("Browser.setPermission", {"permission": {"name": "camera"}, "setting": "denied",
                                               "origin": f"https://{server.lan[0]}:{HTTPS_PORT}"})
        wait_until(lambda: phone.inner_text("#hudConn") == "接続中", 10, "接続")
        phone.click("#btnStart")
        wait_until(lambda: "許可されていません" in phone.inner_text("#camMessageText"), 10, "許可がないときの案内")
        assert phone.is_visible("#btnStart") and not phone.is_visible("#camControls")
        ctx.close()
    events = server.get_json("/api/diag/events?limit=2000")["events"]
    assert any(e["kind"] == "clientError" and "getUserMedia: NotAllowedError" in e.get("message", "") for e in events)
