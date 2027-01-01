# 🤖 AI生成 (Claude Opus 5.6): 実ブラウザで カメラページ -> 認識App -> 利用者画面 を通しで確認する (要 playwright と Chrome)
"""python tools/ui_check.py <疑似カメラ用 .mjpeg> <静止画.jpg> <画面保存先>"""
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.stdout.reconfigure(encoding="utf-8")
out = Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
tmp = (out / "tmp").resolve(); tmp.mkdir(exist_ok=True)
os.environ["TEMP"] = os.environ["TMP"] = str(tmp)
import bench  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

exp = [c[0] for c in json.loads((ROOT / "tests/expected.json").read_text("utf-8"))["cards"]]
vf = ROOT / "data/verdicts.jsonl"; mark = f"自動試験 {os.getpid()}"


def until(page, js, sec=30):
    """画面側の CSP が文字列の評価を禁じているため、待機はこちら側で繰り返し確認する。"""
    t = time.time()
    while time.time() - t < sec:
        if page.evaluate(js):
            return
        page.wait_for_timeout(200)
    raise TimeoutError(js)


SAME = f"JSON.stringify([...document.querySelectorAll('#rows .no')].map(e=>e.textContent))==={json.dumps(json.dumps(exp, separators=(',', ':')))}"      # 6枚の No がすべて正しい
hp, tp = bench.free_ports(); srv = bench.start(hp, tp, "--require-auth"); problems = []      # 🤖 AI 修正 (2026-12-31): ログイン画面も通すため認証あり、ポートは空いている物
try:
    tok = json.loads((ROOT / "data/secrets.json").read_text())
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                                       "--use-file-for-fake-video-capture=" + str(Path(sys.argv[1]).resolve())])
        try:
            phone = b.new_context(ignore_https_errors=True, viewport={"width": 412, "height": 860}, permissions=["camera"]).new_page()
            pc = b.new_context(viewport={"width": 1500, "height": 1000}).new_page()
            for n, p in (("phone", phone), ("pc", pc)):
                p.on("pageerror", lambda e, n=n: problems.append(f"{n}: {e}"))
                p.on("console", lambda m, n=n: m.type == "error" and problems.append(f"{n}: {m.text}"))
            phone.goto(f"https://127.0.0.1:{tp}/camera#t=" + tok["camera"]); phone.wait_for_timeout(600); phone.click("#go")
            pc.goto(f"http://127.0.0.1:{hp}/login#t=" + tok["admin"]); pc.wait_for_url("**/")
            until(pc, "document.querySelectorAll('#rows .no').length===6 && [...document.querySelectorAll('#rows .no')].every(e=>e.textContent!=='—')")
            time.sleep(6)
            nos = pc.eval_on_selector_all("#rows .no", "e=>e.map(x=>x.textContent)"); msg = phone.inner_text("#msg")
            print("利用者画面の No", nos, "一致" if nos == exp else "不一致"); print("カメラページ", msg)
            phone.screenshot(path=out / "camera.png"); pc.click("#pair"); pc.wait_for_timeout(700); pc.screenshot(path=out / "ui.png", full_page=True)
            until(pc, SAME); pc.click("#rows tr:nth-child(2) button"); pc.wait_for_timeout(3000); pc.fill("#dn", "BS72-063"); pc.screenshot(path=out / "dialog.png"); pc.click("#df button.main"); until(pc, SAME + " && document.querySelector('#rows tr:nth-child(2) td:nth-child(3)').textContent.includes('★')", 8)
            print("訂正後の状態", pc.inner_text("#rows tr:nth-child(2) td:nth-child(3)").replace("\n", " / "))
            pc.check("input[value=fail]"); pc.fill("#vc", mark); pc.click("#vf button"); until(pc, "document.getElementById('vm').textContent.includes('記録済み')"); print("合否記録", pc.inner_text("#vm"))
            pc.select_option("#model", "visual"); pc.wait_for_timeout(2500); until(pc, SAME, 8); print("切替後", pc.eval_on_selector_all("#rows .no", "e=>e.map(x=>x.textContent)"))
            pc.set_input_files("#file", sys.argv[2]); until(pc, "document.getElementById('fmsg').textContent.includes('検出')"); pc.wait_for_timeout(500)
            print("画像確認", pc.inner_text("#fmsg")); pc.screenshot(path=out / "file.png")
            pc.set_viewport_size({"width": 390, "height": 800}); pc.wait_for_timeout(400); print("狭い画面の横はみ出し px", pc.evaluate("document.documentElement.scrollWidth-innerWidth"))
            phone.click("#go")
        finally:
            b.close()
finally:
    bench.stop(srv)
    if vf.exists():                                   # 試験で書いた合否記録は残さない。🤖 AI 修正 (2026-12-31): 試験の最中に人が記録した分まで消していた
        rest = "\n".join(x for x in vf.read_text("utf-8").split("\n") if mark not in x)
        vf.write_text(rest, "utf-8", newline="\n") if rest.strip() else vf.unlink()
print("画面エラー", problems or "なし")
sys.exit(bool(problems) or nos != exp or not re.search(r"[\d.]+ fps", msg))
