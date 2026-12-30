# 🤖 AI 作成 (Claude Fable 5.2): ブラウザ (ヘッドレスの Chrome) を使う試験の共通部品
"""PC の確認 UI とスマホ用カメラページを、本物のブラウザで動かして確かめるための部品。

- カメラの代わりに、ファイルの映像 (MJPEG) を Chrome の偽カメラへ流す
- Chrome の一時ファイル (プロファイル) はプロジェクト内の work/pwtmp に置く
- Chrome が入っていない環境では、ブラウザを使う試験を飛ばす
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]

CHROME_ARGS = [
    "--use-fake-device-for-media-stream",          # 実物のカメラの代わりにファイルの映像を使う
    "--autoplay-policy=no-user-gesture-required",
]
ALLOW_CAMERA = "--use-fake-ui-for-media-stream"    # カメラ使用の確認を自動で許可する


@contextmanager
def chrome(fake_video: Path | None = None, allow_camera: bool = True):
    """ヘッドレスの Chrome を起動して返す。終了時に必ず閉じる。"""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        pytest.skip("playwright が入っていません (uv sync で導入)")
    tmp = ROOT / "work" / "pwtmp"
    tmp.mkdir(parents=True, exist_ok=True)
    saved = {k: os.environ.get(k) for k in ("TEMP", "TMP")}
    os.environ["TEMP"] = os.environ["TMP"] = str(tmp)
    try:
        with sync_playwright() as pw:
            args = list(CHROME_ARGS)
            if allow_camera:
                args.append(ALLOW_CAMERA)
            if fake_video is not None:
                args.append(f"--use-file-for-fake-video-capture={fake_video}")
            try:
                browser = pw.chromium.launch(channel="chrome", headless=True, args=args)
            except Error as exc:
                pytest.skip(f"Chrome を起動できません: {str(exc).splitlines()[0]}")
            try:
                yield browser
            finally:
                browser.close()
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class Console:
    """ページのコンソール出力と例外を集める (CSP 違反やスクリプトの失敗を見逃さないため)。"""

    def __init__(self) -> None:
        self.items: list[tuple[str, str, str]] = []

    def attach(self, page, name: str) -> None:
        page.on("console", lambda m: self.items.append((name, m.type, m.text)))
        page.on("pageerror", lambda e: self.items.append((name, "pageerror", str(e))))

    def errors(self) -> list[tuple[str, str, str]]:
        return [i for i in self.items if i[1] in ("error", "pageerror")]


def open_pc_ui(browser, http: str):
    """PC の確認 UI を開き、接続用 QR コードが表示されるまで待つ。"""
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    page = ctx.new_page()
    return ctx, page


def wait_qr(page) -> None:
    page.wait_for_function("() => { const i = document.getElementById('qrImage'); return i && i.complete && i.naturalWidth > 0; }",
                           timeout=15000)


def decode_qr(png: bytes) -> str:
    """画面の写し (PNG) から QR コードを読む。読めなければ空文字。"""
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    detector = cv2.QRCodeDetector()
    for scale in (1, 2, 3):
        view = img if scale == 1 else cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
        text, _points, _ = detector.detectAndDecode(view)
        if text:
            return text
    return ""


def capture_pc_ui_qr(http: str, out: Path) -> Path | None:
    """PC の確認 UI に表示された QR コードを、画面の写しとして保存する。Chrome がなければ None。"""
    try:
        with chrome() as browser:
            ctx, page = open_pc_ui(browser, http)
            page.goto(http + "/")
            wait_qr(page)
            page.locator("#qrImage").screenshot(path=str(out))
            ctx.close()
        return out
    except pytest.skip.Exception:
        return None


# 画面上の canvas の、指定した点の近くに指定色の線が描かれているかを調べる (ページ内で実行する関数)
JS_LINE_AT = """
([id, points, color, radius]) => {
  const c = document.getElementById(id);
  const ctx = c.getContext('2d');
  const d = ctx.getImageData(0, 0, c.width, c.height).data;
  const hit = (x, y) => {
    for (let dy = -radius; dy <= radius; dy++) for (let dx = -radius; dx <= radius; dx++) {
      const px = Math.round(x * c.width) + dx, py = Math.round(y * c.height) + dy;
      if (px < 0 || py < 0 || px >= c.width || py >= c.height) continue;
      const i = (py * c.width + px) * 4;
      if (d[i + 3] > 160 && Math.abs(d[i] - color[0]) < 50 && Math.abs(d[i + 1] - color[1]) < 50 && Math.abs(d[i + 2] - color[2]) < 50) return true;
    }
    return false;
  };
  return points.map(([x, y]) => hit(x, y));
}
"""

# canvas に何か描かれているか (透明でない画素の数)
JS_PAINTED = """
(id) => {
  const c = document.getElementById(id);
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  let n = 0;
  for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++;
  return n;
}
"""

# 認識結果の表の内容
JS_ROWS = """
() => [...document.querySelectorAll('#cardRows tr')].map((tr) => {
  const td = [...tr.querySelectorAll('td')];
  const first = td[2] && td[2].firstChild;
  return { state: tr.className, no: td[1] ? td[1].textContent : '',
           name: first && first.nodeType === 3 ? first.textContent : '',
           note: td[2] && td[2].querySelector('.reason') ? td[2].querySelector('.reason').textContent : '' };
})
"""


def rect(page, selector: str) -> dict:
    return page.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect();"
                         " return { x: r.x, y: r.y, w: r.width, h: r.height }; }", selector)
