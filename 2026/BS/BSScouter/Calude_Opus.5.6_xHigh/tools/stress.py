# 🤖 AI生成 (Claude Opus 5.6): 静止画へ撮影条件の悪化を加え、検出数と No の正誤を数える
"""python tools/stress.py <still.jpg>   画像は映像送信時と同じ長辺 1280px へ縮小してから加工する"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.stdout.reconfigure(encoding="utf-8")
from bscouter.engine import Engine  # noqa: E402

exp = {c[0] for c in json.loads((ROOT / "tests/expected.json").read_text("utf-8"))["cards"]}
im = cv2.imread(sys.argv[1]); im = cv2.resize(im, None, fx=1280 / max(im.shape[:2]), fy=1280 / max(im.shape[:2]), interpolation=cv2.INTER_AREA)
h, w = im.shape[:2]
rng = np.random.default_rng(1)


def rot(a):
    M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 0.72); bg = tuple(int(x) for x in np.median(im[h // 3:2 * h // 3:9, ::9].reshape(-1, 3), 0))
    return cv2.warpAffine(im, M, (w, h), borderValue=bg)


def persp(k):
    return cv2.warpPerspective(im, cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), np.float32([[w * k, h * k], [w * (1 - k), h * k], [w, h], [0, h]])), (w, h), borderMode=cv2.BORDER_REPLICATE)


def motion(n):
    return cv2.filter2D(im, -1, np.full((1, n), 1 / n, np.float32))


def glare():
    y, x = np.mgrid[:h, :w]; g = np.exp(-(((x - w * .33) / (w * .10)) ** 2 + ((y - h * .28) / (h * .05)) ** 2)) * 230
    return np.clip(im + g[..., None], 0, 255).astype(np.uint8)


gain = lambda k, b=0: np.clip(im.astype(np.float32) * k + b, 0, 255).astype(np.uint8)  # noqa: E731
CASES = {"原画 (長辺1280)": im, "長辺 960": cv2.resize(im, None, fx=.75, fy=.75, interpolation=cv2.INTER_AREA), "長辺 640": cv2.resize(im, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA),
         "回転 45°": rot(45), "回転 90°": cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE), "回転 180°": cv2.rotate(im, cv2.ROTATE_180), "斜め視点 10%": persp(.10), "斜め視点 20%": persp(.20),
         "暗い x0.4": gain(.4), "暗い x0.2": gain(.2), "明るい x1.6": gain(1.6), "ノイズ σ20": np.clip(im + rng.normal(0, 20, im.shape), 0, 255).astype(np.uint8),
         "ぼけ σ2": cv2.GaussianBlur(im, (0, 0), 2), "ぼけ σ3.5": cv2.GaussianBlur(im, (0, 0), 3.5), "手ぶれ 9px": motion(9), "手ぶれ 17px": motion(17),
         "JPEG 品質20": cv2.imdecode(cv2.imencode(".jpg", im, [1, 20])[1], 1), "反射 (画像1付近)": glare()}
e = Engine(ROOT, persist=False); out = []
for k, x in CASES.items():
    nos = [c["no"] for c in e.recognize(x, "visual")["cards"]]
    out.append({"case": k, "detected": len(nos), "correct": len(exp & set(nos)), "wrong": sum(bool(n) and n not in exp for n in nos)})
    print(f"{k:<16} 検出 {len(nos)}  正 {out[-1]['correct']}  誤 {out[-1]['wrong']}", flush=True)
e.close()
(ROOT / "results/stress.json").write_text(json.dumps({"_comment": "tools/stress.py の出力", "cases": out}, ensure_ascii=False, indent=1), "utf-8")
