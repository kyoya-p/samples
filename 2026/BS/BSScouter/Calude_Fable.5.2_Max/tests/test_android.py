# 🤖 AI 作成 (Claude Fable 5.2): Android カメラ App の試験を pytest から実行する (エミュレータ・実機は使わない)
"""Android アプリの通信・送信制御・描画のコードを PC の JVM 上で動かし、起動中の認識サーバと結合して確かめる。

- :core  通信とプロトコル (Android に依存しない) の単体試験と、認識サーバとの結合試験
- :app   画面部品・JPEG 符号化・セッション (CameraX 以外) の Robolectric 試験と、認識サーバとの結合試験
- PC の確認 UI に表示された QR コードの画面の写しを Android 側の読み取りコード (ZXing) で読み、その内容だけで接続する

JDK・Gradle (mise で実行) や Android SDK がない環境では飛ばす。カメラそのもの (CameraX) と権限の画面は、ここでは確かめられない。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import pytest

from browser import capture_pc_ui_qr
from conftest import ROOT
from loadcheck import Sampler, settle
from scenes import encode_jpeg

pytestmark = pytest.mark.slow

ANDROID = ROOT / "android"
SPEED_MARK = "[速度]"            # Kotlin 側 (LoadGate.kt) が、速度の目標に届かなかった失敗に付ける目印
TOOLS = ["java@temurin-21.0.13.1+2.0.LTS", "gradle@9.6.1"]


def sdk_dir() -> Path | None:
    candidates = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(str(Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk"))
    for cand in candidates:
        if cand and (Path(cand) / "platforms").is_dir():
            return Path(cand)
    return None


@pytest.fixture(scope="module")
def frames_dir(tmp_path_factory, sample_video, truth) -> Path:
    """カメラの代わりに送る JPEG (標本動画の各フレーム) と、正解の cardNo。"""
    out = tmp_path_factory.mktemp("android-frames")
    cap = cv2.VideoCapture(str(sample_video))
    count = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        (out / f"f{count:04d}.jpg").write_bytes(encode_jpeg(frame, 85))
        count += 1
    cap.release()
    assert count > 100
    (out / "expected.txt").write_text("\n".join(t["cardNo"] for t in truth) + "\n", encoding="utf-8")
    return out


def read_reports(results: Path) -> dict:
    total = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "cases": []}
    for path in sorted(results.glob("TEST-*.xml")):
        suite = ET.parse(path).getroot()
        for key in ("tests", "failures", "errors", "skipped"):
            total[key] += int(suite.get(key, "0"))
        for case in suite.iter("testcase"):
            problem = case.find("failure") if case.find("failure") is not None else case.find("error")
            state = "skipped" if case.find("skipped") is not None else ("failed" if problem is not None else "passed")
            message = (problem.get("message") or "") if problem is not None else ""
            total["cases"].append((suite.get("name", "").rsplit(".", 1)[-1], case.get("name"), state, message))
    return total


def test_android_code_runs_against_the_server(server, frames_dir, tmp_path):
    mise = shutil.which("mise")
    sdk = sdk_dir()
    if not mise:
        pytest.skip("mise がないため Android の試験を飛ばします")
    if sdk is None:
        pytest.skip("Android SDK が見つからないため Android の試験を飛ばします (ANDROID_HOME を指定)")
    qr = capture_pc_ui_qr(server.http, tmp_path / "pc-ui-qr.png")       # PC の確認 UI に出た QR の写し (Chrome がなければ None)
    env = dict(os.environ, ANDROID_HOME=str(sdk), BSCS_TEST_HTTP=server.http, BSCS_TEST_FRAMES=str(frames_dir))
    if server.lan:
        env["BSCS_TEST_LAN"] = server.lan[0]
    if qr is not None:
        env["BSCS_TEST_QR"] = str(qr)
    results = {"core": ANDROID / "core" / "build" / "test-results" / "test",
               "app": ANDROID / "app" / "build" / "test-results" / "testDebugUnitTest"}
    for path in results.values():
        shutil.rmtree(path, ignore_errors=True)                         # 前回の結果を残さない
    # --no-daemon: 試験のあとに Gradle のプロセスを残さない / --continue: :core が失敗しても :app の試験まで実行する
    cmd = [mise, "x", *TOOLS, "--", "gradle", "-p", str(ANDROID), "--no-daemon", "--continue", "--console=plain",
           ":core:test", ":app:testDebugUnitTest"]
    with Sampler() as sampler:                                          # 実行中の PC の混み具合 (速度の検査の判定に使う)
        proc = subprocess.run(cmd, env=env, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=1800)
    output = proc.stdout + "\n" + proc.stderr
    (tmp_path / "gradle.log").write_text(output, encoding="utf-8")
    core, app = read_reports(results["core"]), read_reports(results["app"])
    measured = [line.strip() for line in output.splitlines()
                if line.strip().startswith(("live:", "confirmed card numbers:", "wrong pin", "wrong token", "qr ->", "app live:", "app idle:"))]
    print(f"\nandroid :core {core['tests']} 件 (失敗 {core['failures'] + core['errors']}, 飛ばし {core['skipped']}), "
          f":app {app['tests']} 件 (失敗 {app['failures'] + app['errors']}, 飛ばし {app['skipped']})")
    for line in measured:
        print("android", line)
    # 速度を測った区間 (Kotlin 側が出力) ごとの、ほかの処理の CPU 使用率
    loads: dict[str, list[float | None]] = {}
    for m in re.finditer(r"speed-window: test=(\w+) attempt=(\d+) start=(\d+) end=(\d+) reached=(true|false)", output):
        others = sampler.others_between(int(m[3]) / 1000, int(m[4]) / 1000)
        loads.setdefault(m[1], []).append(others)
        print(f"android 速度の測定 {m[1]} {m[2]} 回目: 目標達成 {m[5]}, ほかの処理の CPU {others} %")
    bad = [c for c in core["cases"] + app["cases"] if c[2] == "failed"]
    slow = [c for c in bad if SPEED_MARK in c[3]]                       # 速度の目標に届かなかっただけの失敗 (最後に扱いを決める)
    broken = [c for c in bad if c not in slow]
    assert not broken and (proc.returncode == 0 or slow), f"Gradle の試験が失敗: {broken}\n" + "\n".join(output.splitlines()[-40:])
    assert core["tests"] >= 24 and app["tests"] >= 9, (core["tests"], app["tests"])
    # 接続先を渡しているので、サーバとの結合試験は飛ばされていないこと
    skipped = {c[1] for c in core["cases"] + app["cases"] if c[2] == "skipped"}
    allowed = set()
    if not server.lan:
        allowed.add("rejectsWrongToken")
    if qr is None:
        allowed.add("connectsWithQrShownOnPcUi")
    assert skipped <= allowed, f"飛ばされた試験: {skipped}"
    if slow:                                                            # PC が混んでいたなら「確かめられず」、そうでなければ不合格
        settle(False, f"カメラ App の試験で速度が目標に届かない: {[(c[1], c[3]) for c in slow]}",
               [v for c in slow for v in loads.get(c[1], [None])])
    ran = {c[1] for c in core["cases"] + app["cases"] if c[2] == "passed"}
    assert "streamsFramesAndReceivesResultsOverPinnedTls" in ran and "rejectsServerWhenPinDiffers" in ran
    if qr is not None:
        assert "connectsWithQrShownOnPcUi" in ran
    assert server.get_json("/api/state")["mode"] == "live"
