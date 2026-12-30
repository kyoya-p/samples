# 🤖[AI 生成 (Claude)]
"""Edge の疑似カメラに sample_video.mp4 を流し、カメラ画面 → サーバ → 利用者確認画面を通しで試験する。

    .venv/Scripts/python.exe tools/e2e_browser.py
ブラウザのダウンロードは不要 (インストール済みの Edge を使う)。画面は docs/ に保存する。
"""

from __future__ import annotations

import json
import os
import subprocess
import time

from common import BASE, HTTPS_PORT, ROOT, SAMPLES, TRUTH, WORK, jpeg, server, still_bytes, video_frames, wait_readers

DOCS = ROOT / "docs"
SECURE = f"https://127.0.0.1:{HTTPS_PORT}"


def check(condition: bool, message: str) -> None:
    print(("OK  " if condition else "NG  ") + message)
    if not condition:
        raise AssertionError(message)


def wait_until(page, expression: str, timeout: float = 30) -> None:
    """CSP を効かせたまま条件を待つ (wait_for_function は eval を使うため使えない)。"""
    end = time.time() + timeout
    while time.time() < end:
        if page.evaluate(expression):
            return
        time.sleep(0.2)
    raise AssertionError(f"時間切れ: {expression}")


def make_fake_camera() -> str:
    """Chromium の疑似カメラが読める MJPEG に変換する。"""
    path = WORK / "fake_camera.mjpeg"
    frames, _ = video_frames()
    path.write_bytes(b"".join(jpeg(f, 90) for f in frames))
    return str(path)


def main() -> None:
    # この PC の %TEMP% は ACL が壊れていて browser.close() が戻らないため別の場所を使う
    temp = WORK / "pwtmp"
    temp.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(temp)
    DOCS.mkdir(exist_ok=True)
    import httpx
    from playwright.sync_api import sync_playwright

    camera_file = make_fake_camera()
    with server("e2e", "--no-llm-fallback"), httpx.Client(base_url=BASE, timeout=120) as api, \
            sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True, args=[
            "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
            f"--use-file-for-fake-video-capture={camera_file}"])
        context = browser.new_context(ignore_https_errors=True, permissions=["camera"],
                                      viewport={"width": 1280, "height": 900})
        errors: list[str] = []

        camera = context.new_page()
        camera.on("pageerror", lambda e: errors.append(str(e)))
        camera.goto(f"{SECURE}/camera?camera=browser&autostart=1")
        wait_until(camera, "window.bsscouter.last && window.bsscouter.last.cards.length === 6", 60)
        check(camera.evaluate("isSecureContext"), "カメラ画面は HTTPS の安全なコンテキスト")
        check(True, "疑似カメラの映像から 6 枚を検出")
        wait_until(camera, "window.bsscouter.hires > 0", 30)
        check(True, "読めない解像度のためサーバが写真を要求し、画面が自動送信")

        start_frames = camera.evaluate("window.bsscouter.frames")
        camera.uncheck("#saver")
        time.sleep(1)
        start_frames, start = camera.evaluate("window.bsscouter.frames"), time.time()
        time.sleep(8)
        fps = (camera.evaluate("window.bsscouter.frames") - start_frames) / (time.time() - start)
        rtt = camera.evaluate("window.bsscouter.rtt")
        camera.check("#saver")

        # 疑似カメラは 540x960 しか出せないため、端末の高解像度写真をサンプル静止画で代用する
        wait_readers(api, "browser")
        api.post("/api/v1/frames?camera=browser&kind=hires", content=still_bytes()).raise_for_status()
        wait_readers(api, "browser")
        done = camera.evaluate("window.bsscouter.frames")  # 読取完了後に送ったフレームの応答を待つ
        wait_until(camera, f"window.bsscouter.frames >= {done + 3}", 30)
        wait_until(camera, "window.bsscouter.last.cards.filter(c => c.status === 'recognized').length >= 4", 60)
        shown = camera.evaluate("window.bsscouter.last.cards.map(c => [c.index, c.card_no, c.status])")
        check(all(TRUTH[i - 1] == n for i, n, s in shown if s == "recognized"), f"認識した番号が正解と一致 {shown}")
        time.sleep(1)
        boxes = camera.evaluate("[...document.querySelectorAll('.frame video, .frame canvas')]"
                                ".map(e => e.getBoundingClientRect().toJSON())")
        check(all(abs(boxes[0][k] - boxes[1][k]) < 1 for k in ("x", "y", "width", "height")),
              "映像と描画キャンバスの位置と大きさが一致")
        camera.screenshot(path=str(DOCS / "e2e_camera.png"))

        viewer = context.new_page()
        viewer.on("pageerror", lambda e: errors.append(str(e)))
        viewer.goto(f"{BASE}/viewer")
        viewer.select_option("#camera", "browser")
        wait_until(viewer, "document.querySelectorAll('#cards tr').length === 6", 30)
        check(True, "利用者確認画面に 6 行を表示")
        wait_until(viewer, "document.getElementById('stream').naturalWidth > 0", 30)
        check(True, "オーバーレイ映像 (MJPEG) を表示")

        fixed = 0
        for index, _, status in shown:
            if status == "recognized":
                continue
            row = viewer.locator("#cards tr").nth(index - 1)
            row.locator("input").fill(TRUTH[index - 1])
            row.locator("button").click()
            fixed += 1
        camera.bring_to_front()
        wait_until(camera, "window.bsscouter.last.cards.every(c => ['recognized','confirmed'].includes(c.status))", 30)
        final = camera.evaluate("window.bsscouter.last.cards.map(c => c.card_no)")
        check(final == TRUTH, f"利用者の確定 {fixed} 件の後は 6 枚すべて正しい {final}")
        time.sleep(1)
        camera.screenshot(path=str(DOCS / "e2e_camera_confirmed.png"))

        viewer.bring_to_front()
        viewer.check("#fail")
        viewer.fill("#comment", "自動 E2E 試験の記録 (人の判定ではない)")
        viewer.click("#send")
        wait_until(viewer, "document.getElementById('verdict').textContent.startsWith('記録しました')")
        check(True, "合否判定欄から記録 (試験用データのみ)")
        time.sleep(1)
        viewer.screenshot(path=str(DOCS / "e2e_viewer.png"), full_page=True)

        report = api.get("/api/v1/diag/report.md").text
        check("カメラ browser" in report and "device" in report, "診断レポートにカメラ端末の状態が載る")
        check(not errors, f"画面の JavaScript エラーなし {errors}")
        browser.close()
        summary = {"browser_send_fps_without_saver": round(fps, 1), "browser_round_trip_ms": round(rtt, 1),
                   "user_confirmed": fixed}
        (DOCS / "e2e_result.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        print(summary)
    print("E2E 完了")


if __name__ == "__main__":
    main()
