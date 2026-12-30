# 🤖 AI 作成 (Claude Fable 5.2): 検証用サンプル (app.md に載っている静止画と動画) の取得
"""要件 (app.md) に例として載っている画像 2 点を samples/ へ取得し、検証で使う形に直す。

    samples/sample_still.jpg   静止画 (取得したものをそのまま保存)
    samples/sample_video.mp4   動画 (アニメーション WebP を 15 fps の MP4 に変換)

    python tools/fetch_samples.py [--from-dir 取得済みファイルのあるディレクトリ]
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "BSCardScouter-setup/1.0"
# app.md の「例」に記載の URL
STILL_URL = ("https://qiita-user-contents.imgix.net/https%3A%2F%2Fqiita-image-store.s3.ap-northeast-1.amazonaws.com"
             "%2F0%2F285723%2F46154e89-5439-4fed-bc68-f4e96505a4f7.jpeg?ixlib=rb-4.1.1&auto=format&gif-q=60&q=75"
             "&s=d089e03e2548c2fe12fa2503239c6ba2")
VIDEO_URL = ("https://qiita-user-contents.imgix.net/https%3A%2F%2Fqiita-image-store.s3.ap-northeast-1.amazonaws.com"
             "%2F0%2F285723%2F7f4d615c-488b-45fe-a5f1-ebb294f48cc4.webp?ixlib=rb-4.1.1&auto=format&gif-q=60&q=75"
             "&s=0621b6114a84d42dd608b5c483938c09")


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/webp,image/jpeg,*/*"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def webp_frames(data: bytes) -> tuple[list[np.ndarray], float]:
    """アニメーション WebP を BGR のフレーム列にする。戻り値: (フレーム, fps)。"""
    ok, anim = cv2.imdecodeanimation(np.frombuffer(data, np.uint8))
    if not ok or not anim.frames:
        raise RuntimeError("アニメーション WebP を展開できません")
    frames = [f[..., :3].copy() if f.ndim == 3 and f.shape[2] == 4 else f for f in anim.frames]
    durations = [d for d in anim.durations if d > 0]
    fps = 1000.0 / (sum(durations) / len(durations)) if durations else 15.0
    return frames, fps


def write_mp4(path: Path, frames: list[np.ndarray], fps: float) -> None:
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    if not writer.isOpened():
        raise RuntimeError("MP4 を書き出せません")
    writer.set(cv2.VIDEOWRITER_PROP_QUALITY, 95)
    for f in frames:
        writer.write(f)
    writer.release()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "samples"))
    ap.add_argument("--from-dir", help="取得済みの still_src.jpg / video_src.webp を使う (通信しない)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.from_dir:
        still = (Path(args.from_dir) / "still_src.jpg").read_bytes()
        video = (Path(args.from_dir) / "video_src.webp").read_bytes()
    else:
        print("取得中 (静止画)…", flush=True)
        still = fetch(STILL_URL)
        print("取得中 (動画)…", flush=True)
        video = fetch(VIDEO_URL)
    im = cv2.imdecode(np.frombuffer(still, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        print("静止画を展開できません", file=sys.stderr)
        return 1
    (out / "sample_still.jpg").write_bytes(still)
    print(f"sample_still.jpg: {im.shape[1]}x{im.shape[0]} {len(still) / 1e6:.2f} MB")
    frames, fps = webp_frames(video)
    write_mp4(out / "sample_video.mp4", frames, fps)
    size = (out / "sample_video.mp4").stat().st_size
    print(f"sample_video.mp4: {frames[0].shape[1]}x{frames[0].shape[0]} {len(frames)} フレーム {fps:.1f} fps "
          f"{len(frames) / fps:.1f} 秒 {size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
